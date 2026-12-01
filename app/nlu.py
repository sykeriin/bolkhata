"""Rule-based understanding of spoken shop-ledger commands.

Handles Hindi (Devanagari, as Chrome/Edge return for hi-IN), Hinglish in
Latin script, and Indian English. Everything is reduced to a rough Latin
"matching form" first, so "रमेश को दो सौ रुपये उधार दिए" and
"Ramesh ko 200 rupaye udhaar diye" parse the same way.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- transliteration

_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}
_MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
}
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh",
    "स": "s", "ह": "h", "ळ": "l",
    "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
}
_NUKTA_BASE = {"क": "क़", "ख": "ख़", "ग": "ग़", "ज": "ज़", "ड": "ड़", "ढ": "ढ़", "फ": "फ़"}
_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_VIRAMA, _NUKTA, _ANUSVARA, _CHANDRA, _VISARGA = "्", "़", "ं", "ँ", "ः"


def _is_devanagari(s: str) -> bool:
    return any("ऀ" <= c <= "ॿ" for c in s)


def transliterate(word: str) -> str:
    """Very small Devanagari -> Latin transliterator, good enough for matching."""
    if not _is_devanagari(word):
        return word
    out: list[str] = []
    chars = list(word.translate(_DEV_DIGITS))
    i = 0
    while i < len(chars):
        c = chars[i]
        if i + 1 < len(chars) and chars[i + 1] == _NUKTA and c in _NUKTA_BASE:
            c = _NUKTA_BASE[c]
            i += 1
        if c in _CONSONANTS:
            out.append(_CONSONANTS[c])
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt in _MATRAS:
                out.append(_MATRAS[nxt])
                i += 1
            elif nxt == _VIRAMA:
                i += 1
            else:
                out.append("a")  # inherent vowel, trimmed at word end below
        elif c in _VOWELS:
            out.append(_VOWELS[c])
        elif c in (_ANUSVARA, _CHANDRA):
            out.append("n")
        elif c == _VISARGA:
            out.append("h")
        elif c.isascii():
            out.append(c)
        i += 1
    s = "".join(out)
    # schwa deletion at word end: "ramesha" -> "ramesh", but keep "a" after a
    # consonant cluster that needs it is rare enough to ignore here.
    if len(s) > 2 and s.endswith("a") and not word.endswith(("ा", "अ", "आ")):
        s = s[:-1]
    return s


def match_form(token: str) -> str:
    """Lower-case Latin form with long vowels collapsed: 'udhaar' == 'udhar'."""
    t = transliterate(token).lower()
    t = t.replace("w", "v")
    t = re.sub(r"aa+", "a", t)
    t = re.sub(r"ee+", "i", t)
    t = re.sub(r"oo+", "u", t)
    t = re.sub(r"ii+", "i", t)
    t = re.sub(r"uu+", "u", t)
    t = re.sub(r"([a-z])\1+", r"\1", t)  # double consonants: 'sattar' -> 'satar'
    return t


# ---------------------------------------------------------------- numbers

_UNITS = {
    # Hindi (match forms)
    "ek": 1, "do": 2, "tin": 3, "char": 4, "panch": 5, "pach": 5, "chhe": 6, "chhah": 6,
    "chha": 6, "che": 6, "sat": 7, "ath": 8, "nau": 9, "nao": 9, "das": 10,
    "gyarah": 11, "gyara": 11, "barah": 12, "bara": 12, "terah": 13, "tera": 13,
    "chaudah": 14, "chauda": 14, "pandrah": 15, "pandra": 15, "solah": 16, "sola": 16,
    "satrah": 17, "satra": 17, "atharah": 18, "athara": 18, "unis": 19, "bis": 20,
    "pachis": 25, "pachchis": 25, "pacis": 25, "tis": 30, "chalis": 40, "pachas": 50,
    "sath": 60, "satar": 70, "asi": 80, "nabe": 90,
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_MULT = {"sau": 100, "so": 100, "hundred": 100, "hazar": 1000, "hajar": 1000,
         "thousand": 1000, "lakh": 100000, "lac": 100000}
_FRACTIONS = {"dedh": 1.5, "derh": 1.5, "dhai": 2.5, "adhai": 2.5}
_SADE = {"sade", "sadhe"}
# words that are also ordinary Hindi words ("bata do", "ek baar", "saath")
_AMBIG = {"do", "ek", "sat", "sath", "nau", "che", "das", "so"}


def _number_runs(mtoks: list[str]) -> list[tuple[int, int, float]]:
    """Find spans of tokens that form a number. Returns (start, end, value)."""
    runs: list[tuple[int, int, float]] = []
    i = 0
    while i < len(mtoks):
        start = i
        total, current, seen, half = 0.0, 0.0, False, False
        while i < len(mtoks):
            t = mtoks[i]
            digit = re.fullmatch(r"(?:rs\.?|₹)?(\d+(?:\.\d+)?)(?:rs|/-|k)?", t.replace(",", ""))
            if digit:
                v = float(digit.group(1))
                if t.endswith("k"):
                    v *= 1000
                current += v + (0.5 if half else 0)
                half, seen = False, True
            elif t in _SADE:
                half = True
            elif t in _FRACTIONS:
                current += _FRACTIONS[t]
                seen = True
            elif t in _UNITS and (t not in _AMBIG or (
                i + 1 < len(mtoks) and mtoks[i + 1] in _AMBIG_OK)):
                current += _UNITS[t] + (0.5 if half else 0)
                half, seen = False, True
            elif t in _MULT and (seen or t != "so" or (
                    i + 1 < len(mtoks) and mtoks[i + 1] in CURRENCY)):  # bare "sau rupaye" = 100
                m = _MULT[t]
                current = (current or 1) * m
                seen = True
                if m >= 1000:
                    total += current
                    current = 0
            elif t in ("and", "aur") and seen and i + 1 < len(mtoks) and (
                mtoks[i + 1] in _UNITS or mtoks[i + 1][:1].isdigit()
            ):
                pass
            else:
                break
            i += 1
        if seen:
            runs.append((start, i, total + current))
        else:
            i = start + 1
    return runs


# ---------------------------------------------------------------- vocabulary

PARTICLES = {"ko", "ne", "se", "ka", "ki", "ke", "par", "pe"}
HONORIFICS = {"ji", "jee", "bhai", "bhaiya", "bhaia", "didi", "di", "behen", "bahen",
              "aunty", "anty", "uncle", "chacha", "kaka", "sahab", "sab", "seth", "mr", "mrs"}
CURRENCY = {"rupae", "rupaya", "rupayo", "rupyon", "rupayon", "rupaye", "rupe", "rupay", "rupiye", "rupees", "rupee", "rs", "rupaiya", "paise",
            "pese", "ruppees", "inr", "₹", "rupya", "rupye"}

CREDIT_WORDS = {"udhar", "udhari", "udhaar", "liya", "liye", "li", "le", "leke", "gaya", "gaye",
                "saman", "saaman", "credit", "took", "take", "taken", "owes", "khate",
                "khata", "likh", "likho", "likhdo", "chadha", "chadhao", "jod", "jodo", "add",
                "bought", "buy", "buys", "purchased", "purchase", "borrowed", "borrow", "borrows",
                "lent", "lend", "worth"}
PAYMENT_WORDS = {"vapas", "vapis", "jama", "chukaya", "chukaye", "chukae", "chuka", "mile",
                 "mila", "milai", "paid", "pay", "payment", "received", "receive", "got",
                 "lautaya", "lautaye", "lautae", "lautai", "lotaya", "lotaye", "bhara", "bhare", "return",
                 "returned", "returns", "deposit", "deposited", "deposits", "cleared", "clear", "pays", "paying",
                 "repaid", "repay", "repays", "settled", "settle", "settles", "submitted", "handed", "back"}
GIVE_WORDS = {"diya", "diye", "die", "de", "dia", "dena", "gave", "give", "given"}
QUERY_WORDS = {"kitna", "kitne", "kitni", "kitana", "kitane", "kitani", "baki", "bakaya", "balance", "hisab", "hisaab",
               "owe", "due", "pending", "outstanding", "how", "much", "batao", "bata", "kya",
               "summary", "report"}
TOTAL_WORDS = {"kul", "sabaka", "sabke", "total", "sab", "sabka", "sabhi", "sare", "sara", "pura", "puri",
               "everyone", "all", "dukan", "shop"}
TODAY_WORDS = {"aj", "aaj", "today"}
REMIND_WORDS = {"yad", "yaad", "remind", "reminder", "message", "msg", "bhejo", "bhej",
                "whatsapp", "vhatsap", "vhatsep", "vhatsaep", "vatsap", "vatsapp", "tagada", "takaza", "takada",
                "दिलाओ", "दिलाइए", "दिला", "दिलादो", "dilao", "dilaiye", "dilado"}
UNDO_WORDS = {"galti", "galati", "galat", "undo", "cancel", "mitao", "mita", "hatao", "hata",
              "delete", "remove", "wrong", "katao", "kato"}
PHONE_WORDS = {"nanbar", "phon", "number", "nambar", "phone", "fon", "mobile", "mobail"}
FILLER = {"hai", "he", "hain", "ho", "tha", "the", "thi", "kar", "karo", "kiya", "kiye",
          "do", "dijiye", "please", "plz", "ab", "abhi", "mera", "meri", "mere", "main",
          "mai", "mein", "me", "maine", "hamne", "is", "the", "a", "an", "to", "for",
          "of", "on", "in", "from", "has", "have", "i", "my", "and", "aur", "ka", "ki",
          "ke", "ko", "ne", "se", "ek", "naya", "new", "customer", "grahak", "naam",
          "name", "ka", "liye", "tak", "va", "vo", "voh", "ye", "yeh", "hua", "hue",
          "huye", "gaya", "gaye", "lo", "lena", "le", "de", "di", "does", "did",
          "should", "ok", "okay", "acha", "theek", "thik", "bas", "wala", "vala",
          "vale", "vali", "kab", "jo", "par", "pe", "sath", "with", "by", "rakh",
          "rakho", "save", "kardo", "kardiye", "dijie", "dalo", "dal", "men", "lie",
          "her", "his", "their", "dues", "over", "us", "was", "were", "are", "am", "will", "just"}
# "इनका", "uska", "this person": they point at the customer just talked about, never a name
PRONOUNS = {"inka", "inki", "inke", "inko", "inhe", "inhen", "inhone", "unka", "unki", "unke", "unko",
            "unhe", "unhen", "unhone", "iska", "iski", "iske", "isko", "ise", "isne", "uska", "uski",
            "uske", "usko", "use", "usne", "him", "them", "they", "she", "this", "that", "person", "same",
            "इनका", "इनकी", "इनके", "इनको", "इन्हें", "इन्होंने", "उनका", "उनकी", "उनके", "उनको", "उन्हें",
            "उन्होंने", "इसका", "इसकी", "इसके", "इसको", "इसे", "इसने", "उसका", "उसकी", "उसके", "उसको", "उसे", "उसने"}
YES_WORDS = {"han", "haan", "ha", "haa", "hanji", "haanji", "yes", "yeah", "yep", "bilkul", "sure", "zarur",
             "jarur", "ok", "okay", "theek", "thik", "chalo"}
NEW_WORDS = {"naya", "nai", "nayi", "new", "open", "create", "kholo", "kholiye", "kholie", "banao", "banaiye",
             "banaie", "banaen", "banaye", "bana", "banado", "banaiyye"}
ACCOUNT_WORDS = {"khata", "khate", "account", "acount"}

def _nset(words):
    return {match_form(w) for w in words}


CREDIT_WORDS, PAYMENT_WORDS, GIVE_WORDS, QUERY_WORDS, TOTAL_WORDS = map(
    _nset, (CREDIT_WORDS, PAYMENT_WORDS, GIVE_WORDS, QUERY_WORDS, TOTAL_WORDS))
TODAY_WORDS, REMIND_WORDS, UNDO_WORDS, PHONE_WORDS, FILLER, CURRENCY, PARTICLES, HONORIFICS = map(
    _nset, (TODAY_WORDS, REMIND_WORDS, UNDO_WORDS, PHONE_WORDS, FILLER, CURRENCY, PARTICLES,
            HONORIFICS))
PRONOUNS, YES_WORDS, NEW_WORDS, ACCOUNT_WORDS = map(_nset, (PRONOUNS, YES_WORDS, NEW_WORDS, ACCOUNT_WORDS))
_UNITS = {match_form(k): v for k, v in _UNITS.items()}
_MULT = {match_form(k): v for k, v in _MULT.items()}
_FRACTIONS = {match_form(k): v for k, v in _FRACTIONS.items()}
_SADE = _nset(_SADE)
_AMBIG = _nset(_AMBIG)
_AMBIG_OK = set(_MULT) | CURRENCY | {"ka", "ke", "ki"} | set(_FRACTIONS)

ALL_KEYWORDS = (CREDIT_WORDS | PAYMENT_WORDS | GIVE_WORDS | QUERY_WORDS | TOTAL_WORDS |
                TODAY_WORDS | REMIND_WORDS | UNDO_WORDS | PHONE_WORDS | FILLER | CURRENCY |
                PARTICLES | set(_UNITS) | set(_MULT) | set(_FRACTIONS) | _SADE |
                PRONOUNS | YES_WORDS | NEW_WORDS | ACCOUNT_WORDS)


@dataclass
class Parsed:
    intent: str  # credit | payment | balance | total | today | remind | undo | phone | unknown
    name: str | None = None          # display form as spoken
    amount: float | None = None
    phone: str | None = None
    note: str | None = None
    confidence: float = 1.0
    debug: dict = field(default_factory=dict)


def _tokenize(text: str) -> list[str]:
    text = text.replace("₹", " ₹").replace("।", " ").replace("?", " ").replace("!", " ")
    text = re.sub(r"(\d)\s*,\s*(\d{3})", r"\1\2", text)  # 1,500 -> 1500
    text = re.sub(r"[\"'“”‘’.,;:()\[\]]", " ", text)
    text = re.sub(r"(\d)(rs|rupaye|rupees)\b", r"\1 \2", text, flags=re.I)
    text = re.sub(r"(₹|rs\.?)\s*(\d)", r"\2", text, flags=re.I)
    return [t for t in text.split() if t]


def _extract_name(otoks: list[str], mtoks: list[str], skip: set[int]) -> str | None:
    """Name = run of non-keyword tokens right before a particle (ko/ne/se/ka),
    else the longest run of non-keyword tokens anywhere."""
    def is_name_tok(i: int) -> bool:
        m = mtoks[i]
        return (i not in skip and m not in ALL_KEYWORDS and not m[:1].isdigit()
                and len(m) > 1) or (i not in skip and m in HONORIFICS)

    for p, m in enumerate(mtoks):
        if m in PARTICLES and p > 0:
            j = p
            while j > 0 and is_name_tok(j - 1) and p - j < 3:
                j -= 1
            if j < p and not all(mtoks[k] in HONORIFICS for k in range(j, p)):
                return " ".join(otoks[j:p])
    # English patterns: "from X", "remind X", "X paid", "X owe"
    best: tuple[int, int] | None = None
    i = 0
    while i < len(mtoks):
        if is_name_tok(i):
            j = i
            while j < len(mtoks) and is_name_tok(j) and j - i < 3:
                j += 1
            if not all(mtoks[k] in HONORIFICS for k in range(i, j)):
                if best is None or (j - i) > (best[1] - best[0]):
                    best = (i, j)
            i = j
        else:
            i += 1
    if best:
        return " ".join(otoks[best[0]:best[1]])
    return None


def parse(text: str) -> Parsed:
    p = _parse(text)
    if not p.name and p.note is None and set(p.debug.get("tokens", [])) & PRONOUNS:
        p.note = "pronoun"
    return p


def _parse(text: str) -> Parsed:
    otoks = _tokenize(text.strip())
    mtoks = [match_form(t) for t in otoks]
    ms = set(mtoks)
    joined = " " + " ".join(mtoks) + " "

    # phone numbers first: 10 digits possibly split by spaces
    digits_only = re.sub(r"[^\d]", "", " ".join(t.translate(_DEV_DIGITS) for t in otoks))
    phone = None
    m = re.search(r"(?:91)?([6-9]\d{9})", digits_only)
    if m and (ms & PHONE_WORDS or len(digits_only) >= 10):
        phone = m.group(1)

    runs = _number_runs(mtoks)
    num_idx: set[int] = set()
    for s, e, _ in runs:
        num_idx.update(range(s, e))
    amount = None
    if runs and not phone:
        amount = max(v for _, _, v in runs)  # biggest number is the money
    if phone:
        num_idx.update(i for i, t in enumerate(otoks) if re.fullmatch(r"[\d०-९+\-]+", t))

    name = _extract_name(otoks, mtoks, num_idx)
    dbg = {"tokens": mtoks, "runs": runs}
    # a pronoun with no name means "the customer we were just talking about"; the ledger fills it in
    note = "pronoun" if (ms & PRONOUNS and not name) else None

    if ms & NEW_WORDS and ms & ACCOUNT_WORDS and not (ms & PAYMENT_WORDS) and not amount:
        return Parsed("new_account", name=name, phone=phone, note=note, debug=dbg)
    if not name and not amount and ms & YES_WORDS and len(mtoks) <= 4 \
            and all(m in YES_WORDS | FILLER | HONORIFICS | NEW_WORDS | ACCOUNT_WORDS | PRONOUNS for m in mtoks):
        return Parsed("yes", note=note, debug=dbg)
    if ms & UNDO_WORDS and not amount:
        return Parsed("undo", debug=dbg)
    if phone:
        return Parsed("phone", name=name, phone=phone, debug=dbg)
    if ms & REMIND_WORDS:
        return Parsed("remind", name=name, debug=dbg)

    has_pay = bool(ms & PAYMENT_WORDS)
    has_credit = bool(ms & CREDIT_WORDS)
    has_give = bool(ms & GIVE_WORDS)
    subj_ne = " ne " in joined
    obj_ko = " ko " in joined
    from_se = " se " in joined or " from " in joined
    # English "Rom gave 300": the customer is the subject, so it is money in.
    # "I gave Rom 300" / "give Rom 300" put the name after the verb and stay udhaar.
    customer_gave = False
    if name and "gave" in mtoks:
        first = name.split()[0]
        customer_gave = first in otoks and otoks.index(first) < mtoks.index("gave")

    if amount is not None:
        if has_pay:
            return Parsed("payment", name=name, amount=amount, debug=dbg)
        if has_give and (subj_ne or from_se or customer_gave) and not has_credit:
            return Parsed("payment", name=name, amount=amount, debug=dbg)  # "Ramesh ne 200 diye"
        if has_credit or has_give or obj_ko:
            return Parsed("credit", name=name, amount=amount, debug=dbg)
        if name:  # "Ramesh 200" — shopkeeper shorthand for a new udhaar
            return Parsed("credit", name=name, amount=amount, confidence=0.6, debug=dbg)
        return Parsed("amount_only", amount=amount, confidence=0.5, debug=dbg)

    if ms & TODAY_WORDS and (ms & QUERY_WORDS or ms & TOTAL_WORDS):
        return Parsed("today", debug=dbg)
    if ms & TOTAL_WORDS and (ms & QUERY_WORDS or not name):
        return Parsed("total", debug=dbg)
    if ms & QUERY_WORDS:
        if name or note:
            return Parsed("balance", name=name, debug=dbg)
        return Parsed("total", debug=dbg)
    if has_pay or has_credit or has_give:
        # intent but no amount: ask for it
        return Parsed("payment" if (has_pay or (has_give and subj_ne)) else "credit",
                      name=name, amount=None, confidence=0.7, debug=dbg)
    if name:
        return Parsed("name_only", name=name, confidence=0.4, debug=dbg)
    return Parsed("unknown", confidence=0.0, debug=dbg)


def name_key(name: str) -> str:
    toks = [match_form(t) for t in _tokenize(name)]
    toks = [t for t in toks if t not in HONORIFICS] or toks
    return " ".join(toks)
