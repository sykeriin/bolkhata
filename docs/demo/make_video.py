"""Build the BolKhata demo video from real app footage (capture.py) plus motion graphics (compose.html).

  python docs/demo/make_video.py OUT_DIR            full render -> docs/BolKhata-demo.mp4
  python docs/demo/make_video.py OUT_DIR --preview  one still per section -> OUT_DIR/preview/*.jpg

Voice: narration, shopkeeper lines and app replies are synthesised with edge-tts. To use a real voice for any
narration line, save it as docs/demo/voice/<id>.wav (or .mp3/.m4a), with <id> from LINES below, and re-run.
"""
import asyncio, hashlib, html, http.server, json, sys, threading, urllib.parse, wave, functools, shutil, subprocess
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import numpy as np
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]).resolve()
PREVIEW = "--preview" in sys.argv
DEST = ROOT / "docs" / "BolKhata-demo.mp4"
VOICE_DIR = ROOT / "docs" / "demo" / "voice"
FF = imageio_ffmpeg.get_ffmpeg_exe()
SR, FPS, PORT = 48000, 30, 8791
NARR, CMD, APP = ("en-IN-PrabhatNeural", "+12%"), ("hi-IN-MadhurNeural", "+0%"), ("hi-IN-SwaraNeural", "+20%")

LINES = {
    "n1": "Every evening, in more than a crore kirana shops, the udhaar lives in a notebook.",
    "n1b": "Pages get lost, payments get forgotten, and asking for money is awkward.",
    "n2": "So we turned the notebook into a voice.",
    "n3": "Say it the way you'd tell your munim. BolKhata hears the name, the amount, and what happened.",
    "z1": "And every entry says why it was written, so the shopkeeper can trust it.",
    "t1": "A name it has never heard? It asks before writing a single rupee.",
    "z2": "Inka means Kabir. It remembers the conversation.",
    "t2": "Hindi, Hinglish or English. Same khata.",
    "z3": "Totals, balances and today's summary, just by asking.",
    "t3": "Now the part every shopkeeper hates: asking for money.",
    "z4": "One sentence makes a polite WhatsApp reminder, with a UPI link to pay.",
    "ph": "Mohan opens the link and pays from any UPI app.",
    "z5": "The money lands in the khata by itself. Nobody typed a thing.",
    "a1": "The browser turns speech into text, Groq's model reads the meaning, "
          "and a rules engine guards the money, so AI can never invent an amount.",
    "a2": "No AI key? The rules run the whole shop.",
    "pr": "It starts with one command, works on any phone, and fifty-eight tests check every flow you just saw.",
    "end": "BolKhata. Bolo, khata likho.",
}
TR = {  # English subtitles under the Hindi lines
    "मोहन को दो सौ रुपये उधार दिए": "Gave Mohan ₹200 on credit",
    "गुप्ता जी का कितना बाकी है": "How much does Gupta ji owe?",
    "कबीर ने दो सौ जमा किए": "Kabir paid ₹200",
    "इनका नया खाता बनाइए": "Open a new account for him",
    "मोहन को याद दिलाओ": "Remind Mohan",
    "मोहन के खाते में": "Wrote ₹200 on Mohan's account. He now owes ₹520.",
    "गुप्ता जी पर": "Gupta ji owes ₹1,200.",
    "कबीर नाम का": "No account called Kabir. Open one and record ₹200? Say 'yes'.",
    "नया खाता बना": "New account: Kabir. ₹200 received, so Kabir is ₹200 in advance.",
    "मोहन के लिए": "A ₹520 reminder for Mohan is ready, with a UPI pay link. The khata updates itself when he pays.",
    "मोहन ने UPI": "Mohan sent ₹520 by UPI. Booked automatically. All settled.",
}


def tr(text):
    return next((v for k, v in TR.items() if text.startswith(k)), "")


