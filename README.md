# BolKhata · बोलो, खाता लिखो

[![docker compose up](https://github.com/sykeriin/bolkhata/actions/workflows/docker.yml/badge.svg)](https://github.com/sykeriin/bolkhata/actions/workflows/docker.yml)

**A voice-first udhaar (credit) ledger for India's kirana shops.** The shopkeeper taps one button and says
*"रमेश को दो सौ रुपये उधार दिए"*. BolKhata writes it in the khata, says the new balance out loud, and shows
in one line why it read the sentence that way. It sends a polite WhatsApp reminder with a pay link, and when
the customer pays by UPI, the khata updates itself and says so out loud.

Theme: **Livelihoods and small business**

**Try it live:** https://bolkhata-iota.vercel.app/ (open in Chrome or Edge and allow the mic. The demo ledger resets now and then.)

![BolKhata desktop](docs/screenshot.png)

| | |
|---|---|
| Demo video | [`docs/BolKhata-demo.mp4`](docs/BolKhata-demo.mp4) |
| Pitch deck | [`docs/BolKhata-pitch-deck.pdf`](docs/BolKhata-pitch-deck.pdf) |

## Run it

```bash
docker compose up
```

Open **http://localhost:8000**. You do not need a `.env` file or any keys.
On every push, [CI](.github/workflows/docker.yml) runs `docker compose up` on a clean machine with no `.env`, then checks that the main screen loads, "key not set" shows, and a Hindi command writes the khata. The app starts with three sample
customers, and the header shows **"AI: key not set"**. Everything still works on the built-in Hindi/English rules.
To turn on AI understanding, copy `.env.example` to `.env` and put in a `GROQ_API_KEY` (free tier at console.groq.com).

Use Chrome or Edge for voice input. Recognition runs in the browser through the Web Speech API. Microphones work
on `localhost`, and on any other host only over HTTPS. If voice is not available, type the same sentences
into the box under the mic.

Run it without Docker:

```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

## The one flow

The whole product is a single loop: **speak → BolKhata understands → the khata updates → BolKhata speaks back.**

| You say (Hindi / Hinglish / English) | BolKhata does |
|---|---|
| रमेश को दो सौ रुपये उधार दिए · *Ramesh ko 200 udhaar* · *Gave Ramesh 200 on credit* | Writes ₹200 of credit (creates रमेश if new) |
| सुनीता ने 300 जमा किए · *Sunita paid 300* | Records a ₹300 payment and says the new balance |
| मोहन को उधार → *"मोहन के लिए कितने रुपये?"* → 150 | Asks for the missing amount, then writes it |
| गुप्ता जी का कितना बाकी है · *How much does Gupta ji owe* | Says the balance |
| कुल कितना बाकी · *What is the total due* | Gives the total and the biggest balance |
| आज का हिसाब · *Today's summary* | Gives today's credit and collections |
| गुप्ता जी को याद दिलाओ · *Remind Gupta ji* | Makes a WhatsApp reminder link with a polite Hindi or English message |
| मोहन का नंबर 9876543210 | Saves the phone number for reminders |
| कबीर ने दो सौ जमा किए → *"कबीर का खाता नहीं है, नया खाता बनाऊं?"* → इनका नया खाता बनाइए | Asks before opening an account for a new name, then understands "इनका / उनको / his" as the person just talked about |
| गलती हटाओ · *Undo* | Deletes the last entry |

Every entry keeps the exact sentence that was spoken, so both sides can see what was agreed.
Under every reply, BolKhata shows a one-line reason ("AI: Kabir was the last name mentioned, so 'इनका' means Kabir"),
tagged **AI** or **नियम / rules**, so the shopkeeper can trust or correct what it wrote.

## Payments that write themselves

1. Every customer gets a private pay page, `/pay/<token>`, with a UPI button, a UPI QR code and (if Razorpay keys are set) a Razorpay link for cards and netbanking.
2. "गुप्ता जी को याद दिलाओ" makes a WhatsApp reminder that already contains that pay link.
3. When Razorpay confirms the payment, its signed webhook (`POST /api/payments/razorpay`, event `payment_link.paid`) books it in the khata. Each payment is booked once, even if the webhook repeats.
4. The open app polls `/api/payments/feed`, so a toast pops up, the balance drops and BolKhata says *"मोहन ने UPI से ₹320 भेजे"* without anyone touching the screen.

With no payment keys, `DEMO_PAYMENTS=true` adds a "Demo: UPI payment" button that books a test payment through the same path.
Customer names are matched loosely, so "Sunita", "सुनीता" and a slightly wrong transcription all
reach the same account.

## Why voice-first

- **The counter is busy.** Shopkeepers are handing over goods and counting cash, so they have no hands free to type.
- **Literacy and typing.** Many shopkeepers read Hindi slowly and type it even slower. Talking is how they already work.
- **Spoken replies.** Every answer is read out with the browser's speech synthesis, so nobody has to look at the screen.
  Many Windows and Linux computers have no Hindi voice. On those, the server speaks the reply with a free neural Hindi voice instead.
- **Typing is the fallback.** The text box runs the same sentences through the same path.

## Architecture

```
Browser (vanilla JS PWA)                         FastAPI (Python)
  Web Speech API  hi-IN / en-IN  ── text ──▶  POST /api/command
  speechSynthesis ◀── reply ─────────────────   ├─ nlu.parse()  rules: Devanagari + Hinglish + English,
  wa.me reminder links                          │                number words, follow-up questions,
                                                │                fuzzy name matching
                                                ├─ brain.understand(): optional AI (Groq, then Claude)
                                                │   reads the sentence + recent conversation, returns
                                                │   intent/name/amount + a one-line reason; checked
                                                │   against the rules, which win if the AI is unsure
                                                ├─ ledger  SQLite (one file, Docker volume)
  payment feed poll  ◀──────────────────────────└─ payments  /pay/<token>, UPI QR, Razorpay link + webhook
```

- `app/nlu.py`: rule-based understanding. It converts Devanagari to Latin, normalises spelling ("udhar/udhaar/उधार"),
  reads Hindi number words ("दो सौ", "डेढ़ हज़ार"), and returns an intent, a name and an amount.
- `app/brain.py`: the optional AI reader (Groq `openai/gpt-oss-20b`, about half a second per sentence, or Claude), with a daily cap.
- `app/ledger.py`: SQLite storage, conversation memory, the business rules and the spoken replies in Hindi and English.
- `app/payments.py`: pay pages, UPI links and QR codes, Razorpay links, the signed webhook and the live payment feed.
- `app/main.py`: the HTTP API.
- `static/`: one page with the mic, the conversation, the customer list and the customer sheet.

### API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| GET | `/api/config` | Reports whether the AI helper is configured |
| GET | `/api/state` | Totals, customers, recent entries |
| GET | `/api/customers/{id}` | One customer with all entries |
| POST | `/api/command` | `{ "text": "...", "lang": "hi" \| "en" }` → reply + updated state |
| POST | `/api/tts` | `{ "text": "...", "lang": "hi" \| "en" }` → MP3, used when the browser has no Hindi voice |
| POST | `/api/reset?seed=true` | Reset the demo data (when `ALLOW_RESET` is on) |
| GET | `/pay/{token}` | The customer's pay page: UPI button, QR code, Razorpay link |
| GET | `/pay/{token}/razorpay` | Creates a Razorpay payment link for the balance and redirects to it |
| POST | `/api/payments/razorpay` | Razorpay webhook (HMAC-signed, no `X-BolKhata` header needed) |
| POST | `/api/payments/simulate` | Demo payment through the same booking path (when `DEMO_PAYMENTS` is on) |
| GET | `/api/payments/feed?after=<id>` | New payments since `<id>`, with the spoken announcement |

POST requests must send the header `X-BolKhata: 1`. This blocks other websites from writing to the ledger through your browser.

## Environment variables

All of them are optional. See [`.env.example`](.env.example). A value left as the example placeholder counts as not set.

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | empty | Turns on AI understanding with Groq. Empty → "AI: key not set" and the rules do everything. |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Groq model |
| `ANTHROPIC_API_KEY` | empty | Used for AI understanding only when no Groq key is set |
| `LLM_MODEL` | `claude-haiku-5-5` | Claude model |
| `LLM_DAILY_LIMIT` | `300` | Maximum AI calls per day, so a key can't run up a bill |
| `SHOP_NAME` | `BolKhata Kirana` | Shop name on pay pages |
| `SHOP_UPI_ID` | empty | Shop's UPI ID for the UPI button and QR code |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | empty | Create Razorpay payment links |
| `RAZORPAY_WEBHOOK_SECRET` | empty | Verifies the Razorpay webhook so payments book themselves |
| `DEMO_PAYMENTS` | `true` | Shows the demo UPI payment button |
| `PUBLIC_URL` | empty (taken from the request) | Address used in pay links sent over WhatsApp |
| `SEED_DEMO` | `true` | Loads three sample customers on first start |
| `ALLOW_RESET` | `true` | Allows `POST /api/reset` (demo convenience). Set `false` for real use. |
| `SERVER_TTS` | `true` | Server reads replies aloud when the browser has no Hindi voice. Set `false` to use only browser voices. |
| `DB_PATH` | `data/bolkhata.db` (`/data/bolkhata.db` in Docker) | SQLite file location |

## Security notes (prototype scope)

BolKhata is built as one shop's own app running on its own device, so there are no user accounts yet.
Docker Compose binds the app to `127.0.0.1` only, which means other machines on the network cannot read the ledger.
Writes need a same-origin header, reset can be switched off, and AI calls have a daily cap.
Pay links use an unguessable per-customer token, and the Razorpay webhook is checked with an HMAC signature.
The demo payment button is for judging only: set `DEMO_PAYMENTS=false` (and `ALLOW_RESET=false`) for a real shop.
Before shared hosting, it needs a shop login (planned: phone OTP).

## Tests

```bash
pip install -r requirements.txt pytest httpx
python -m pytest -q
```

There are 57 tests, covering the parser (Hindi, Hinglish, English, number words, follow-up questions), the full
API flow (credit, payment, balance, reminder, undo), conversation memory ("इनका"), the AI fallback (mocked),
pay pages, webhook signatures and duplicate webhooks.

## Third-party dependencies and risks

| Dependency | Used for | Cost | Risk / fallback |
|---|---|---|---|
| Web Speech API (Chrome/Edge) | Voice input | Free | Works only in Chrome and Edge, and needs a network connection. Next steps: Bhashini or Sarvam speech-to-text on the server. Typing already works as a fallback. |
| `speechSynthesis` | Spoken replies | Free | The voice quality varies by device. Replies always appear as text too. |
| edge-tts (Microsoft neural voices) | Hindi replies on devices with no Hindi voice | Free, no key | Unofficial service that could change. If it fails, the reply still shows as text. Planned: Bhashini or Sarvam text-to-speech. |
| Groq (optional) | Reading each sentence and explaining why | Free tier; paid use is a fraction of a paisa per sentence | Daily cap. If Groq fails or gets costly: switch to Claude with one env var, or run on the built-in rules alone, which handle every flow in this README. |
| Anthropic Claude (optional) | Same, when no Groq key is set | Pay per use | Same fallback to rules |
| UPI deep links / QR | Customer payments | Free | Standard NPCI `upi://pay` format, no provider account needed |
| Razorpay (optional) | Payment links + webhook that books payments | About 2% per payment | Without it, UPI and the demo button still work; payments can also be marked by voice ("मोहन ने 300 दिए") |
| WhatsApp `wa.me` links | Reminders | Free | Opens WhatsApp with the message filled in, and the shopkeeper presses send. No API account needed. |
| FastAPI, SQLite, Docker | App | Free, open source | None |

## Demo video note

The app footage in the demo video is the real app running locally. The spoken commands are fed through the app's
`window.bolkhata.simulate()` hook, which follows the same code path as a recognised microphone sentence.

## Mobile

![BolKhata on mobile](docs/screenshot-mobile.png)
