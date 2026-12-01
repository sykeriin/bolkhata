"""How BolKhata understands a sentence, and how it explains what it understood.

With GROQ_API_KEY (or ANTHROPIC_API_KEY) set, a language model reads every sentence and
returns intent, name, amount and a one-line reason. The rule parser still runs on every
sentence: it is the fallback when there is no key, the call fails or the daily cap is used,
and it guards the money, since a model may not invent an amount that was never said.
Without a key the rules explain themselves by naming the word that decided the intent.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import urllib.request

from .nlu import (CREDIT_WORDS, GIVE_WORDS, PAYMENT_WORDS, QUERY_WORDS, REMIND_WORDS, TOTAL_WORDS,
                  TODAY_WORDS, UNDO_WORDS, PHONE_WORDS, NEW_WORDS, ACCOUNT_WORDS, YES_WORDS, Parsed, _tokenize, match_form, parse)

def _key(name: str) -> str:
    """A key copied unchanged from .env.example ("your-...-here") counts as not set."""
    v = os.environ.get(name, "").strip()
    return "" if v.startswith("your-") else v


GROQ_API_KEY = _key("GROQ_API_KEY")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
ANTHROPIC_API_KEY = _key("ANTHROPIC_API_KEY")
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
LLM_DAILY_LIMIT = int(os.environ.get("LLM_DAILY_LIMIT", "300") or 0)
_calls = {"day": "", "n": 0}

INTENTS = {"credit", "payment", "balance", "total", "today", "remind", "undo", "phone",
           "new_account", "yes", "unknown"}


def provider() -> str | None:
    if GROQ_API_KEY:
        return "groq"
    if ANTHROPIC_API_KEY:
        return "claude"
    return None


_PROMPT = """You are the bookkeeper inside BolKhata, a voice ledger for a small Indian kirana shop.
The shopkeeper speaks Hindi, Hinglish or English, and speech-to-text may garble words.
Work out what they want and answer with one JSON object only:
{"intent": "...", "name": "..." or null, "amount": number or null, "phone": "10 digits" or null, "reason": "..."}

intent is one of:
- "credit": the customer took goods or cash on udhaar, so they owe MORE.
  e.g. "Ramesh ko 200 udhaar", "Mohan took rice for 150", "I gave Sita 100", "Pappu ne 500 ka saman liya"
- "payment": the customer paid money back, so they owe LESS.
  e.g. "Ramesh ne 200 diye", "Rom deposited 300", "Sita se 50 mile", "Gupta ji ne hisaab chukaya 400"
- "balance": how much ONE named customer owes. "total": how much everyone owes together
  ("total due", "kul kitna baaki", "sabka milake", "how much is pending overall").
- "today": today's summary. "remind": send a customer a payment reminder.
- "undo": remove the last entry. "phone": save a customer's phone number.
- "new_account": open a new customer account ("Kabir ka naya khata kholo").
- "yes": a bare confirmation like "haan", "ok", "theek hai".
- "unknown": anything that is not about the shop ledger.

Rules:
- amount is rupees as a plain number: "do sau" = 200, "dedh hazar" = 1500, "sava sau" = 125, "dhai sau" = 250.
- Never invent an amount or a name that was not said. Use null when it was not said.
- If the name sounds like a known customer (even in another script), copy the known spelling exactly.
- Keep honorifics that were spoken, like "ji" or "bhaiya".
- Pronouns like "inka", "uska", "him", "them" are not names: use name null.
- reason: one short sentence (at most 16 words) in {lang}, the way a sharp munim would explain the entry:
  quote the words that decided it, then say what that means for the money. Examples:
  "“उधार दिए” से साफ़ है कि मोहन ने सामान लिया, उनका बाकी बढ़ेगा"
  "“paid” means money came in from Sunita, so her balance goes down"
  Do not do arithmetic and do not state balances.

