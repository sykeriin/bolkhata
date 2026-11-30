"""BolKhata API: speak your shop's udhaar ledger."""
from __future__ import annotations

import datetime
import json
import os
import urllib.request
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ledger
from .nlu import parse

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
SEED_DEMO = os.environ.get("SEED_DEMO", "true").lower() != "false"
ALLOW_RESET = os.environ.get("ALLOW_RESET", "true").lower() != "false"
LLM_DAILY_LIMIT = int(os.environ.get("LLM_DAILY_LIMIT", "300") or 0)
SERVER_TTS = os.environ.get("SERVER_TTS", "true").lower() != "false"
_llm_calls = {"day": "", "n": 0}

app = FastAPI(title="BolKhata", version="1.0.0")
ledger.init_db(seed=SEED_DEMO)


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    # Writes must carry a custom header. Browsers only send it from this page:
    # a cross-site form or fetch cannot add it without a CORS preflight, which we never allow.
    if request.method == "POST" and request.url.path.startswith("/api/")             and request.headers.get("x-bolkhata") != "1":
        return JSONResponse({"detail": "missing X-BolKhata header"}, status_code=403)
    return await call_next(request)


class Command(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    lang: str = "hi"  # reply language: hi | en


_REWRITE_PROMPT = """You turn a shopkeeper's spoken sentence (Hindi, Hinglish or English, maybe messy
speech-to-text) into ONE short canonical command in Hinglish Latin script. Allowed forms:
"<name> ko <amount> udhaar" | "<name> ne <amount> jama kiye" | "<name> ka kitna baaki"
| "kul kitna baaki" | "aaj ka hisaab" | "<name> ko yaad dilao" | "<name> ka number <10 digits>"
| "galti hatao". Write amounts as digits. Keep the customer's name exactly as spoken.
If the sentence is not about the shop ledger, answer: NONE. Answer with the command only."""


def _llm_rewrite(text: str) -> str | None:
    """Optional: ask Claude to restate an unclear sentence. Rules still do the bookkeeping."""
    if not ANTHROPIC_API_KEY:
        return None
    today = datetime.date.today().isoformat()
    if _llm_calls["day"] != today:
        _llm_calls.update(day=today, n=0)
    if _llm_calls["n"] >= LLM_DAILY_LIMIT:
        return None  # daily budget used up; rules still work
    _llm_calls["n"] += 1
    body = json.dumps({
        "model": LLM_MODEL, "max_tokens": 60, "system": _REWRITE_PROMPT,
        "messages": [{"role": "user", "content": text}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body, method="POST",
        headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            out = json.loads(r.read())["content"][0]["text"].strip()
    except Exception:
        return None
    return None if not out or out.upper().startswith("NONE") else out


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"llm": bool(ANTHROPIC_API_KEY), "llm_status": "on" if ANTHROPIC_API_KEY else "key not set"}


@app.get("/api/state")
def get_state():
    return ledger.state()


@app.get("/api/customers/{cid}")
def get_customer(cid: int):
    d = ledger.customer_detail(cid)
    if not d:
        raise HTTPException(404, "not found")
    return d


@app.post("/api/command")
def command(cmd: Command):
    lang = "en" if cmd.lang == "en" else "hi"
    p = parse(cmd.text)
    used_llm = None
    if p.intent in ("unknown", "name_only") or p.confidence < 0.5:
        rewritten = _llm_rewrite(cmd.text)
        if rewritten:
            p2 = parse(rewritten)
            if p2.intent not in ("unknown",):
                p, used_llm = p2, rewritten
    result = ledger.execute(p, cmd.text, lang)
    return {**result, "heard": cmd.text, "understood": {
        "intent": p.intent, "name": p.name, "amount": p.amount, "via_ai": used_llm,
    }, "state": ledger.state()}


class Speak(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    lang: str = "hi"


TTS_VOICES = {"hi": "hi-IN-SwaraNeural", "en": "en-IN-NeerjaNeural"}


@app.post("/api/tts")
async def tts(req: Speak):
    """Fallback voice for browsers with no Hindi voice installed (common on Windows and Linux).
    Uses Microsoft Edge's free online voices through edge-tts, so no key is needed."""
    if not SERVER_TTS:
        raise HTTPException(404, "server voice off")
    try:
        import edge_tts
        voice = TTS_VOICES["en" if req.lang == "en" else "hi"]
        audio = bytearray()
        async for chunk in edge_tts.Communicate(req.text, voice, rate="+5%").stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
    except Exception as exc:  # network down, package missing, service changed
        raise HTTPException(503, f"server voice unavailable: {type(exc).__name__}")
    if not audio:
        raise HTTPException(503, "server voice unavailable")
    return Response(bytes(audio), media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/reset")
def reset(seed: bool = True):
    if not ALLOW_RESET:
        raise HTTPException(403, "reset disabled")
    ledger.reset(seed=seed)
    return ledger.state()


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")
