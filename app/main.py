"""BolKhata API: speak your shop's udhaar ledger."""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ledger
from .nlu import parse

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
SEED_DEMO = os.environ.get("SEED_DEMO", "true").lower() != "false"

app = FastAPI(title="BolKhata", version="1.0.0")
ledger.init_db(seed=SEED_DEMO)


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


@app.post("/api/reset")
def reset(seed: bool = True):
    ledger.reset(seed=seed)
    return ledger.state()


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")
