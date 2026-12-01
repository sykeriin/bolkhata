"""Record real BolKhata footage for the demo video.

Starts the app on a fresh database, drives it through the test hook (the same code path as a recognised
microphone sentence) and records each scene with Chrome's screencast. Writes, under OUT:
  <scene>/f00000.jpg ...   frames resampled to 30 fps
  shots/*.png              still screenshots (phone pay page, mobile app)
  events.json              per-scene timing of every command and reply (seconds from the scene start)

Usage: python docs/demo/capture.py OUT_DIR
"""
import asyncio, base64, json, os, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]).resolve()
PORT = 8766
BASE = f"http://127.0.0.1:{PORT}"
FPS = 30


def env_from_dotenv():
    env = dict(os.environ)
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip())
    db = OUT / "capture.db"
    if db.exists():
        db.unlink()
    env.update(DB_PATH=str(db), SEED_DEMO="true", ALLOW_RESET="true", SERVER_TTS="false", DEMO_PAYMENTS="true",
               SHOP_NAME="Sharma Kirana Store", SHOP_UPI_ID="sharmakirana@upi",
               PUBLIC_URL="https://bolkhata-iota.vercel.app", PYTHONIOENCODING="utf-8")
    return env


class Recorder:
    """Chrome screencast → timestamped JPEG frames → constant 30 fps sequence."""

    def __init__(self, page, cdp):
        self.page, self.cdp, self.frames, self.t0 = page, cdp, [], 0.0
        cdp.on("Page.screencastFrame", self._on)

    def _on(self, p):
        self.frames.append((p["metadata"]["timestamp"], p["data"]))
        asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]}))

    async def start(self):
        self.frames = []
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92,
                                                     "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
        await asyncio.sleep(0.25)
        self.t0 = time.time()

    def now(self):
        return round(time.time() - self.t0, 3)

    async def stop(self, name):
        dur = self.now()
        await self.cdp.send("Page.stopScreencast")
        await asyncio.sleep(0.2)
        d = OUT / name
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        frames = sorted(self.frames)
        if not frames:
            raise SystemExit(f"no frames for {name}")
        # frame timestamps are wall-clock; map to scene time
        frames = [(ts - self.t0, data) for ts, data in frames]
        n = int(dur * FPS)
        j = 0
        cache = {}
        for i in range(n):
            t = i / FPS
            while j + 1 < len(frames) and frames[j + 1][0] <= t:
                j += 1
            data = frames[j][1]
            key = id(data)
            if key not in cache:
                cache[key] = base64.b64decode(data)
            (d / f"f{i:05d}.jpg").write_bytes(cache[key])
        print(f"{name}: {n} frames ({dur:.1f}s), {len(frames)} unique")
        return dur


async def last_reply(page):
    return await page.evaluate("""() => { const b=[...document.querySelectorAll('#convo .turn.bot')].pop();
        if(!b) return null; const p=b.querySelector('p:not(.who)'); const w=b.querySelector('.why');
        return {text:(p||b).innerText.trim(), why: w? w.innerText.trim():null, cls:b.className}; }""")


