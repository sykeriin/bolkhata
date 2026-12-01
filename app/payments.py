"""Money that arrives by itself.

Every customer gets an unguessable pay page (/pay/<token>) that the WhatsApp reminder links to.
The page offers three ways to pay, depending on what the shop has set up:

- UPI: a upi:// deep link and QR code straight to the shop's UPI ID (SHOP_UPI_ID). Free, works with
  every UPI app. Plain UPI sends no confirmation back, so the shopkeeper still says "Ramesh ne 200 diye".
- Razorpay: with RAZORPAY_KEY_ID/SECRET the page creates a Razorpay payment link. When the customer
  pays, Razorpay calls /api/payments/razorpay; the signature is checked, the payment is booked once,
  and the shop's screen announces it aloud. No typing, no "did you get it?" calls.
- Demo: with DEMO_PAYMENTS on (the default), a button books a fake payment through the same path,
  so the automatic update can be shown without a merchant account.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import io
import json
import os
import urllib.parse
import urllib.request

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import ledger

SHOP_NAME = os.environ.get("SHOP_NAME", "BolKhata Kirana").strip()


def _env(name: str, placeholders: tuple = ("your-", "yourshop@", "rzp_test_your_")) -> str:
    """Values copied unchanged from .env.example count as not set."""
    v = os.environ.get(name, "").strip()
    return "" if v.startswith(placeholders) else v


SHOP_UPI_ID = _env("SHOP_UPI_ID")
RAZORPAY_KEY_ID = _env("RAZORPAY_KEY_ID")
RAZORPAY_KEY_SECRET = _env("RAZORPAY_KEY_SECRET")
RAZORPAY_WEBHOOK_SECRET = _env("RAZORPAY_WEBHOOK_SECRET")
DEMO_PAYMENTS = os.environ.get("DEMO_PAYMENTS", "true").lower() != "false"
PUBLIC_URL = "" if "your-public-host" in os.environ.get("PUBLIC_URL", "") else os.environ.get("PUBLIC_URL", "").strip().rstrip("/")

router = APIRouter()


def status() -> dict:
    return {"upi": bool(SHOP_UPI_ID), "razorpay": bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET),
            "webhook": bool(RAZORPAY_WEBHOOK_SECRET), "demo": DEMO_PAYMENTS}


def base_url(request: Request) -> str:
    if PUBLIC_URL:
        return PUBLIC_URL
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


def upi_link(amount: float, name: str) -> str | None:
    if not SHOP_UPI_ID:
        return None
    q = urllib.parse.urlencode({"pa": SHOP_UPI_ID, "pn": SHOP_NAME, "am": f"{amount:.2f}",
                                "cu": "INR", "tn": f"Udhaar - {name}"}, quote_via=urllib.parse.quote)
    return f"upi://pay?{q}"


def qr_svg(data: str) -> str:
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return ""
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=1)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


def _page(cust: dict) -> str:
    due = max(cust["balance"], 0)
    e = html.escape
    upi = upi_link(due, cust["name"]) if due else None
    qr = qr_svg(upi) if upi else ""
    rows = []
    if upi:
        rows.append(f'<a class="btn primary" href="{e(upi)}">UPI app se bharein · Pay with UPI</a>')
        if qr:
            rows.append(f'<div class="qr">{qr}<small>Scan with any UPI app</small></div>')
    if due and RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
        rows.append(f'<a class="btn" href="/pay/{e(cust["pay_token"])}/razorpay">Card / UPI / netbanking (Razorpay)</a>')
    if due and DEMO_PAYMENTS:
        rows.append(f'''<button class="btn ghost" id="demo">Demo: simulate this payment</button>
<p class="note" id="demo-note">Books a test payment so you can watch the shop's ledger update by itself.</p>''')
    if not due:
        rows.append('<p class="done">Sab chukta. Nothing is due. 🙏</p>')
    elif not rows:
        rows.append('<p class="note">The shop has not set up online payment yet. Please pay at the counter.</p>')
    amount = ledger.rs(due)
    return f"""<!doctype html><html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pay {e(SHOP_NAME)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+Devanagari:wght@400;600&display=swap" rel="stylesheet">
<style>
:root{{--bg:#f6f5f1;--card:#fff;--ink:#14161a;--mute:#6b6f76;--line:#e7e5df;--acc:#0f7b5f;--acc-ink:#fff}}
*{{box-sizing:border-box}}body{{margin:0;font-family:Inter,"Noto Sans Devanagari",system-ui,sans-serif;background:var(--bg);color:var(--ink);
display:grid;place-items:center;min-height:100vh;padding:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:28px 24px;max-width:380px;width:100%;
box-shadow:0 1px 2px rgba(0,0,0,.04),0 12px 32px -12px rgba(0,0,0,.12)}}
.shop{{font-size:13px;color:var(--mute);letter-spacing:.02em}}h1{{font-size:15px;font-weight:500;margin:14px 0 4px;color:var(--mute)}}
.amt{{font-size:44px;font-weight:700;letter-spacing:-.02em;margin:0 0 20px;font-variant-numeric:tabular-nums}}
.btn{{display:block;width:100%;text-align:center;padding:14px;border-radius:12px;border:1px solid var(--line);background:#fff;
color:var(--ink);font:600 15px Inter,sans-serif;text-decoration:none;margin-top:10px;cursor:pointer}}
.btn.primary{{background:var(--acc);color:var(--acc-ink);border-color:var(--acc)}}.btn.ghost{{border-style:dashed}}
.qr{{margin:16px auto 4px;text-align:center}}.qr svg{{width:180px;height:180px}}.qr small,.note{{display:block;color:var(--mute);font-size:12px;margin-top:6px;text-align:center}}
.done{{font-size:18px;text-align:center}}
</style></head><body><main class="card">
<div class="shop">{e(SHOP_NAME)} · BolKhata</div>
<h1>{e(cust["name"])} ji, aapka baaki</h1>
<p class="amt" id="amt">{amount}</p>
{''.join(rows)}
</main>
<script>
const b=document.getElementById('demo');
if(b)b.onclick=async()=>{{b.disabled=true;b.textContent='Paying…';
 const r=await fetch('/api/payments/simulate',{{method:'POST',headers:{{'content-type':'application/json','x-bolkhata':'1'}},
  body:JSON.stringify({{token:{json.dumps(cust["pay_token"])}}})}});
 const d=await r.json();if(r.ok){{document.getElementById('amt').textContent=d.balance_text;b.textContent='Paid ✓ The shop just heard about it.';}}
 else{{b.textContent=d.detail||'Could not pay';}}}};
</script></body></html>"""


@router.get("/pay/{token}", response_class=HTMLResponse)
def pay_page(token: str):
    cust = ledger.customer_by_token(token)
    if not cust:
        raise HTTPException(404, "link not found")
    return HTMLResponse(_page(cust), headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def _razorpay(path: str, body: dict) -> dict:
    auth = base64.b64encode(f"{RAZORPAY_KEY_ID}:{RAZORPAY_KEY_SECRET}".encode()).decode()
    req = urllib.request.Request(f"https://api.razorpay.com/v1/{path}", data=json.dumps(body).encode(),
                                 method="POST", headers={"authorization": f"Basic {auth}",
                                                         "content-type": "application/json",
                                                         "user-agent": "BolKhata/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


@router.get("/pay/{token}/razorpay")
def pay_razorpay(token: str, request: Request):
    if not (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET):
        raise HTTPException(404, "Razorpay not set up")
    cust = ledger.customer_by_token(token)
    if not cust or cust["balance"] <= 0:
        raise HTTPException(404, "nothing to pay")
    try:
        link = _razorpay("payment_links", {
            "amount": int(round(cust["balance"] * 100)), "currency": "INR",
            "description": f"Udhaar at {SHOP_NAME}", "customer": {"name": cust["name"]},
            "notes": {"bolkhata_token": token},
            "callback_url": f"{base_url(request)}/pay/{token}", "callback_method": "get"})
    except Exception as exc:
        raise HTTPException(502, f"Razorpay error: {type(exc).__name__}")
    return RedirectResponse(link["short_url"], status_code=303)


def verify_signature(body: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


@router.post("/api/payments/razorpay")
async def razorpay_webhook(request: Request):
    """Razorpay calls this when money arrives. Exempt from the X-BolKhata header (Razorpay cannot
    send it); the HMAC signature over the raw body proves the call is real instead."""
    if not RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(503, "webhook secret not set")
    body = await request.body()
    if not verify_signature(body, request.headers.get("x-razorpay-signature", ""), RAZORPAY_WEBHOOK_SECRET):
        raise HTTPException(401, "bad signature")
    ev = json.loads(body or b"{}")
    pl = ev.get("payload", {})
    pay = (pl.get("payment") or {}).get("entity") or {}
    link = (pl.get("payment_link") or {}).get("entity") or {}
    notes = {**(link.get("notes") or {}), **(pay.get("notes") or {})}
    token = notes.get("bolkhata_token")
    if ev.get("event") not in ("payment_link.paid", "payment.captured") or not token or not pay.get("id"):
        return {"ok": True, "booked": False}  # not ours or not money; acknowledge so Razorpay stops retrying
    cust = ledger.customer_by_token(token)
    if not cust:
        return {"ok": True, "booked": False}
    res = ledger.record_external_payment(cust["id"], pay["amount"] / 100, "razorpay", f"razorpay:{pay['id']}")
    return {"ok": True, "booked": bool(res)}


class Simulate(BaseModel):
    token: str = Field(min_length=4, max_length=40)
    amount: float | None = Field(default=None, gt=0, lt=10_000_000)


@router.post("/api/payments/simulate")
def simulate(req: Simulate):
    if not DEMO_PAYMENTS:
        raise HTTPException(403, "demo payments are off")
    cust = ledger.customer_by_token(req.token)
    if not cust:
        raise HTTPException(404, "link not found")
    # A demo payment can never be more than what is actually owed.
    amount = min(req.amount or cust["balance"], cust["balance"])
    if amount <= 0:
        raise HTTPException(400, "nothing due")
    import secrets
    res = ledger.record_external_payment(cust["id"], amount, "upi", f"demo:{secrets.token_hex(8)}")
    return {**res, "balance_text": ledger.rs(max(res["balance"], 0))}


@router.get("/api/payments/feed")
def feed(after: int = -1, lang: str = "hi"):
    return ledger.payment_feed(after, "en" if lang == "en" else "hi")


def webhook_exempt(path: str) -> bool:
    return path == "/api/payments/razorpay"


__all__ = ["router", "status", "base_url", "webhook_exempt", "verify_signature", "JSONResponse"]
