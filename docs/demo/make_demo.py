"""Record the BolKhata demo video: TTS clips + Playwright screen recording + ffmpeg mux."""
import asyncio, json, os, subprocess, sys, time, urllib.request, wave
from pathlib import Path

import numpy as np
import edge_tts
import imageio_ffmpeg
from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
CLIPS = HERE / "clips"; CLIPS.mkdir(exist_ok=True)
VID = HERE / "vid"; VID.mkdir(exist_ok=True)
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "demo.mp4"
FF = imageio_ffmpeg.get_ffmpeg_exe()
BASE = "http://127.0.0.1:8765"
SR = 24000

NARR = "en-IN-NeerjaNeural"
SHOP = "hi-IN-MadhurNeural"
APP = "hi-IN-SwaraNeural"

# (kind, text, caption) ; kind: narr | cmd | cmd_en | click_en | sheet | wa | title | outro
SCRIPT = [
    ("title", None, None),
    ("narr", "India has over a crore kirana shops, and most run on udhaar written in a paper notebook. Pages get lost, totals go wrong, and asking a regular customer for money is awkward.", None),
    ("app", None, None),
    ("narr", "BolKhata is a voice-first khata. The shopkeeper does not type. They tap one big button and speak, in Hindi, English, or a mix.", None),
    ("cmd", "रमेश को दो सौ रुपये उधार दिए", "Gave Ramesh ₹200 on credit"),
    ("narr", "A new customer is created, the amount is written, and the answer is spoken back, so nobody has to read the screen.", None),
    ("cmd", "सुनीता ने 300 जमा किए", "Sunita paid ₹300"),
    ("narr", "If something is missing, BolKhata simply asks.", None),
    ("cmd", "मोहन को उधार", "Credit to Mohan…"),
    ("cmd", "150", "150"),
    ("cmd", "गुप्ता जी का कितना बाकी है", "How much does Gupta ji owe?"),
    ("cmd", "गुप्ता जी को याद दिलाओ", "Remind Gupta ji"),
    ("wa", None, None),
    ("narr", "One tap opens a polite WhatsApp reminder. No awkward conversation, and every message says sent via BolKhata, which is how it spreads from shop to shop.", None),
    ("cmd", "आज का हिसाब", "Today's summary"),
    ("narr", "Made a mistake? Just say so.", None),
    ("cmd", "गलती हटाओ", "Undo that"),
    ("click_en", None, None),
    ("narr", "The same flow works in English, and with Hinglish too.", None),
    ("cmd_en", "Ramesh paid 50", "Ramesh paid ₹50"),
    ("sheet", None, None),
    ("narr", "Every entry keeps the exact words that were spoken, so the shopkeeper and the customer can both trust the record.", None),
    ("close_sheet", None, None),
    ("narr", "It starts with one command, docker compose up, and needs no keys. Built-in rules understand Hindi, Hinglish and English. An optional AI helper only steps in for unclear sentences; without a key it just shows key not set.", None),
    ("outro", None, None),
    ("narr", "BolKhata. Bolo, khata likho.", None),
]


def post(path, body=None):
    r = urllib.request.Request(BASE + path, data=json.dumps(body or {}).encode(),
                               headers={"content-type": "application/json", "x-bolkhata": "1"}, method="POST")
    return json.load(urllib.request.urlopen(r))


def wav_dur(p):
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


async def tts(text, voice, out, rate="+0%"):
    mp3 = out.with_suffix(".mp3")
    await edge_tts.Communicate(text, voice, rate=rate).save(str(mp3))
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(mp3), "-af", "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse", "-ac", "1", "-ar", str(SR), str(out)], check=True)


async def build_clips():
    # pass 1: real replies from the app
    post("/api/reset?seed=true")
    replies = {}
    lang = "hi"
    for kind, text, _ in SCRIPT:
        if kind == "click_en":
            lang = "en"
        if kind in ("cmd", "cmd_en"):
            replies[text] = post("/api/command", {"text": text, "lang": lang})["reply"]
    post("/api/reset?seed=true")
    jobs, plan = [], []
    for i, (kind, text, cap) in enumerate(SCRIPT):
        item = {"kind": kind, "text": text, "cap": cap}
        if kind == "narr":
            item["clip"] = CLIPS / f"{i:02d}_narr.wav"
            jobs.append(tts(text, NARR, item["clip"], "+8%"))
        elif kind in ("cmd", "cmd_en"):
            item["clip"] = CLIPS / f"{i:02d}_cmd.wav"
            item["reply"] = replies[text]
            item["rclip"] = CLIPS / f"{i:02d}_reply.wav"
            jobs.append(tts(text, SHOP, item["clip"]))
            jobs.append(tts(replies[text].replace("₹", "₹ "), APP, item["rclip"], "+10%"))
        plan.append(item)
    await asyncio.gather(*jobs)
    return plan


