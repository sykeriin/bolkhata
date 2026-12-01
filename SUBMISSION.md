# Round 2 submission sheet

## Form answers

| Field | Answer |
|---|---|
| Extension of Round 1 or a new idea? | **A new idea** |
| Project name | **BolKhata** |
| Theme | **Livelihoods and small business** |
| State / team members / college | *Fill in yourself* |
| GitHub repo | https://github.com/sykeriin/bolkhata |
| YouTube video | *Paste after uploading `docs/BolKhata-demo.mp4`* |
| Pitch deck PDF | `docs/BolKhata-pitch-deck.pdf` (14 pages, ~0.5 MB) |
| Live link (optional) | https://bolkhata-iota.vercel.app/ |

**One-line pitch:** BolKhata is a voice-first udhaar ledger for kirana shops. The shopkeeper says
"रमेश को दो सौ रुपये उधार दिए", and BolKhata writes it in the khata, says the balance back, sends a polite WhatsApp
reminder with a UPI pay link, and books the payment by itself when the customer pays.

**Short description (if the form asks):**
Over a crore kirana shops in India sell on credit, and most still keep a paper notebook. Pages get lost, totals go wrong,
and asking regular customers for money is awkward. BolKhata turns that notebook into one big mic button. The shopkeeper
speaks in Hindi, Hinglish or English. Groq's model reads the meaning and explains every entry in one line, while a
rules engine guards the money (the AI can never write an amount nobody said) and runs the whole shop when there is no
key. BolKhata asks before opening an account for a new name and remembers who "इनका" is. One sentence creates a WhatsApp
reminder with a UPI pay link; when the customer pays, the payment appears in the khata by itself. Every reminder carries
"BolKhata से भेजा गया", which is how the app spreads from shop to shop. It starts with `docker compose up` and needs no keys.

## Before the 11:59 PM deadline

1. The repo is already public and pushed: https://github.com/sykeriin/bolkhata
2. **Upload the video to YouTube** as *Unlisted* or *Public*: `docs/BolKhata-demo.mp4` (2:52, 1920×1080).
   - Title: `BolKhata – voice-first udhaar khata for kirana shops (Hindi / English)`
   - Description:
     ```
     BolKhata (बोलो, खाता लिखो) is a voice-first credit ledger for India's kirana shops.
     Speak in Hindi, Hinglish or English. BolKhata writes the khata, says the balance aloud,
     asks when something is missing, and sends WhatsApp reminders with a UPI pay link.
     When the customer pays, the payment books itself.

     Try it: https://bolkhata-iota.vercel.app/ (Chrome or Edge for live voice)
     Run it: docker compose up → http://localhost:8000 (no keys needed)
     Code: https://github.com/sykeriin/bolkhata

     Demo note: all app footage is the real app, recorded live with Groq turned on. The
     shopkeeper's sentences are fed through the app's test hook, which uses the same code
     path as the microphone, and voiced with synthesized speech.
     ```
3. **Fill in the form** with the answers above, and attach the deck PDF.
4. Optional: record your own voice for the narration lines (see `docs/demo/make_video.py`, `LINES`), save them as
   `docs/demo/voice/<id>.wav` and re-run the video build. Judges trust a real voice more.

## What the judges will check, and where it is

| Judging point | Where we answer it |
|---|---|
| How many people the problem affects, and how urgent it is | Deck slides 2–3 and 8 (crore-scale kirana shops, udhaar is daily cash flow) |
| Plan to reach them | Deck slide 12 (distributor salesmen pilot, WhatsApp viral loop, partners) |
| Truly voice-first | One mic button and spoken replies, typing is only a fallback (deck slide 6, video 0:20–2:05) |
| Working build and code | `docker compose up` checked on every push by GitHub Actions (green badge in README), 58 tests (`python -m pytest -q`), README |
| Deck, code, video and app tell the same story | The same phrases and replies appear in the deck slide 4, the video and the README table, taken from the real app |
| Third-party dependencies, cost and risk | Deck slide 10 and the README section |
| No real keys committed | `.env` is git-ignored, and `.env.example` has placeholders only |
