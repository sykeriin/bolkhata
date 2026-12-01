"""SQLite-backed udhaar ledger plus the spoken replies for each action."""
from __future__ import annotations

import difflib
import json
import os
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from .nlu import HONORIFICS, Parsed, match_form, name_key, transliterate

IST = timezone(timedelta(hours=5, minutes=30))
DB_PATH = os.environ.get("DB_PATH", "data/bolkhata.db")
_lock = threading.Lock()


def _conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db(seed: bool = True) -> None:
    with _lock, _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS customers(
              id INTEGER PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL,
              phone TEXT, created_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS entries(
              id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id),
              kind TEXT NOT NULL CHECK(kind IN ('credit','payment')), amount REAL NOT NULL,
              said TEXT, created_at REAL NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS pending(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT);
            CREATE TABLE IF NOT EXISTS ctx(k TEXT PRIMARY KEY, v TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS ext_payments(
              ref TEXT PRIMARY KEY, provider TEXT NOT NULL, entry_id INTEGER, created_at REAL NOT NULL);
            """
        )
        # columns added after the first release; older databases get them here
        if "source" not in {r[1] for r in c.execute("PRAGMA table_info(entries)")}:
            c.execute("ALTER TABLE entries ADD COLUMN source TEXT NOT NULL DEFAULT 'voice'")
        if "pay_token" not in {r[1] for r in c.execute("PRAGMA table_info(customers)")}:
            c.execute("ALTER TABLE customers ADD COLUMN pay_token TEXT")
        empty = c.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0
    if seed and empty:
        seed_demo()


def reset(seed: bool = True) -> None:
    with _lock, _conn() as c:
        c.executescript("DELETE FROM entries; DELETE FROM customers; DELETE FROM pending; DELETE FROM ctx; DELETE FROM ext_payments;")
    if seed:
        seed_demo()


def seed_demo() -> None:
    now = time.time()
    demo = [
        ("सुनीता", "9876500011", [("credit", 450, 3), ("credit", 300, 2), ("payment", 150, 1)]),
        ("मोहन", None, [("credit", 820, 6), ("payment", 500, 4)]),
        ("गुप्ता जी", "9876500022", [("credit", 1200, 9)]),
    ]
    with _lock, _conn() as c:
        for name, phone, ents in demo:
            cid = c.execute(
                "INSERT INTO customers(name,key,phone,created_at) VALUES(?,?,?,?)",
                (name, name_key(name), phone, now - 10 * 86400),
            ).lastrowid
            for kind, amt, days_ago in ents:
                c.execute(
                    "INSERT INTO entries(customer_id,kind,amount,said,created_at) VALUES(?,?,?,?,?)",
                    (cid, kind, amt, None, now - days_ago * 86400),
                )


# ---------------------------------------------------------------- queries

def _balance(c: sqlite3.Connection, cid: int) -> float:
    r = c.execute(
        "SELECT COALESCE(SUM(CASE kind WHEN 'credit' THEN amount ELSE -amount END),0) "
        "FROM entries WHERE customer_id=? AND deleted=0", (cid,)).fetchone()
    return float(r[0])


def find_customer(c: sqlite3.Connection, name: str, strict: bool = False) -> sqlite3.Row | None:
    key = name_key(name)
    rows = c.execute("SELECT * FROM customers").fetchall()
    best, score = None, 0.0
    for r in rows:
        s = 1.0 if r["key"] == key else difflib.SequenceMatcher(None, r["key"], key).ratio()
        # "Gupta" should find "Gupta ji", "Ramesh" should find "Ramesh Kumar"
        if key and (r["key"].split()[0] == key.split()[0]):
            s = max(s, 0.9)
        if s > score:
            best, score = r, s
    # Opening a new account needs a near-exact match: "Sita" must not land on "Sunita".
    return best if score >= (0.9 if strict else 0.78) else None


def state() -> dict:
    with _lock, _conn() as c:
        customers = []
        for r in c.execute("SELECT * FROM customers ORDER BY id").fetchall():
            last = c.execute(
                "SELECT created_at FROM entries WHERE customer_id=? AND deleted=0 "
                "ORDER BY created_at DESC LIMIT 1", (r["id"],)).fetchone()
            customers.append({
                "id": r["id"], "name": r["name"], "phone": r["phone"],
                "balance": _balance(c, r["id"]),
                "last_at": last[0] if last else r["created_at"],
            })
        customers.sort(key=lambda x: (-x["balance"], -x["last_at"]))
        recent = [dict(e) for e in c.execute(
            "SELECT e.id, e.kind, e.amount, e.said, e.source, e.created_at, c.name, c.id AS customer_id "
            "FROM entries e JOIN customers c ON c.id=e.customer_id WHERE e.deleted=0 "
            "ORDER BY e.created_at DESC, e.id DESC LIMIT 12").fetchall()]
        t0 = _today_start()
        today = c.execute(
            "SELECT kind, COALESCE(SUM(amount),0) FROM entries WHERE deleted=0 AND created_at>=? "
            "GROUP BY kind", (t0,)).fetchall()
        td = {k: float(v) for k, v in today}
    return {
        "customers": customers,
        "recent": recent,
        "total_due": sum(max(0, x["balance"]) for x in customers),
        "today": {"credit": td.get("credit", 0.0), "payment": td.get("payment", 0.0)},
    }


def customer_detail(cid: int) -> dict | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
        if not r:
            return None
        ents = [dict(e) for e in c.execute(
            "SELECT id, kind, amount, said, source, created_at FROM entries WHERE customer_id=? AND deleted=0 "
            "ORDER BY created_at DESC, id DESC", (cid,)).fetchall()]
        return {"id": r["id"], "name": r["name"], "phone": r["phone"],
                "balance": _balance(c, cid), "entries": ents, "pay_token": pay_token(c, cid)}


# ---------------------------------------------------------------- payments from outside (UPI, Razorpay)

def pay_token(c: sqlite3.Connection, cid: int) -> str:
    """Unguessable id for a customer's pay page, so links never expose row ids."""
    r = c.execute("SELECT pay_token FROM customers WHERE id=?", (cid,)).fetchone()
    if r and r[0]:
        return r[0]
    tok = secrets.token_urlsafe(9)
    c.execute("UPDATE customers SET pay_token=? WHERE id=?", (tok, cid))
    return tok


def customer_by_token(token: str) -> dict | None:
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM customers WHERE pay_token=?", (token,)).fetchone()
        if not r:
            return None
        return {"id": r["id"], "name": r["name"], "phone": r["phone"],
                "balance": _balance(c, r["id"]), "pay_token": token}


def record_external_payment(cid: int, amount: float, provider: str, ref: str) -> dict | None:
    """Book money that arrived through a payment provider. Providers resend webhooks,
    so the same ref is only ever booked once. Returns None for a repeat or an unknown customer."""
    with _lock, _conn() as c:
        if c.execute("SELECT 1 FROM ext_payments WHERE ref=?", (ref,)).fetchone():
            return None
        cust = c.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
        if not cust:
            return None
        now = time.time()
        eid = c.execute("INSERT INTO entries(customer_id,kind,amount,said,source,created_at) "
                        "VALUES(?,?,?,?,?,?)", (cid, "payment", amount, None, provider, now)).lastrowid
        c.execute("INSERT INTO ext_payments(ref,provider,entry_id,created_at) VALUES(?,?,?,?)",
                  (ref, provider, eid, now))
        return {"entry_id": eid, "customer_id": cid, "name": cust["name"], "amount": amount,
                "balance": _balance(c, cid)}


def payment_feed(after: int, lang: str) -> dict:
    """Payments that arrived by themselves after entry id `after`, each with a line to read aloud.
    after < 0 only reports where the feed is now."""
    with _lock, _conn() as c:
        last = c.execute("SELECT COALESCE(MAX(id),0) FROM entries").fetchone()[0]
        if after < 0:
            return {"last_id": last, "items": []}
        rows = c.execute(
            "SELECT e.id, e.amount, e.source, c.name, c.id AS cid FROM entries e "
            "JOIN customers c ON c.id=e.customer_id WHERE e.id>? AND e.deleted=0 AND e.source!='voice' "
            "ORDER BY e.id LIMIT 10", (after,)).fetchall()
        items = []
        for r in rows:
            bal = _balance(c, r["cid"])
            key = "paid_in" if bal > 0 else "paid_in_clear"
            items.append({"id": r["id"], "customer_id": r["cid"], "name": r["name"], "amount": r["amount"],
                          "source": r["source"], "balance": bal,
                          "reply": _t(key, lang, n=r["name"], a=rs(r["amount"]), b=rs(bal))})
    return {"last_id": last, "items": items}


def _today_start() -> float:
    now = datetime.now(IST)
    return now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


# ---------------------------------------------------------------- replies

def rs(v: float) -> str:
    v = round(v, 2)
    n = int(v) if v == int(v) else v
    s = f"{n}"
    if isinstance(n, int) and n >= 1000:  # Indian grouping 1,23,456
        t = str(n)
        head, tail = t[:-3], t[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return "₹" + s


T = {
    "credit": {
        "hi": "{n} के खाते में {a} उधार लिखा। अब कुल बाकी {b}।",
        "en": "Added {a} credit for {n}. {n} now owes {b}.",
    },
    "credit_new": {
        "hi": "नया खाता: {n}। {a} उधार लिखा।",
        "en": "New customer {n}. Added {a} credit.",
    },
    "payment": {
        "hi": "{n} से {a} जमा हुए। अब बाकी {b}।",
        "en": "Received {a} from {n}. {n} now owes {b}.",
    },
    "payment_clear": {
        "hi": "{n} से {a} जमा हुए। हिसाब बराबर, अब कुछ बाकी नहीं।",
        "en": "Received {a} from {n}. All settled, nothing due.",
    },
    "payment_advance": {
        "hi": "{n} से {a} जमा हुए। अब {n} का {b} एडवांस है।",
        "en": "Received {a} from {n}. {n} now has {b} in advance.",
    },
    "balance": {
        "hi": "{n} पर {b} बाकी है।",
        "en": "{n} owes {b}.",
    },
    "balance_advance": {
        "hi": "{n} का कुछ बाकी नहीं, उल्टा {b} एडवांस जमा है।",
        "en": "{n} owes nothing and has {b} in advance.",
    },
    "balance_zero": {
        "hi": "{n} का हिसाब बराबर है, कुछ बाकी नहीं।",
        "en": "{n} is all settled. Nothing due.",
    },
    "total": {
        "hi": "कुल {b} उधार बाकी है, {k} ग्राहकों पर। सबसे ज़्यादा {top} पर, {tb}।",
        "en": "Total due is {b} across {k} customers. Highest is {top} with {tb}.",
    },
    "total_zero": {
        "hi": "किसी पर कुछ बाकी नहीं है।",
        "en": "Nobody owes you anything right now.",
    },
    "today": {
        "hi": "आज {c} उधार दिया और {p} वसूल हुए।",
        "en": "Today you gave {c} on credit and collected {p}.",
    },
    "remind": {
        "hi": "{n} के लिए {b} का रिमाइंडर तैयार है। WhatsApp बटन दबाइए।",
        "en": "Reminder for {n} about {b} is ready. Tap the WhatsApp button.",
    },
    "remind_zero": {
        "hi": "{n} पर कुछ बाकी नहीं, याद दिलाने की ज़रूरत नहीं।",
        "en": "{n} owes nothing, so no reminder is needed.",
    },
    "phone": {
        "hi": "{n} का नंबर सेव हो गया।",
        "en": "Saved {n}'s number.",
    },
    "undo": {
        "hi": "पिछली एंट्री हटा दी: {n}, {a} {k}।",
        "en": "Removed the last entry: {n}, {a} {k}.",
    },
    "undo_none": {
        "hi": "हटाने के लिए कोई एंट्री नहीं है।",
        "en": "There is no entry to remove.",
    },
    "ask_amount": {
        "hi": "{n} के लिए कितने रुपये?",
        "en": "How much for {n}?",
    },
    "ask_name": {
        "hi": "{a} किसके खाते में?",
        "en": "Whose account is {a} for?",
    },
    "ask_what": {
        "hi": "{n} का क्या करना है? जैसे बोलिए: '{n} को 200 उधार' या '{n} का हिसाब'।",
        "en": "What about {n}? Say, for example, '{n} took 200 on credit' or 'how much does {n} owe'.",
    },
    "not_found": {
        "hi": "{n} नाम का कोई खाता नहीं मिला।",
        "en": "I could not find a customer called {n}.",
    },
    "unknown": {
        "hi": "माफ़ कीजिए, समझ नहीं आया। ऐसे बोलिए: 'रमेश को 200 रुपये उधार दिए'।",
        "en": "Sorry, I didn't get that. Try: 'Ramesh took 200 rupees on credit'.",
    },
}
T["paid_in"] = {"hi": "{n} ने UPI से {a} भेजे। खाते में अपने आप जमा हो गए। अब बाकी {b}।",
                "en": "{n} paid {a} by UPI. It is already in the khata. {n} now owes {b}."}
T["paid_in_clear"] = {"hi": "{n} ने UPI से {a} भेजे। खाते में अपने आप जमा हो गए। हिसाब बराबर।",
                      "en": "{n} paid {a} by UPI. It is already in the khata. All settled."}
T["remind_pay"] = {"hi": "{n} के लिए {b} का रिमाइंडर तैयार है, साथ में UPI से चुकाने का लिंक। पैसा आते ही खाता अपने आप अपडेट होगा।",
                   "en": "Reminder for {n} about {b} is ready, with a UPI pay link. When they pay, the khata updates by itself."}
T["confirm_new"] = {"hi": "{n} नाम का कोई खाता नहीं मिला। नया खाता बनाकर {a} जमा लिख दूँ? 'हाँ' बोलिए।",
                    "en": "There is no account for {n}. Shall I open one and record {a} paid? Say 'yes'."}
T["account_new"] = {"hi": "नया खाता बना: {n}।", "en": "Opened a new account for {n}."}
T["account_exists"] = {"hi": "{n} का खाता पहले से है। अभी बाकी {b}।",
                       "en": "{n} already has an account. Balance {b}."}
T["ask_who"] = {"hi": "किसका खाता बनाऊँ? नाम बोलिए।", "en": "Whose account should I open? Say the name."}
T["nothing_to_confirm"] = {"hi": "किस बात के लिए हाँ? पूरा बोलिए, जैसे 'रमेश को 200 उधार'।",
                           "en": "Yes to what? Say the whole thing, like 'Ramesh took 200 on credit'."}
KIND_WORD = {"credit": {"hi": "उधार", "en": "credit"}, "payment": {"hi": "जमा", "en": "payment"}}


def _t(key: str, lang: str, **kw) -> str:
    return T[key]["hi" if lang == "hi" else "en"].format(**kw)


def _wa_link(name: str, phone: str | None, due: float, lang: str, pay_url: str | None = None) -> str:
    if lang == "hi":
        last = name.split()[-1] if name.split() else ""
        greet = name if match_form(transliterate(last)) in HONORIFICS or last in ("जी", "भाई", "दीदी") else f"{name} जी"
        msg = (f"नमस्ते {greet}, दुकान के खाते में आपके {rs(due)} बाकी हैं। "
               f"सुविधा से चुका दीजिए। धन्यवाद! (BolKhata से भेजा गया)")
        if pay_url:
            msg += f"\nUPI से तुरंत चुकाएं: {pay_url}"
    else:
        msg = (f"Hello {name}, a balance of {rs(due)} is due on your shop account. "
               f"Please clear it when convenient. Thank you! (sent via BolKhata)")
        if pay_url:
            msg += f"\nPay by UPI: {pay_url}"
    base = f"https://wa.me/91{phone}" if phone else "https://wa.me/"
    return f"{base}?text={quote(msg)}"


# ---------------------------------------------------------------- pending slot

def _get_pending(c) -> dict | None:
    r = c.execute("SELECT data FROM pending WHERE id=1").fetchone()
    if not r or not r[0]:
        return None
    d = json.loads(r[0])
    return d if time.time() - d.get("at", 0) < 120 else None


def _set_pending(c, d: dict | None) -> None:
    c.execute("INSERT OR REPLACE INTO pending(id,data) VALUES(1,?)",
              (json.dumps({**d, "at": time.time()}) if d else None,))


def _get_last(c) -> str | None:
    r = c.execute("SELECT v, at FROM ctx WHERE k='last_name'").fetchone()
    return r[0] if r and time.time() - (r[1] or 0) < 300 else None


def _set_last(c, name: str | None) -> None:
    if name:
        c.execute("INSERT OR REPLACE INTO ctx(k,v,at) VALUES('last_name',?,?)", (name, time.time()))


def _new_customer(c, name: str, phone: str | None = None) -> sqlite3.Row:
    cid = c.execute("INSERT INTO customers(name,key,phone,created_at) VALUES(?,?,?,?)",
                    (name, name_key(name), phone, time.time())).lastrowid
    return c.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()


# ---------------------------------------------------------------- execute

def execute(p: Parsed, said: str, lang: str, pay_base: str | None = None) -> dict:
    """Apply a parsed command. Returns {reply, intent, customer_id?, action?}."""
    with _lock, _conn() as c:
        res = _execute(c, p, said, lang, pay_base)
        _set_last(c, res.pop("_name", None))
        return res


def _execute(c, p: Parsed, said: str, lang: str, pay_base: str | None) -> dict:
    pend = _get_pending(c)
    allow_new = False
    # "इनका", "uska", "this person": the customer from the last exchange
    if not p.name and p.note == "pronoun":
        p.name = (pend or {}).get("name") or _get_last(c)
    # "हाँ" or "इनका नया खाता बनाइए" after "no account for Kabir, shall I open one?"
    if pend and pend.get("confirm_new") and p.intent in ("yes", "new_account") \
            and (not p.name or name_key(p.name) == name_key(pend["name"])):
        p = Parsed(pend["intent"], name=pend["name"], amount=pend["amount"])
        allow_new = True
    # finish a half-said command: "Ramesh ko udhaar" ... "200"
    if pend:
        if p.intent in ("amount_only",) and pend.get("name") and pend.get("intent") in ("credit", "payment"):
            p = Parsed(pend["intent"], name=pend["name"], amount=p.amount)
        elif p.intent == "name_only" and pend.get("amount") is not None:
            p = Parsed(pend.get("intent") or "credit", name=p.name, amount=pend["amount"])
        elif p.intent in ("credit", "payment") and p.amount is None and pend.get("amount") is not None:
            p = Parsed(p.intent, name=p.name or pend.get("name"), amount=pend["amount"])
    _set_pending(c, None)

    if p.intent == "yes":
        return {"intent": "unknown", "reply": _t("nothing_to_confirm", lang)}

    if p.intent == "new_account":
        if not p.name:
            return {"intent": "ask", "reply": _t("ask_who", lang)}
        cust = find_customer(c, p.name, strict=True)
        if cust:
            return {"intent": "account", "customer_id": cust["id"], "_name": cust["name"],
                    "reply": _t("account_exists", lang, n=cust["name"], b=rs(_balance(c, cust["id"])))}
        cust = _new_customer(c, p.name, p.phone)
        return {"intent": "account", "customer_id": cust["id"], "_name": cust["name"], "created": True,
                "reply": _t("account_new", lang, n=cust["name"])}

    if p.intent in ("credit", "payment"):
        if p.amount is None:
            _set_pending(c, {"intent": p.intent, "name": p.name})
            return {"intent": "ask", "reply": _t("ask_amount", lang, n=p.name or "")
                    if p.name else _t("unknown", lang)}
        if not p.name:
            _set_pending(c, {"intent": p.intent, "amount": p.amount})
            return {"intent": "ask", "reply": _t("ask_name", lang, a=rs(p.amount))}
        cust = find_customer(c, p.name)
        created = False
        if not cust:
            if p.intent == "payment" and not allow_new:
                # money from someone with no account: offer to open one instead of a dead end
                _set_pending(c, {"intent": "payment", "name": p.name, "amount": p.amount, "confirm_new": True})
                return {"intent": "ask", "_name": p.name,
                        "reply": _t("confirm_new", lang, n=p.name, a=rs(p.amount))}
            cust = _new_customer(c, p.name)
            created = True
        c.execute("INSERT INTO entries(customer_id,kind,amount,said,created_at) VALUES(?,?,?,?,?)",
                  (cust["id"], p.intent, p.amount, said, time.time()))
        bal = _balance(c, cust["id"])
        n, a = cust["name"], rs(p.amount)
        if p.intent == "credit":
            reply = _t("credit_new", lang, n=n, a=a) if created else _t("credit", lang, n=n, a=a, b=rs(bal))
        elif created:
            reply = _t("account_new", lang, n=n) + " " + _t("payment_advance", lang, n=n, a=a, b=rs(-bal))
        elif bal > 0:
            reply = _t("payment", lang, n=n, a=a, b=rs(bal))
        elif bal == 0:
            reply = _t("payment_clear", lang, n=n, a=a)
        else:
            reply = _t("payment_advance", lang, n=n, a=a, b=rs(-bal))
        return {"intent": p.intent, "reply": reply, "customer_id": cust["id"], "_name": n,
                "amount": p.amount, "balance": bal, "created": created}

    if p.intent == "amount_only":
        _set_pending(c, {"intent": "credit", "amount": p.amount})
        return {"intent": "ask", "reply": _t("ask_name", lang, a=rs(p.amount))}

    if p.intent in ("balance", "remind", "phone", "name_only"):
        if not p.name:
            return {"intent": "unknown", "reply": _t("unknown", lang)}
        cust = find_customer(c, p.name)
        if cust:
            _set_last(c, cust["name"])
        if p.intent == "name_only":
            if cust:
                return {"intent": "ask", "reply": _t("ask_what", lang, n=cust["name"]),
                        "customer_id": cust["id"]}
            return {"intent": "unknown", "reply": _t("unknown", lang)}
        if not cust and p.intent == "phone":
            cust = _new_customer(c, p.name, p.phone)
            return {"intent": "phone", "reply": _t("phone", lang, n=p.name), "customer_id": cust["id"],
                    "_name": p.name}
        if not cust:
            return {"intent": "not_found", "reply": _t("not_found", lang, n=p.name)}
        n, bal = cust["name"], _balance(c, cust["id"])
        if p.intent == "phone":
            c.execute("UPDATE customers SET phone=? WHERE id=?", (p.phone, cust["id"]))
            return {"intent": "phone", "reply": _t("phone", lang, n=n), "customer_id": cust["id"]}
        if p.intent == "balance":
            key = "balance" if bal > 0 else ("balance_advance" if bal < 0 else "balance_zero")
            return {"intent": "balance", "reply": _t(key, lang, n=n, b=rs(abs(bal))),
                    "customer_id": cust["id"], "balance": bal}
        if bal <= 0:
            return {"intent": "remind", "reply": _t("remind_zero", lang, n=n), "customer_id": cust["id"]}
        pay_url = f"{pay_base}/pay/{pay_token(c, cust['id'])}" if pay_base else None
        return {"intent": "remind", "reply": _t("remind_pay" if pay_url else "remind", lang, n=n, b=rs(bal)),
                "customer_id": cust["id"], "balance": bal,
                "action": {"type": "whatsapp", "url": _wa_link(n, cust["phone"], bal, lang, pay_url),
                           "has_phone": bool(cust["phone"]), "pay_url": pay_url}}

    if p.intent == "total":
        rows = c.execute("SELECT id, name FROM customers").fetchall()
        dues = [(r["name"], _balance(c, r["id"])) for r in rows]
        dues = [d for d in dues if d[1] > 0]
        if not dues:
            return {"intent": "total", "reply": _t("total_zero", lang)}
        top = max(dues, key=lambda d: d[1])
        return {"intent": "total", "reply": _t("total", lang, b=rs(sum(d[1] for d in dues)),
                                               k=len(dues), top=top[0], tb=rs(top[1]))}

    if p.intent == "today":
        t0 = _today_start()
        got = dict(c.execute("SELECT kind, COALESCE(SUM(amount),0) FROM entries WHERE deleted=0 "
                             "AND created_at>=? GROUP BY kind", (t0,)).fetchall())
        return {"intent": "today", "reply": _t("today", lang, c=rs(got.get("credit", 0)),
                                               p=rs(got.get("payment", 0)))}

    if p.intent == "undo":
        r = c.execute("SELECT e.id, e.kind, e.amount, c.name, c.id AS cid FROM entries e "
                      "JOIN customers c ON c.id=e.customer_id WHERE e.deleted=0 AND e.said IS NOT NULL "
                      "ORDER BY e.created_at DESC, e.id DESC LIMIT 1").fetchone()
        if not r:
            return {"intent": "undo", "reply": _t("undo_none", lang)}
        c.execute("UPDATE entries SET deleted=1 WHERE id=?", (r["id"],))
        k = KIND_WORD[r["kind"]]["hi" if lang == "hi" else "en"]
        return {"intent": "undo", "reply": _t("undo", lang, n=r["name"], a=rs(r["amount"]), k=k),
                "customer_id": r["cid"]}

    return {"intent": "unknown", "reply": _t("unknown", lang)}