OVERLAY_JS = r"""
(() => {
  if (window.__ov) return;
  const css = document.createElement('style');
  css.textContent = `
  #ov-card{position:fixed;inset:0;z-index:9999;display:grid;place-items:center;background:#14532d;color:#fff;
    font-family:Mukta,sans-serif;text-align:center;transition:opacity .6s}
  #ov-card h1{font-size:96px;margin:0;font-weight:800;letter-spacing:.5px;line-height:1}
  #ov-card .hi{font-size:44px;margin:10px 0 26px;opacity:.95}
  #ov-card .sub{font-size:26px;opacity:.85;max-width:900px;margin:0 auto}
  #ov-card .pill{display:inline-block;margin-top:28px;font-size:20px;padding:6px 18px;border-radius:99px;background:rgb(255 255 255/.14)}
  #ov-card code{font-family:ui-monospace,Consolas,monospace;background:rgb(0 0 0/.25);padding:4px 12px;border-radius:8px}
  #ov-sub{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:9998;max-width:1100px;
    background:rgb(20 20 18/.86);color:#fff;font:500 21px/1.35 Mukta,sans-serif;padding:8px 18px;border-radius:12px;
    text-align:center;transition:opacity .25s;opacity:0}
  #ov-sub .g{color:#f5c38f}
  #ov-note{position:fixed;right:10px;bottom:6px;z-index:9997;font:12px Mukta,sans-serif;color:#6b6457;background:rgb(255 253 248/.9);
    padding:1px 8px;border-radius:6px}
  #ov-wa{position:fixed;right:40px;top:110px;z-index:9996;width:430px;background:#e5ddd5;border-radius:18px;padding:14px;
    box-shadow:0 18px 50px rgb(0 0 0/.3);font-family:Mukta,sans-serif;transition:opacity .4s, transform .4s}
  #ov-wa .h{display:flex;align-items:center;gap:10px;background:#075e54;color:#fff;margin:-14px -14px 12px;padding:10px 14px;border-radius:18px 18px 0 0;font-weight:700}
  #ov-wa .b{background:#dcf8c6;border-radius:10px;padding:10px 12px;font-size:19px;line-height:1.4;color:#111}
  #ov-wa .u{font-size:12px;color:#555;margin-top:8px;word-break:break-all}
  .ov-tap{position:fixed;z-index:9995;width:46px;height:46px;margin:-23px 0 0 -23px;border-radius:50%;
    background:rgb(224 112 26/.35);border:3px solid #e0701a;animation:ovtap .7s ease-out forwards;pointer-events:none}
  @keyframes ovtap{from{transform:scale(.4);opacity:1}to{transform:scale(1.5);opacity:0}}`;
  document.head.appendChild(css);
  const sub = document.createElement('div'); sub.id = 'ov-sub'; document.body.appendChild(sub);
  const note = document.createElement('div'); note.id = 'ov-note';
  note.textContent = 'Demo recording: spoken lines are synthesized voices fed through the app’s test hook (same path as the mic).';
  document.body.appendChild(note);
  window.__ov = {
    card(html){ let c=document.getElementById('ov-card'); if(!c){c=document.createElement('div');c.id='ov-card';document.body.appendChild(c);} c.style.opacity=1; c.innerHTML=html; },
    hideCard(){ const c=document.getElementById('ov-card'); if(c){ c.style.opacity=0; setTimeout(()=>c.remove(),650);} },
    sub(html){ sub.innerHTML=html; sub.style.opacity=html?1:0; },
    tap(sel){ const el=document.querySelector(sel); if(!el) return; const r=el.getBoundingClientRect();
      const d=document.createElement('div'); d.className='ov-tap'; d.style.left=(r.left+r.width/2)+'px'; d.style.top=(r.top+r.height/2)+'px';
      document.body.appendChild(d); setTimeout(()=>d.remove(),800); },
    wa(){ const a=[...document.querySelectorAll('.wa-btn')].pop(); if(!a) return; const u=new URL(a.href);
      const w=document.createElement('div'); w.id='ov-wa';
      w.innerHTML=`<div class="h">WhatsApp • +91 ${u.pathname.slice(3)}</div><div class="b"></div><div class="u"></div>`;
      w.querySelector('.b').textContent=u.searchParams.get('text'); w.querySelector('.u').textContent=a.href.slice(0,90)+'…';
      w.style.opacity=0; w.style.transform='translateY(10px)'; document.body.appendChild(w);
      requestAnimationFrame(()=>{w.style.opacity=1;w.style.transform='none';}); },
    hideWa(){ const w=document.getElementById('ov-wa'); if(w){w.style.opacity=0; setTimeout(()=>w.remove(),450);} },
  };
})();
"""