# ------------------------------------------------------------------ audio helpers
def to_wav(src: Path, dst: Path):
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(SR), str(dst)], check=True)


def read_wav(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    idx = np.nonzero(np.abs(a) > 0.012)[0]
    if len(idx):  # trim silence, keep a short margin
        a = a[max(0, idx[0] - int(.03 * SR)): idx[-1] + int(.08 * SR)]
    return a


async def tts(text: str, voice, key=None) -> np.ndarray:
    for ext in ("wav", "mp3", "m4a"):
        own = VOICE_DIR / f"{key}.{ext}" if key else None
        if own and own.exists():
            dst = OUT / "tts" / f"own_{key}.wav"
            to_wav(own, dst)
            print("using recorded voice for", key)
            return read_wav(dst)
    h = hashlib.sha1(f"{voice}|{text}".encode()).hexdigest()[:16]
    mp3, wav = OUT / "tts" / f"{h}.mp3", OUT / "tts" / f"{h}.wav"
    if not wav.exists():
        for attempt in range(4):
            try:
                await edge_tts.Communicate(text, voice[0], rate=voice[1]).save(str(mp3))
                break
            except Exception as e:  # edge-tts is a network call; retry
                print("tts retry", attempt, e)
                await asyncio.sleep(1.5)
        to_wav(mp3, wav)
    return read_wav(wav)


def dur(a):
    return len(a) / SR


def music(n):
    """Soft original pad + pluck loop (Am F C G), ducked under voices later."""
    f = lambda m: 440 * 2 ** ((m - 69) / 12)
    beat = 60 / 92
    bar = beat * 4
    prog = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]
    out = np.zeros(n + SR * 3, np.float32)
    for b in range(int(n / SR / bar) + 1):
        ch, s0 = prog[b % 4], int(b * bar * SR)
        tt = np.arange(int((bar + 1.2) * SR)) / SR
        env = np.minimum(1, tt / .8) * np.exp(-np.maximum(0, tt - bar) / .35)
        seg = sum((np.sin(2 * np.pi * f(m) * tt) + .25 * np.sin(4 * np.pi * f(m) * tt)) for m in ch) * .05 * env
        seg += np.sin(2 * np.pi * f(ch[0] - 24) * tt) * .09 * env
        out[s0:s0 + len(seg)] += seg[: len(out) - s0]
        for k in range(8):
            ps = s0 + int(k * beat / 2 * SR)
            tp = np.arange(int(.6 * SR)) / SR
            m = ch[k % 3] + 12 + (12 if k in (3, 6) else 0)
            pl = np.sin(2 * np.pi * f(m) * tp) * np.exp(-tp * 6) * .045
            out[ps:ps + len(pl)] += pl[: max(0, len(out) - ps)]
    return out[:n]


def whoosh():
    n = int(.7 * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(3)
    x = rng.standard_normal(n).astype(np.float32)
    x = np.convolve(x, np.ones(12) / 12, "same")
    env = np.sin(np.pi * np.clip(t / .7, 0, 1)) ** 2
    return x * env * .35


def ding():
    t = np.arange(int(1.2 * SR)) / SR
    return (np.sin(2 * np.pi * 1318.5 * t) * .5 + np.sin(2 * np.pi * 1975.5 * t) * .35) * np.exp(-t * 4) * .35


def pop():
    t = np.arange(int(.09 * SR)) / SR
    fr = 900 - 4000 * t
    return np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t * 40) * .3


# ------------------------------------------------------------------ timeline
EV = json.loads((OUT / "events.json").read_text(encoding="utf-8"))
T = 0.0
SECTIONS, VOICE, FX, SUBS = [], [], [], []


