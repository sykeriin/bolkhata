"""BolKhata API: speak your shop's udhaar ledger."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import brain, ledger, payments

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
SEED_DEMO = os.environ.get("SEED_DEMO", "true").lower() != "false"
ALLOW_RESET = os.environ.get("ALLOW_RESET", "true").lower() != "false"
SERVER_TTS = os.environ.get("SERVER_TTS", "true").lower() != "false"

app = FastAPI(title="BolKhata", version="1.0.0")
ledger.init_db(seed=SEED_DEMO)


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    # Writes must carry a custom header. Browsers only send it from this page:
    # a cross-site form or fetch cannot add it without a CORS preflight, which we never allow.
    # The Razorpay webhook is the one exception; it proves itself with an HMAC signature.
    if request.method == "POST" and request.url.path.startswith("/api/")             and not payments.webhook_exempt(request.url.path) and request.headers.get("x-bolkhata") != "1":
        return JSONResponse({"detail": "missing X-BolKhata header"}, status_code=403)
    return await call_next(request)


class Command(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    lang: str = "hi"  # reply language: hi | en


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    prov = brain.provider()
    return {"llm": bool(prov), "ai_provider": prov, "llm_status": f"on ({prov})" if prov else "key not set",
            "payments": payments.status()}


@app.get("/api/state")
def get_state():
    return ledger.state()


@app.get("/api/customers/{cid}")
def get_customer(cid: int, request: Request):
    d = ledger.customer_detail(cid)
    if not d:
        raise HTTPException(404, "not found")
    d["pay_url"] = f"{payments.base_url(request)}/pay/{d['pay_token']}" if d.get("pay_token") else None
    return d


@app.post("/api/command")
def command(cmd: Command, request: Request):
    lang = "en" if cmd.lang == "en" else "hi"
    names = [c["name"] for c in ledger.state()["customers"]]
    p, how = brain.understand(cmd.text, lang, names)
    result = ledger.execute(p, cmd.text, lang, pay_base=payments.base_url(request))
    return {**result, "heard": cmd.text, "understood": {
        "intent": p.intent, "name": p.name, "amount": p.amount, **how,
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


app.include_router(payments.router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")