TITLE_HTML = """<div><h1>BolKhata</h1><div class="hi">बोलो, खाता लिखो</div>
<div class="sub">A voice-first udhaar ledger for India’s kirana shops.<br>Speak in Hindi, English or Hinglish. The khata writes itself.</div>
<div class="pill">Theme: Livelihoods and small business</div></div>"""
OUTRO_HTML = """<div><h1>BolKhata</h1><div class="hi">बोलो, खाता लिखो</div>
<div class="sub" style="font-size:28px;line-height:1.7"><code>docker compose up</code> → <code>http://localhost:8000</code><br>
No keys needed · Hindi · Hinglish · English · WhatsApp reminders</div>
<div class="pill">Voice in: browser speech recognition · Voice out: speech synthesis · Rules engine + optional AI helper</div></div>"""


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def record(plan):
    events = []  # (t, wav)
    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1,
                             record_video_dir=str(VID), record_video_size={"width": 1280, "height": 720},
                             locale="hi-IN")
        page = ctx.new_page()
        t0 = time.monotonic()
        now = lambda: time.monotonic() - t0
        page.goto(BASE + "/")
        page.wait_for_selector("#customers li")
        page.evaluate("document.fonts.ready")
        page.evaluate(OVERLAY_JS)
        page.evaluate("h => __ov.card(h)", TITLE_HTML)
        page.wait_for_timeout(300)
        lead = now()
        page.wait_for_timeout(900)

        def hold(sec):
            page.wait_for_timeout(int(sec * 1000))

        on_title = True
        for it in plan:
            k = it["kind"]
            if k == "title":
                hold(0.6)
            elif k == "narr":
                d = wav_dur(it["clip"])
                events.append((now(), it["clip"]))
                page.evaluate("h => __ov.sub(h)", esc(it["text"]))
                hold(d + 0.45)
                page.evaluate("__ov.sub('')")
            elif k == "app":
                page.evaluate("__ov.hideCard()")
                hold(0.7)
            elif k in ("cmd", "cmd_en"):
                d = wav_dur(it["clip"])
                words = it["text"].split(" ")
                units = sum(len(w) + 1 for w in words)
                char_ms = max(20, int((d * 1000 - 250) / units))
                page.evaluate("__ov.tap('#mic')")
                hold(0.25)
                page.evaluate("h => __ov.sub(h)", f"🎙 {esc(it['text'])} <span class='g'>· “{esc(it['cap'])}”</span>")
                events.append((now(), it["clip"]))
                page.evaluate("([t, ms]) => window.bolkhata.simulate(t, {charMs: ms, speak: false})", [it["text"], char_ms])
                hold(0.15)
                rd = wav_dur(it["rclip"])
                events.append((now(), it["rclip"]))
                page.evaluate("h => __ov.sub(h)", f"🔊 {esc(it['reply'])}")
                hold(rd + 0.55)
                page.evaluate("__ov.sub('')")
            elif k == "wa":
                page.evaluate("__ov.tap('.wa-btn')")
                hold(0.3)
                page.evaluate("__ov.wa()")
                hold(1.2)
                it["_wa_open"] = True
            elif k == "click_en":
                page.evaluate("__ov.hideWa()")
                page.evaluate("__ov.tap('.lang button[data-lang=en]')")
                hold(0.25)
                page.click(".lang button[data-lang=en]")
                hold(1.0)
            elif k == "sheet":
                page.evaluate("__ov.tap('#customers li')")
                hold(0.25)
                page.click("#customers li:has-text('रमेश')")
                hold(0.8)
            elif k == "close_sheet":
                page.click("#sheetClose")
                hold(0.4)
                page.evaluate("__ov.tap('#aiChip')")
                hold(0.2)
            elif k == "outro":
                if page.evaluate("document.getElementById('sheet').open"):
                    page.click("#sheetClose")
                page.evaluate("h => __ov.card(h)", OUTRO_HTML)
                hold(1.2)
            # hide the WhatsApp preview once the narrator after it has finished
            if k == "narr" and any(x.get("_wa_open") for x in plan):
                for x in plan:
                    if x.get("_wa_open"):
                        x["_wa_open"] = False
                        page.evaluate("__ov.hideWa()")
        hold(1.5)
        total = now()
        vpath = page.video.path()
        ctx.close(); br.close()
    return events, total, vpath, lead


def mix(events, total, out_wav):
    n = int((total + 0.5) * SR)
    buf = np.zeros(n, dtype=np.float32)
    for t, clip in events:
        with wave.open(str(clip)) as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        s = int(t * SR)
        e = min(n, s + len(a))
        buf[s:e] += a[: e - s]
    peak = float(np.max(np.abs(buf))) or 1
    buf = buf / max(peak, 1.0) * 0.95 if peak > 0.95 else buf
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())


def main():
    plan = asyncio.run(build_clips())
    print("clips ready")
    post("/api/reset?seed=true")
    for f in VID.glob("*.webm"):
        f.unlink()
    events, total, vpath, lead = record(plan)
    print(f"recorded {total:.1f}s -> {vpath}")
    post("/api/reset?seed=true")
    wav = HERE / "mix.wav"
    mix([(t - lead, c) for t, c in events], total - lead, wav)
    subprocess.run([FF, "-y", "-loglevel", "error", "-ss", f"{lead:.3f}", "-i", str(vpath), "-i", str(wav),
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "160k", "-shortest",
                    "-movflags", "+faststart", str(OUT)], check=True)
    print("wrote", OUT, f"{OUT.stat().st_size/1e6:.1f} MB")
    json.dump([(round(t, 2), Path(c).name) for t, c in events], open(HERE / "events.json", "w"), indent=0)


if __name__ == "__main__":
    main()
