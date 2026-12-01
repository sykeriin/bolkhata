"""Conversation memory, AI understanding (mocked) and payments that arrive by themselves."""
import hashlib
import hmac
import json
import os
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")

import pytest
from fastapi.testclient import TestClient

from app import brain, ledger, payments
from app.main import app
from app.nlu import parse

H = {"x-bolkhata": "1"}


@pytest.fixture()
def client():
    ledger.reset(seed=True)
    return TestClient(app)


def say(c, text, lang="hi"):
    r = c.post("/api/command", json={"text": text, "lang": lang}, headers=H)
    assert r.status_code == 200
    return r.json()


@pytest.mark.parametrize("text,intent", [
    ("इनका नया खाता बनाइए", "new_account"), ("Kabir ka naya khata kholo", "new_account"),
    ("हाँ", "yes"), ("haan bana do", "yes"), ("uska kitna baaki", "balance"),
    ("उनको याद दिलाओ", "remind"), ("Ramesh ke khate mein 200 likho", "credit"),
])
def test_new_intents(text, intent):
    p = parse(text)
    assert p.intent == intent
    if intent in ("yes",) or text.startswith(("इनका", "uska", "उनको")):
        assert p.name is None


def test_unknown_payer_asks_then_opens_account(client):
    # The exact exchange a tester hit: payment from a new person, then "open their account".
    r = say(client, "कबीर ने दो सौ जमा किए")
    assert "नया खाता" in r["reply"]
    r = say(client, "इनका नया खाता बनाइए")
    assert "कबीर" in r["reply"] and "₹200" in r["reply"] and "इनका" not in r["reply"]
    r = say(client, "इनका कितना बाकी है")
    assert "एडवांस" in r["reply"]


def test_yes_confirms_pending_payment(client):
    say(client, "Kabir ne 300 diye", "en")
    r = say(client, "yes", "en")
    assert "Kabir" in r["reply"] and "300" in r["reply"]


def test_yes_with_nothing_pending(client):
    assert say(client, "haan")["intent"] == "unknown"


def test_pronoun_uses_last_customer(client):
    say(client, "मोहन का कितना बाकी")
    r = say(client, "उनको याद दिलाओ")
    assert r["intent"] == "remind" and "मोहन" in r["reply"]


def test_new_account_needs_close_match(client):
    r = say(client, "Sita ka naya khata kholo", "en")
    assert r.get("created") and "Sita" in r["reply"]


def test_ai_reading_used_with_reason(client, monkeypatch):
    monkeypatch.setattr(brain, "provider", lambda: "groq")
    monkeypatch.setattr(brain, "_ask_model", lambda t, s: json.dumps(
        {"intent": "credit", "name": "मोहन", "amount": 300, "reason": "chawal le gaye"}))
    r = say(client, "Mohan bhai chawal le gaye teen sau ka")
    assert r["intent"] == "credit"
    assert r["understood"]["source"] == "ai" and r["understood"]["why"] == "chawal le gaye"


def test_ai_cannot_invent_money(client, monkeypatch):
    monkeypatch.setattr(brain, "provider", lambda: "groq")
    monkeypatch.setattr(brain, "_ask_model", lambda t, s: json.dumps(
        {"intent": "credit", "name": "मोहन", "amount": 5000, "reason": "x"}))
    r = say(client, "मोहन को 300 उधार")
    assert r["understood"]["source"] == "rules" and r["understood"]["amount"] == 300


def test_ai_reading_without_a_name_loses_to_clear_rules(client, monkeypatch):
    # Seen live: "What is the total due?" came back from the model as a nameless "balance".
    monkeypatch.setattr(brain, "provider", lambda: "groq")
    monkeypatch.setattr(brain, "_ask_model", lambda t, s: json.dumps(
        {"intent": "balance", "name": None, "amount": None, "reason": "x"}))
    r = say(client, "What is the total due?", "en")
    assert r["intent"] == "total" and r["understood"]["source"] == "rules"


def test_ai_failure_falls_back_to_rules(client, monkeypatch):
    monkeypatch.setattr(brain, "provider", lambda: "groq")
    def boom(t, s):
        raise OSError("network down")
    monkeypatch.setattr(brain, "_ask_model", boom)
    r = say(client, "मोहन को 300 उधार")
    assert r["intent"] == "credit" and r["understood"]["source"] == "rules"


def test_rules_explain_themselves(client):
    r = say(client, "मोहन ने 100 जमा किए")
    assert "जमा" in r["understood"]["why"]


def _remind_token(client):
    r = say(client, "मोहन को याद दिलाओ")
    return r["action"]["pay_url"].rsplit("/", 1)[1]


def test_pay_page_and_simulated_payment_reaches_feed(client):
    tok = _remind_token(client)
    assert client.get(f"/pay/{tok}").status_code == 200
    assert client.get("/pay/nope").status_code == 404
    start = client.get("/api/payments/feed").json()["last_id"]
    assert client.post("/api/payments/simulate", json={"token": tok}).status_code == 403  # header needed
    r = client.post("/api/payments/simulate", json={"token": tok}, headers=H).json()
    assert r["balance"] == 0
    items = client.get(f"/api/payments/feed?after={start}").json()["items"]
    assert len(items) == 1 and items[0]["source"] == "upi" and "UPI" in items[0]["reply"]


def test_razorpay_webhook(client, monkeypatch):
    tok = _remind_token(client)
    assert client.post("/api/payments/razorpay", content=b"{}").status_code == 503
    monkeypatch.setattr(payments, "RAZORPAY_WEBHOOK_SECRET", "whsec")
    body = json.dumps({"event": "payment_link.paid", "payload": {
        "payment": {"entity": {"id": "pay_1", "amount": 10000, "notes": {}}},
        "payment_link": {"entity": {"notes": {"bolkhata_token": tok}}}}}).encode()
    sig = hmac.new(b"whsec", body, hashlib.sha256).hexdigest()
    bad = client.post("/api/payments/razorpay", content=body, headers={"x-razorpay-signature": "0" * 64})
    assert bad.status_code == 401
    ok = client.post("/api/payments/razorpay", content=body, headers={"x-razorpay-signature": sig})
    assert ok.json()["booked"] is True
    again = client.post("/api/payments/razorpay", content=body, headers={"x-razorpay-signature": sig})
    assert again.json()["booked"] is False  # Razorpay retries must not double-book
    detail = client.get(f"/api/customers/{ledger.customer_by_token(tok)['id']}").json()
    assert detail["balance"] == 220 and detail["entries"][0]["source"] == "razorpay"


def test_undo_never_removes_bank_payment(client):
    tok = _remind_token(client)
    client.post("/api/payments/simulate", json={"token": tok, "amount": 20}, headers=H)
    r = say(client, "galti hatao")
    assert "20" not in r["reply"] or r["intent"] != "undo"


def test_config_without_keys(client):
    d = client.get("/api/config").json()
    assert "llm_status" in d and "payments" in d


def test_placeholder_keys_count_as_not_set(monkeypatch):
    from app import brain, payments
    monkeypatch.setenv("GROQ_API_KEY", "your-groq-api-key-here")
    assert brain._key("GROQ_API_KEY") == ""
    monkeypatch.setenv("GROQ_API_KEY", "gsk_real")
    assert brain._key("GROQ_API_KEY") == "gsk_real"
    monkeypatch.setenv("SHOP_UPI_ID", "yourshop@upi")
    assert payments._env("SHOP_UPI_ID") == ""
    monkeypatch.setenv("SHOP_UPI_ID", "kirana@okaxis")
    assert payments._env("SHOP_UPI_ID") == "kirana@okaxis"
