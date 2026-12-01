# BolKhata · बोलो, खाता लिखो

[![docker compose up](https://github.com/sykeriin/bolkhata/actions/workflows/docker.yml/badge.svg)](https://github.com/sykeriin/bolkhata/actions/workflows/docker.yml)

**A voice-first udhaar (credit) ledger for India's kirana shops.** The shopkeeper taps one big button and says
*"रमेश को दो सौ रुपये उधार दिए"*. BolKhata writes it in the khata, says the new balance out loud, and can
send a polite WhatsApp reminder when the customer needs to pay.

Theme: **Livelihoods and small business**

**Try it live:** https://bolkhata-iota.vercel.app/ (open in Chrome or Edge and allow the mic. The demo ledger resets now and then.)

![BolKhata desktop](docs/screenshot.png)

| | |
|---|---|
| Demo video (2:25) | [`docs/BolKhata-demo.mp4`](docs/BolKhata-demo.mp4) |
| Pitch deck | [`docs/BolKhata-pitch-deck.pdf`](docs/BolKhata-pitch-deck.pdf) |

## Run it

```bash
docker compose up
```

Open **http://localhost:8000**. You do not need a `.env` file or any keys.
On every push, [CI](.github/workflows/docker.yml) runs `docker compose up` on a clean machine with no `.env`, then checks that the main screen loads, "key not set" shows, and a Hindi command writes the khata. The app starts with three sample
customers, and the optional AI helper shows **"key not set"**.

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
| गलती हटाओ · *Undo* | Deletes the last entry |

Every entry keeps the exact sentence that was spoken, so both sides can see what was agreed.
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
                                                ├─ optional AI helper (Claude): only when rules are unsure,
                                                │   it rewrites the sentence; rules still do the bookkeeping
                                                └─ ledger  SQLite (one file, Docker volume)
```

- `app/nlu.py`: rule-based understanding. It converts Devanagari to Latin, normalises spelling ("udhar/udhaar/उधार"),
  reads Hindi number words ("दो सौ", "डेढ़ हज़ार"), and returns an intent, a name and an amount.
- `app/ledger.py`: SQLite storage, the business rules and the spoken replies in Hindi and English.
- `app/main.py`: the HTTP API and the optional AI helper.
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

POST requests must send the header `X-BolKhata: 1`. This blocks other websites from writing to the ledger through your browser.

## Environment variables

All of them are optional. See [`.env.example`](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | empty | Turns on the optional AI helper for unclear sentences. Empty → "key not set". |
| `LLM_MODEL` | `claude-haiku-5-5` | Model used by the AI helper |
| `SEED_DEMO` | `true` | Loads three sample customers on first start |
| `ALLOW_RESET` | `true` | Allows `POST /api/reset` (demo convenience). Set `false` for real use. |
| `LLM_DAILY_LIMIT` | `300` | Maximum AI helper calls per day, so a key can't run up a bill |
| `SERVER_TTS` | `true` | Server reads replies aloud when the browser has no Hindi voice. Set `false` to use only browser voices. |
| `DB_PATH` | `data/bolkhata.db` (`/data/bolkhata.db` in Docker) | SQLite file location |

## Security notes (prototype scope)

BolKhata is built as one shop's own app running on its own device, so there are no user accounts yet.
Docker Compose binds the app to `127.0.0.1` only, which means other machines on the network cannot read the ledger.
Writes need a same-origin header, reset can be switched off, and AI helper calls have a daily cap.
Before shared hosting, it needs a shop login (planned: phone OTP).

## Tests

```bash
pip install -r requirements.txt pytest httpx
python -m pytest -q
```

There are 27 tests, covering the parser (Hindi, Hinglish, English, number words, follow-up questions) and the full
API flow (credit, payment, balance, reminder, undo).

## Third-party dependencies and risks

| Dependency | Used for | Cost | Risk / fallback |
|---|---|---|---|
| Web Speech API (Chrome/Edge) | Voice input | Free | Works only in Chrome and Edge, and needs a network connection. Next steps: Bhashini or Sarvam speech-to-text on the server. Typing already works as a fallback. |
| `speechSynthesis` | Spoken replies | Free | The voice quality varies by device. Replies always appear as text too. |
| edge-tts (Microsoft neural voices) | Hindi replies on devices with no Hindi voice | Free, no key | Unofficial service that could change. If it fails, the reply still shows as text. Planned: Bhashini or Sarvam text-to-speech. |
| Anthropic Claude (optional) | Rewriting unclear sentences | Pay per use, a fraction of a paisa per sentence | The app runs fully on its rules without it |
| WhatsApp `wa.me` links | Reminders | Free | Opens WhatsApp with the message filled in, and the shopkeeper presses send. No API account needed. |
| FastAPI, SQLite, Docker | App | Free, open source | None |

## Demo video note

In the demo video, the spoken lines are synthesized voices. They are fed through the app's `window.bolkhata.simulate()`
hook, which follows the same code path as a recognised microphone sentence. The script that recorded it is
in [`docs/demo/make_demo.py`](docs/demo/make_demo.py).

## Mobile

![BolKhata on mobile](docs/screenshot-mobile.png)