def smooth(x, k):
    """Centred moving average via a running sum (np.convolve here is O(n*k): minutes for a 3-minute mix)."""
    c = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    i = np.arange(len(x))
    lo, hi = np.clip(i - k // 2, 0, len(x)), np.clip(i - k // 2 + k, 0, len(x))
    return ((c[hi] - c[lo]) / k).astype(np.float32)


def add(kind, d, **kw):
    global T
    s = dict(kind=kind, t0=round(T, 3), dur=round(d, 3), **kw)
    SECTIONS.append(s)
    T += d
    return s


def nframes(scene):
    return len(list((OUT / scene).glob("f*.jpg")))


async def main():
    (OUT / "tts").mkdir(exist_ok=True)
    sem = asyncio.Semaphore(5)

    async def get(text, voice, key=None):
        async with sem:
            return await tts(text, voice, key)

    keys = list(LINES)
    nar = dict(zip(keys, await asyncio.gather(*[get(LINES[k], NARR, k) for k in keys])))
    lines = {}
    for scene in ("credit", "kabir", "english", "remind", "paid"):
        for e in EV[scene]:
            if e["type"] == "say":
                lines[e["text"]] = CMD
            elif e.get("text"):
                lines[e["text"]] = APP
    said = dict(zip(lines, await asyncio.gather(*[get(t, v) for t, v in lines.items()])))
    for k, a in nar.items():
        print(f"{k}: {dur(a):.1f}s")

    def put(t, a, gain=1.0):
        VOICE.append((t, a, gain))

    # 1. hook: notebook -> problems -> morph into the mic -> logo
    n2 = .5 + dur(nar["n1"]) + .5
    n3 = n2 + dur(nar["n1b"]) + .45
    put(T + .5, nar["n1"]); put(T + n2, nar["n1b"]); put(T + n3, nar["n2"])
    FX.append((T + n3, whoosh()))
    add("intro", max(n3 + 4.2, n3 + dur(nar["n2"]) + 1.2), marks={"n2": n2, "n3": n3}, fadeIn=0)

    # 2. a sentence splits into name / amount / meaning and becomes the app
    first = EV["credit"][0]["text"]
    c0 = said[first]
    n3s = .3 + dur(c0) + .4
    put(T + .3, c0); put(T + n3s, nar["n3"])
    for j in range(3):
        FX.append((T + 3.0 + j * .3, pop()))
    add("parse", max(8.4, n3s + dur(nar["n3"]) + .4), fadeOut=0,
        words=[["मोहन", "#2c62e8"], ["को", ""], ["दो सौ", "#178a55"], ["रुपये", ""], ["उधार दिए", "#e2622b"]],
        chips=[["NAME", "मोहन", "#2c62e8"], ["AMOUNT", "₹200", "#178a55"], ["MEANING", "उधार → owes more", "#e2622b"]],
        first="credit/f00000.jpg")

    def clip(scene, start=0.0, fadeIn=.35, fadeOut=0, enter=True, tail=.35, skip_first=False):
        evs = [e for e in EV[scene] if e["type"] in ("say", "reply", "pay_arrived")]
        nf = nframes(scene)
        clen = nf / FPS
        segs, c, s, aend, t0 = [], start, 0.0, 0.0, T
        for i, e in enumerate(evs):
            kind = "say" if e["type"] == "say" else "reply"
            if skip_first and i == 0:
                continue
            a = said[e["text"]]
            need = aend + (.35 if kind == "say" else .1) if aend else 0
            se = s + (e["t"] - c)
            if se < need:
                hc = max(c, e["t"] - .25)
                if hc > c:
                    segs.append({"c0": c, "c1": hc, "dur": hc - c}); s += hc - c; c = hc
                segs.append({"hold": c, "dur": need - se}); s += need - se
                se = need
            at = se + (.15 if kind == "reply" else 0)
            put(t0 + at, a, .9 if kind == "reply" else 1.0)
            if e["type"] == "pay_arrived":
                FX.append((t0 + se, ding()))
            aend = at + dur(a)
            who = "SHOPKEEPER SAYS" if kind == "say" else ("PAYMENT ARRIVES" if e["type"] == "pay_arrived" else "BOLKHATA REPLIES")
            en = tr(e["text"])
            SUBS.append({"t0": t0 + at - .05, "t1": t0 + aend + .5, "who": who,
                         "text": html.escape(e["text"]) + (f"<em>{html.escape(en)}</em>" if en else "")})
        segs.append({"c0": c, "c1": clen, "dur": clen - c}); s += clen - c
        if s < aend + tail:
            segs.append({"hold": clen - 1 / FPS, "dur": aend + tail - s}); s = aend + tail
        add("clip", s, scene=scene, nframes=nf, segs=segs, enter=enter, fadeIn=fadeIn, fadeOut=fadeOut)

    def zoom(still, region, kicker, callout, key, extra=0.0):
        put(T + .55, nar[key])
        FX.append((T + .2, whoosh() * .6))
        add("zoom", max(3.2, .55 + dur(nar[key]) + .5 + extra), still=f"shots/{still}", region=region,
            kicker=kicker, callout=callout, fadeIn=0)

    def title(num, kicker, text, key):
        put(T + .35, nar[key])
        FX.append((T, whoosh()))
        add("title", max(2.6, .35 + dur(nar[key]) + .4), num=num, kicker=kicker, text=text)

    # 3. the real app
    clip("credit", start=.5, fadeIn=0, enter=False, skip_first=False)
    zoom("credit_end.png", [180, 296, 600, 404], "AI · GROQ", "Every entry explains why", "z1")
    title("02", "NEW CUSTOMER", "A name it has never heard? It asks first.", "t1")
    clip("kabir", start=.2)
    zoom("kabir_end.png", [170, 360, 690, 615], "MEMORY", "“इनका” → कबीर", "z2")
    title("03", "ANY LANGUAGE", "Hindi, Hinglish or English. Same khata.", "t2")
    clip("english", start=.25)
    zoom("english_end.png", [170, 535, 690, 625], "ASK ANYTHING", "Totals in one sentence", "z3")
    title("04", "GETTING PAID", "The part every shopkeeper hates: asking for money.", "t3")
    clip("remind", start=.1)
    zoom("remind_end.png", [170, 495, 690, 625], "ONE SENTENCE", "Reminder + UPI pay link", "z4")

    # 4. the customer's phone
    wa = EV.get("wa_url") or ""
    msg = urllib.parse.parse_qs(urllib.parse.urlparse(wa).query).get("text", [""])[0]
    m = html.escape(msg)
    for w in msg.split():
        if w.startswith("http"):
            m = m.replace(html.escape(w), f"<u>{html.escape(w)}</u>")
    put(T + .4, nar["ph"])
    tap1, tap2 = 2.0, 4.1
    coin = tap2 + 1.5
    FX.append((T + tap2 + .5, ding() * .6))
    add("phone", coin + 1.25, msg=m, marks={"tap1": tap1, "tap2": tap2, "coin": coin}, fadeOut=.3)
    clip("paid", start=1.15, fadeIn=.3)
    zoom("app_end.png", [170, 560, 690, 640], "UPI · AUTOMATIC", "Booked by itself", "z5")

    # 5. how it works, and why it keeps working without the AI
    a2 = .6 + dur(nar["a1"]) + .45
    put(T + .6, nar["a1"]); put(T + a2, nar["a2"])
    FX.append((T, whoosh()))
    add("arch", a2 + dur(nar["a2"]) + 1.8, marks={"guard": .6 + dur(nar["a1"]) * .62, "nokey": a2 - .1})
    put(T + .5, nar["pr"])
    FX.append((T, whoosh()))
    add("proof", max(5.4, .5 + dur(nar["pr"]) + .9))
    put(T + .7, nar["end"])
    FX.append((T, whoosh()))
    add("end", max(4.6, .7 + dur(nar["end"]) + 2.2), fadeOut=0)

    SUBS.sort(key=lambda x: x["t0"])
    for a, b in zip(SUBS, SUBS[1:]):
        a["t1"] = min(a["t1"], b["t0"])
    TL = {"sections": SECTIONS, "subs": SUBS}
    print(f"total {T:.1f}s, {len(SECTIONS)} sections")
    if T > 179:
        print("WARNING: longer than 3 minutes")
    shutil.copy(Path(__file__).with_name("compose.html"), OUT / "compose.html")

    # ---- serve OUT and render frames
    handler = functools.partial(type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}),
                                directory=str(OUT))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    total = int(np.ceil(T * FPS))
    if PREVIEW:
        frames = []
        for s in SECTIONS:
            for f in (.35, .7, .95):
                frames.append(int((s["t0"] + s["dur"] * f) * FPS))
        rd = OUT / "preview"
    else:
        frames = list(range(total))
        rd = OUT / "render"
    # --encode-only reuses frames from a previous full render (e.g. after swapping in recorded voice lines
    # that keep the same timing); otherwise frames are rendered fresh.
    reuse = "--encode-only" in sys.argv and not PREVIEW and len(list(rd.glob("r*.jpg"))) == total
    if not reuse:
        shutil.rmtree(rd, ignore_errors=True)
        rd.mkdir()
    async with async_playwright() as pw:
        b = await pw.chromium.launch(args=["--font-render-hinting=none"])
        W = 1 if PREVIEW else 6
        if reuse:
            frames = []
        chunk = (len(frames) + W - 1) // W
        done = [0]

        async def work(k):
            ctx = await b.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            page = await ctx.new_page()
            page.on("pageerror", lambda e: print("PAGE ERROR", e))
            await page.add_init_script("window.TL=" + json.dumps(TL, ensure_ascii=False) + ";")
            await page.goto(f"http://127.0.0.1:{PORT}/compose.html")
            await page.evaluate("window.ready")
            for i in frames[k * chunk:(k + 1) * chunk]:
                await page.evaluate(f"seek({i / FPS})")
                await page.screenshot(path=str(rd / f"r{i:05d}.jpg"), type="jpeg", quality=90)
                done[0] += 1
                if done[0] % 300 == 0:
                    print(f"  {done[0]}/{len(frames)} frames", flush=True)
            await ctx.close()

        await asyncio.gather(*[work(k) for k in range(W)])
        await b.close()
    srv.shutdown()
    if PREVIEW:
        print("preview frames in", rd)
        return

    # ---- audio mix
    n = total * SR // FPS + SR
    voice, fx = np.zeros(n, np.float32), np.zeros(n, np.float32)
    for t, a, g in VOICE:
        i = int(t * SR)
        voice[i:i + len(a)] += a[: max(0, n - i)] * g
    for t, a in FX:
        i = int(t * SR)
        fx[i:i + len(a)] += a[: max(0, n - i)]
    env = smooth(np.abs(voice), int(.25 * SR))
    duck = 1 - .65 * np.clip(env / .03, 0, 1)
    duck = smooth(duck, int(.2 * SR))
    bed = music(n) * duck * .55
    fade = np.ones(n, np.float32)
    fl = int(2.5 * SR)
    end = total * SR // FPS
    fade[end - fl:end] = np.linspace(1, 0, fl)
    fade[end:] = 0
    fade[: int(.6 * SR)] = np.linspace(0, 1, int(.6 * SR))
    mix = voice * 1.0 + fx * .6 + bed * fade
    mix /= max(1.0, np.abs(mix).max() / .95)
    wav = OUT / "mix.wav"
    with wave.open(str(wav), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())
    subprocess.run([FF, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(rd / "r%05d.jpg"), "-i", str(wav),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-b:a", "160k", "-ac", "2", "-shortest", "-movflags", "+faststart", str(DEST)], check=True)
    (OUT / "timeline.json").write_text(json.dumps(TL, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", DEST, f"{DEST.stat().st_size / 1e6:.1f} MB")


asyncio.run(main())