async def say(page, rec, events, text, wait=2.6):
    events.append({"t": rec.now(), "type": "say", "text": text})
    # simulate() resolves after the reply is on screen (it awaits the same send() the mic uses)
    await page.evaluate("t => window.bolkhata.simulate(t, {charMs: 55})", text)
    await page.wait_for_function("() => { const t=[...document.querySelectorAll('#convo .turn')].pop();"
                                 " return t && t.classList.contains('bot'); }", timeout=20000)
    r = await last_reply(page)
    events.append({"t": rec.now(), "type": "reply", **(r or {})})
    await asyncio.sleep(wait)
    return r


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "shots").mkdir(exist_ok=True)
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)],
                           cwd=ROOT, env=env_from_dotenv(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(BASE + "/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.25)
        cfg = json.loads(urllib.request.urlopen(BASE + "/api/config").read())
        print("config:", {k: cfg.get(k) for k in ("llm", "llm_status", "provider")})
        events = {}
        async with async_playwright() as pw:
            b = await pw.chromium.launch(args=["--font-render-hinting=none"])
            ctx = await b.new_context(viewport={"width": 1440, "height": 810}, device_scale_factor=2.5,
                                      locale="hi-IN")
            page = await ctx.new_page()
            cdp = await ctx.new_cdp_session(page)
            rec = Recorder(page, cdp)
            await page.goto(BASE + "/?v=video")
            await page.wait_for_selector("#customers li")
            await page.add_style_tag(content="*{caret-color:transparent!important}")
            await asyncio.sleep(1.5)
            await page.screenshot(path=str(OUT / "shots" / "app_start.png"))

            # 1. credit by voice
            await rec.start(); ev = events["credit"] = []
            await asyncio.sleep(0.8)
            await say(page, rec, ev, "मोहन को दो सौ रुपये उधार दिए", 3.0)
            await say(page, rec, ev, "गुप्ता जी का कितना बाकी है", 3.0)
            await rec.stop("credit")
            await page.screenshot(path=str(OUT / "shots" / "credit_end.png"))

            # 2. a new person + "इनका"
            await rec.start(); ev = events["kabir"] = []
            await asyncio.sleep(0.5)
            await say(page, rec, ev, "कबीर ने दो सौ जमा किए", 2.4)
            await say(page, rec, ev, "इनका नया खाता बनाइए", 3.2)
            await rec.stop("kabir")
            await page.screenshot(path=str(OUT / "shots" / "kabir_end.png"))

            # 3. English
            await rec.start(); ev = events["english"] = []
            await page.evaluate("window.bolkhata.setLang('en')")
            await asyncio.sleep(0.6)
            await say(page, rec, ev, "Sunita paid 300", 2.6)
            await say(page, rec, ev, "What is the total due?", 3.0)
            await page.evaluate("window.bolkhata.setLang('hi')")
            await asyncio.sleep(0.6)
            await rec.stop("english")
            await page.screenshot(path=str(OUT / "shots" / "english_end.png"))

            # 4. reminder with pay link
            await rec.start(); ev = events["remind"] = []
            await asyncio.sleep(0.4)
            r = await say(page, rec, ev, "मोहन को याद दिलाओ", 3.0)
            await rec.stop("remind")
            await page.screenshot(path=str(OUT / "shots" / "remind_end.png"))
            wa = await page.evaluate("() => { const a=[...document.querySelectorAll('#convo a.wa-btn')].pop(); return a? a.href : null }")
            events["wa_url"] = wa

            # customer pay page on a phone
            st = json.loads(urllib.request.urlopen(BASE + "/api/state").read())
            mohan = next(c for c in st["customers"] if c["name"] == "मोहन")
            det = json.loads(urllib.request.urlopen(f"{BASE}/api/customers/{mohan['id']}").read())
            events["mohan_balance"] = det["balance"]
            phone_ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                                            is_mobile=True, has_touch=True, locale="hi-IN")
            phone = await phone_ctx.new_page()
            await phone.goto(f"{BASE}/pay/{det['pay_token']}")
            await asyncio.sleep(1.2)
            await phone.screenshot(path=str(OUT / "shots" / "paypage.png"))

            # 5. payment arrives by itself
            await rec.start(); ev = events["paid"] = []
            await asyncio.sleep(1.0)
            ev.append({"t": rec.now(), "type": "pay_click"})
            await phone.click("#demo")
            await page.wait_for_selector("#convo .turn.bot.pay", timeout=15000)
            r = await last_reply(page)
            ev.append({"t": rec.now(), "type": "pay_arrived", **(r or {})})
            await asyncio.sleep(3.8)
            await rec.stop("paid")
            await asyncio.sleep(0.4)
            await phone.screenshot(path=str(OUT / "shots" / "paypage_done.png"))
            await page.screenshot(path=str(OUT / "shots" / "app_end.png"))

            # sheet for the customer
            await page.evaluate(f"window.bolkhata.openSheet({mohan['id']})")
            await asyncio.sleep(1.0)
            await page.screenshot(path=str(OUT / "shots" / "sheet.png"))
            await page.keyboard.press("Escape")

            # mobile app
            m_ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                                        is_mobile=True, has_touch=True, locale="hi-IN")
            m = await m_ctx.new_page()
            await m.goto(BASE + "/?v=m")
            await m.wait_for_selector("#customers li")
            await asyncio.sleep(1.2)
            await m.screenshot(path=str(OUT / "shots" / "mobile.png"))
            await b.close()
        (OUT / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(events, ensure_ascii=False, indent=1)[:4000])
    finally:
        srv.terminate()


asyncio.run(main())
