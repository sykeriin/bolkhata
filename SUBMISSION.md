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
"रमेश को दो सौ रुपये उधार दिए", and BolKhata writes it in the khata, says the balance back, and sends polite WhatsApp reminders.

**Short description (if the form asks):**
Over a crore kirana shops in India sell on credit, and most still keep a paper notebook. Pages get lost, totals go wrong,
and asking regular customers for money is awkward. BolKhata turns that notebook into one big mic button. The shopkeeper
speaks in Hindi, Hinglish or English. A built-in rules engine understands the sentence, including Hindi number words,
loose name matching and a follow-up question when something is missing. It updates the ledger and reads the
answer aloud. A single command creates a WhatsApp reminder, and every reminder carries "BolKhata से भेजा गया", which
is how the app spreads from shop to shop. The app starts with `docker compose up` and needs no keys. An optional Claude helper
rewrites only the sentences the rules can't understand.

## Before the 11:59 PM deadline

1. **Push the repo to GitHub (public).** From `bolkhata/`:
   ```
   gh repo create bolkhata --public --source . --push
   ```
   Or create an empty public repo on github.com, then run `git remote add origin <url>` and `git push -u origin main`.
2. **Upload the video to YouTube** as *Unlisted* or *Public*: `docs/BolKhata-demo.mp4` (2:25, 1280×720).
   - Title: `BolKhata – voice-first udhaar khata for kirana shops (Hindi / English)`
   - Description:
     ```
     BolKhata (बोलो, खाता लिखो) is a voice-first credit ledger for India's kirana shops.
     Speak in Hindi, Hinglish or English. BolKhata writes the khata, says the balance aloud,
     asks when something is missing, and sends polite WhatsApp reminders.

     Run it: docker compose up → http://localhost:8000 (no keys needed)
     Code: <your GitHub link>

     Demo note: the spoken lines in this video are synthesized voices fed through the app's
     test hook, which uses the same code path as the microphone. Use Chrome or Edge to try live voice.
     ```
3. **Fill in the form** with the answers above, and attach the deck PDF.
4. Optional, worth it if you have 10 minutes: record yourself using the real mic in Chrome for about 20 seconds.
   Upload that as the video instead, or put it in the description. Judges trust a real voice more.

## What the judges will check, and where it is

| Judging point | Where we answer it |
|---|---|
| How many people the problem affects, and how urgent it is | Deck slides 2–3 and 8 (crore-scale kirana shops, udhaar is daily cash flow) |
| Plan to reach them | Deck slide 12 (distributor salesmen pilot, WhatsApp viral loop, partners) |
| Truly voice-first | One mic button and spoken replies, typing is only a fallback (deck slide 6, video 0:12–1:55) |
| Working build and code | `docker compose up` checked on every push by GitHub Actions (green badge in README), 27 tests (`python -m pytest -q`), README |
| Deck, code, video and app tell the same story | The same phrases and replies appear in the deck slide 4, the video and the README table, taken from the real app |
| Third-party dependencies, cost and risk | Deck slide 10 and the README section |
| No real keys committed | `.env` is git-ignored, and `.env.example` has placeholders only |