Known customers: {names}"""


def _system(lang: str, names: list[str]) -> str:
    return (_PROMPT.replace("{lang}", "Hindi written in Devanagari" if lang == "hi" else "simple English")
            .replace("{names}", ", ".join(names[:60]) or "(none yet)"))


def _post(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json",
                                          "user-agent": "BolKhata/1.0", **headers})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read())


def _ask_model(text: str, system: str) -> str:
    if GROQ_API_KEY:
        body = {"model": GROQ_MODEL, "temperature": 0, "max_completion_tokens": 400,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}
        if "gpt-oss" in GROQ_MODEL:  # reasoning models: think briefly, return only the answer
            body.update(include_reasoning=False, reasoning_effort="low")
        out = _post("https://api.groq.com/openai/v1/chat/completions", body,
                    {"authorization": f"Bearer {GROQ_API_KEY}"})
        return out["choices"][0]["message"]["content"]
    out = _post("https://api.anthropic.com/v1/messages",
                {"model": LLM_MODEL, "max_tokens": 200, "system": system,
                 "messages": [{"role": "user", "content": text}]},
                {"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"})
    return out["content"][0]["text"]


def _clean(raw: str) -> dict | None:
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    d = json.loads(m.group(0))
    intent = str(d.get("intent", "")).strip().lower()
    if intent not in INTENTS:
        return None
    name = d.get("name")
    name = str(name).strip()[:40] if name not in (None, "", "null") else None
    amount = d.get("amount")
    try:
        amount = float(amount) if amount not in (None, "", "null") else None
    except (TypeError, ValueError):
        amount = None
    if amount is not None and not (0 < amount < 10_000_000):
        amount = None
    phone = re.sub(r"\D", "", str(d.get("phone") or ""))[-10:] or None
    if phone and len(phone) != 10:
        phone = None
    return {"intent": intent, "name": name, "amount": amount, "phone": phone,
            "reason": str(d.get("reason") or "").strip()[:160]}


def ask_ai(text: str, lang: str, names: list[str]) -> dict | None:
    """Model reading of the sentence, or None (no key, daily cap reached, error, bad JSON)."""
    if not provider():
        return None
    today = datetime.date.today().isoformat()
    if _calls["day"] != today:
        _calls.update(day=today, n=0)
    if _calls["n"] >= LLM_DAILY_LIMIT:
        return None
    _calls["n"] += 1
    try:
        return _clean(_ask_model(text, _system(lang, names)))
    except Exception:
        return None


# ---------------------------------------------------------------- explanations

_MEANING = {
    "credit": {"hi": "उधार, बाकी बढ़ेगा", "en": "udhaar, so they owe more"},
    "payment": {"hi": "पैसा आया, बाकी घटेगा", "en": "money came in, so they owe less"},
    "balance": {"hi": "एक ग्राहक का बाकी पूछा", "en": "asking one customer's balance"},
    "total": {"hi": "सबका कुल बाकी पूछा", "en": "asking the total due"},
    "today": {"hi": "आज का हिसाब पूछा", "en": "asking for today's summary"},
    "remind": {"hi": "याद दिलाना है", "en": "a reminder is wanted"},
    "undo": {"hi": "पिछली एंट्री हटानी है", "en": "remove the last entry"},
    "phone": {"hi": "नंबर सेव करना है", "en": "save a phone number"},
    "new_account": {"hi": "नया खाता खोलना है", "en": "open a new account"},
    "yes": {"hi": "पिछली बात की हाँ", "en": "confirming the last question"},
}
_CUES = {
    "credit": CREDIT_WORDS | GIVE_WORDS | {"ko"},
    "payment": PAYMENT_WORDS | GIVE_WORDS | {"ne", "se", "from"},
    "balance": QUERY_WORDS, "total": TOTAL_WORDS | QUERY_WORDS, "today": TODAY_WORDS,
    "remind": REMIND_WORDS, "undo": UNDO_WORDS, "phone": PHONE_WORDS,
    "new_account": NEW_WORDS | ACCOUNT_WORDS, "yes": YES_WORDS,
}


def explain_rules(text: str, p: Parsed, lang: str) -> str:
    """One line saying which spoken words decided the rule parser's reading."""
    lg = "hi" if lang == "hi" else "en"
    if p.intent not in _MEANING:
        return ""
    cues = [t for t in _tokenize(text) if match_form(t) in _CUES[p.intent]][:3]
    said = " + ".join(f"“{c}”" for c in cues)
    meaning = _MEANING[p.intent][lg]
    return f"{said} → {meaning}" if said else meaning


def to_parsed(ai: dict) -> Parsed:
    return Parsed(ai["intent"], name=ai["name"], amount=ai["amount"], phone=ai["phone"])


def amount_ok(ai: dict, rules: Parsed) -> bool:
    """A model may not change the money. If the rules heard numbers, the model's amount must be one of them."""
    if ai["amount"] is None:
        return True
    heard = {v for _, _, v in rules.debug.get("runs", [])}
    return not heard or ai["amount"] in heard


_OVERRULED = {"hi": "AI ने {a} सुना, पर यह रकम बोली नहीं गई, इसलिए नियमों वाला मतलब रखा",
              "en": "AI heard {a}, but that amount was never said, so the rules' reading was kept"}
_DISAGREE = {"hi": "नियम कहते: {r}", "en": "rules alone would say: {r}"}


def understand(text: str, lang: str, names: list[str]) -> tuple[Parsed, dict]:
    """Decide what the sentence means. Returns the reading and a short account of how it was reached."""
    lg = "hi" if lang == "hi" else "en"
    rules = parse(text)
    info = {"source": "rules", "provider": None, "why": explain_rules(text, rules, lg)}
    # "200" or "Ramesh" alone usually answers a question BolKhata just asked; the rules handle that.
    if rules.intent in ("amount_only", "name_only") and len(rules.debug.get("tokens", [])) <= 3:
        return rules, info
    # "haan", "inka naya khata" and "uska kitna" lean on the conversation, which the ledger holds.
    if rules.intent in ("yes", "new_account") or rules.note == "pronoun":
        return rules, info
    ai = ask_ai(text, lg, names)
    if ai is None:
        return rules, info
    if not amount_ok(ai, rules):
        info["why"] = _OVERRULED[lg].format(a=f"₹{ai['amount']:g}")
        return rules, info
    solid = rules.intent not in ("unknown", "name_only", "amount_only") and rules.confidence >= 0.7
    if ai["intent"] == "unknown" and solid:
        return rules, info  # the rules found clear ledger words; trust them over a shrug
    # A reading that needs a customer but names none can't be acted on; clear rules beat it.
    if solid and ai["intent"] != rules.intent and not ai["name"] \
            and ai["intent"] in ("credit", "payment", "balance", "remind", "phone"):
        return rules, info
    p = to_parsed(ai)
    if p.intent == "phone" and not p.phone:
        p.phone = rules.phone
    info = {"source": "ai", "provider": provider(), "why": ai["reason"] or explain_rules(text, p, lg)}
    if rules.intent != p.intent and rules.intent in _MEANING:
        info["rules_said"] = _DISAGREE[lg].format(r=_MEANING[rules.intent][lg])
    return p, info
