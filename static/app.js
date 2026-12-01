// BolKhata front end: tap the mic, speak, the khata updates and talks back.
const $ = (s) => document.querySelector(s);

const I18N = {
  hi: {
    tagline: "बोलो, खाता लिखो", totalDue: "कुल बाकी", todayCredit: "आज उधार", todayPaid: "आज जमा",
    intro: "नमस्ते! माइक दबाइए और बोलिए, जैसे “रमेश को 200 रुपये उधार दिए”।",
    micHint: "दबाइए और बोलिए", listening: "सुन रहा हूँ… बोलिए", thinking: "लिख रहा हूँ…",
    typePh: "या यहाँ लिखिए…", send: "भेजें", customers: "ग्राहक", recent: "हाल की एंट्री",
    noMic: "इस ब्राउज़र में आवाज़ नहीं चलती। Chrome या Edge खोलिए, या नीचे लिखिए।",
    micDenied: "माइक की अनुमति नहीं मिली। पता-पट्टी में 🔒 दबाकर माइक चालू कीजिए, या नीचे लिखिए।",
    micNetwork: "आवाज़ पहचानने वाली सेवा तक नहीं पहुँच पाए। Chrome या Edge में खोलिए (Brave/Opera में यह बंद रहती है), या नीचे लिखिए।",
    micNone: "कोई माइक नहीं मिला। माइक जोड़िए, या नीचे लिखिए।",
    sendReminder: "WhatsApp पर याद दिलाएं", undo: "↩ हटाएं", you: "आपने कहा",
    due: "बाकी", settled: "बराबर", advance: "एडवांस", credit: "उधार", payment: "जमा",
    noPhone: "नंबर नहीं है", aiOn: "AI सहायक: चालू", aiOff: "AI सहायक: key not set",
    understoodVia: "AI ने समझा", heardNothing: "कुछ सुनाई नहीं दिया, फिर से बोलिए।",
    netErr: "सर्वर से जुड़ नहीं पाया। फिर कोशिश कीजिए।", customersN: (n) => `${n} खाते`,
    examples: ["रमेश को 200 रुपये उधार दिए", "मोहन ने 300 जमा किए", "सुनीता का कितना बाकी है?",
      "कुल कितना बाकी है?", "गुप्ता जी को याद दिलाओ", "गलती हटाओ"],
    ago: { now: "अभी", m: "मिनट पहले", h: "घंटे पहले", d: "दिन पहले", d1: "कल" },
  },
  en: {
    tagline: "Speak it. We write the khata.", totalDue: "Total due", todayCredit: "Credit today", todayPaid: "Paid today",
    intro: "Hi! Tap the mic and speak, for example “Ramesh took 200 rupees on credit”.",
    micHint: "Tap and speak", listening: "Listening… speak now", thinking: "Writing it down…",
    typePh: "Or type here…", send: "Send", customers: "Customers", recent: "Recent entries",
    noMic: "Voice isn't supported in this browser. Open Chrome or Edge, or type below.",
    micDenied: "Microphone permission was denied. Click the 🔒 in the address bar to allow the mic, or type below.",
    micNetwork: "Couldn't reach the speech service. Open this page in Chrome or Edge (Brave and Opera block it), or type below.",
    micNone: "No microphone found. Connect one, or type below.",
    sendReminder: "Send WhatsApp reminder", undo: "↩ Undo", you: "You said",
    due: "due", settled: "settled", advance: "advance", credit: "credit", payment: "paid",
    noPhone: "no number", aiOn: "AI helper: on", aiOff: "AI helper: key not set",
    understoodVia: "AI understood", heardNothing: "I didn't hear anything. Please try again.",
    netErr: "Couldn't reach the server. Please try again.", customersN: (n) => `${n} accounts`,
    examples: ["Ramesh took 200 rupees on credit", "Mohan paid 300", "How much does Sunita owe?",
      "Total pending?", "Remind Gupta ji", "Undo that"],
    ago: { now: "just now", m: "min ago", h: "hr ago", d: "days ago", d1: "yesterday" },
  },
};

const store = {
  get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
};

let lang = store.get("bk-lang", "hi");
let speakReplies = true;
let lastState = null;
const t = (k) => I18N[lang][k];

// ---------------------------------------------------------------- formatting
function rs(v) {
  const n = Math.round(Math.abs(v) * 100) / 100;
  return "₹" + n.toLocaleString("en-IN");
}
function ago(ts) {
  const s = Date.now() / 1000 - ts, a = t("ago");
  if (s < 60) return a.now;
  if (s < 3600) return `${Math.floor(s / 60)} ${a.m}`;
  if (s < 86400) return `${Math.floor(s / 3600)} ${a.h}`;
  const d = Math.floor(s / 86400);
  return d === 1 ? a.d1 : `${d} ${a.d}`;
}
function initials(name) {
  const p = name.trim().split(/\s+/);
  return (p[0]?.[0] || "?").toUpperCase();
}
function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ---------------------------------------------------------------- render
function applyLang() {
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const v = t(el.dataset.i18n);
    if (typeof v === "string") el.textContent = v;
  });
  document.querySelectorAll("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
  document.querySelectorAll(".lang button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === lang)));
  const ex = $("#examples");
  ex.innerHTML = "";
  t("examples").forEach((e) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = e;
    b.addEventListener("click", () => send(e));
    ex.appendChild(b);
  });
  if (rec) rec.lang = lang === "hi" ? "hi-IN" : "en-IN";
  if (lastState) render(lastState);
  refreshAiChip();
}

function render(st, flashId) {
  lastState = st;
  $("#totalDue").textContent = rs(st.total_due);
  $("#todayCredit").textContent = rs(st.today.credit);
  $("#todayPaid").textContent = rs(st.today.payment);
  $("#custCount").textContent = t("customersN")(st.customers.length);
  const ul = $("#customers");
  ul.innerHTML = "";
  for (const c of st.customers) {
    const li = document.createElement("li");
    li.dataset.id = c.id;
    const cls = c.balance > 0 ? "due" : c.balance < 0 ? "adv" : "zero";
    const lbl = c.balance > 0 ? t("due") : c.balance < 0 ? t("advance") : t("settled");
    li.innerHTML = `<span class="av" aria-hidden="true">${esc(initials(c.name))}</span>
      <span><span class="cname">${esc(c.name)}</span><span class="csub"> · ${ago(c.last_at)}</span></span>
      <span class="amt ${cls}">${rs(c.balance)}<small>${lbl}</small></span>`;
    li.tabIndex = 0;
    li.addEventListener("click", () => openSheet(c.id));
    li.addEventListener("keydown", (e) => { if (e.key === "Enter") openSheet(c.id); });
    if (flashId && c.id === flashId) li.classList.add("flash");
    ul.appendChild(li);
  }
  const rl = $("#recent");
  rl.innerHTML = "";
  for (const e of st.recent.slice(0, 6)) {
    const li = document.createElement("li");
    li.innerHTML = `<span><span class="k ${e.kind}">${t(e.kind)}</span>${esc(e.name)}
      ${e.said ? `<span class="said">“${esc(e.said)}”</span>` : ""}</span>
      <span><b>${rs(e.amount)}</b> <span class="muted" style="font-size:13px">${ago(e.created_at)}</span></span>`;
    rl.appendChild(li);
  }
}

function addTurn(kind, html, extra) {
  $("#introTurn")?.remove();
  const ol = $("#convo");
  const li = document.createElement("li");
  li.className = `turn ${kind}`;
  li.innerHTML = html;
  if (extra) li.appendChild(extra);
  ol.appendChild(li);
  while (ol.children.length > 8) ol.firstElementChild.remove();
  // keep the question and its answer in view together
  const anchor = kind.startsWith("bot") && li.previousElementSibling ? li.previousElementSibling : li;
  const showAll = li.offsetTop + li.offsetHeight + 6 - ol.clientHeight;
  ol.scrollTo({ top: Math.max(0, anchor.offsetTop - 4, showAll), behavior: "smooth" });
  return li;
}

// ---------------------------------------------------------------- speech out
function pickVoice() {
  const voices = speechSynthesis.getVoices();
  const want = lang === "hi" ? "hi" : "en-IN";
  return voices.find((v) => v.lang.replace("_", "-").startsWith(want))
    || (lang === "en" ? voices.find((v) => v.lang.startsWith("en")) : null);
}
// Voices load asynchronously; wait briefly the first time so we don't wrongly decide there is none.
function voicesReady() {
  if (!("speechSynthesis" in window)) return Promise.resolve();
  if (speechSynthesis.getVoices().length) return Promise.resolve();
  return new Promise((res) => {
    speechSynthesis.addEventListener("voiceschanged", res, { once: true });
    setTimeout(res, 1200);
  });
}
let player = null;
function stopSpeaking() {
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  if (player) { player.pause(); player = null; }
}
// Many Windows and Linux machines have no Hindi voice, and an English voice reads Devanagari as silence.
// Then the server speaks instead (free neural voice, no key). If that fails too, the reply stays on screen.
async function sayFromServer(text, l) {
  try {
    const r = await fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-bolkhata": "1" },
      body: JSON.stringify({ text: text.slice(0, 400), lang: l }),
    });
    if (!r.ok) return;
    const url = URL.createObjectURL(await r.blob());
    stopSpeaking();
    player = new Audio(url);
    player.onended = () => URL.revokeObjectURL(url);
    await player.play();
  } catch { /* autoplay blocked or offline: the text reply is still shown */ }
}
let lastUtterance = null; // keep a reference: Chrome can drop an utterance that gets garbage-collected
async function say(text) {
  if (!speakReplies) return;
  const l = lang;
  await voicesReady();
  const v = "speechSynthesis" in window ? pickVoice() : null;
  if (!v && l === "hi") return sayFromServer(text, l);
  if (!("speechSynthesis" in window)) return sayFromServer(text, l);
  stopSpeaking();
  const u = new SpeechSynthesisUtterance(text);
  if (v) u.voice = v;
  u.lang = l === "hi" ? "hi-IN" : "en-IN";
  u.rate = 1;
  lastUtterance = u;
  speechSynthesis.speak(u);
}
if ("speechSynthesis" in window) speechSynthesis.onvoiceschanged = () => {};

// ---------------------------------------------------------------- server
async function send(text) {
  text = text.trim();
  if (!text) return;
  addTurn("me", `<p class="who">${t("you")}</p><p>${esc(text)}</p>`);
  setMic("thinking");
  try {
    const r = await fetch("/api/command", {
      method: "POST", headers: { "content-type": "application/json", "x-bolkhata": "1" },
      body: JSON.stringify({ text, lang }),
    });
    if (!r.ok) throw new Error(r.status);
    const res = await r.json();
    showReply(res);
  } catch {
    addTurn("bot err", `<p>${t("netErr")}</p>`);
  } finally {
    setMic("idle");
    $("#interim").textContent = "";
  }
}

function showReply(res) {
  const acts = document.createElement("div");
  acts.className = "acts";
  if (res.action?.type === "whatsapp") {
    const a = document.createElement("a");
    a.href = res.action.url; a.target = "_blank"; a.rel = "noopener"; a.className = "wa-btn";
    a.textContent = "WhatsApp ➜";
    acts.appendChild(a);
  }
  if (res.intent === "credit" || res.intent === "payment") {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = t("undo");
    b.addEventListener("click", () => send(lang === "hi" ? "गलती हटाओ" : "undo"));
    acts.appendChild(b);
  }
  const bad = ["unknown", "not_found"].includes(res.intent);
  const via = res.understood?.via_ai ? `<p class="ai">${t("understoodVia")}: “${esc(res.understood.via_ai)}”</p>` : "";
  addTurn(`bot${bad ? " err" : ""}`, `<p>${esc(res.reply)}</p>${via}`, acts.children.length ? acts : null);
  render(res.state, res.customer_id);
  say(res.reply);
  if (!bad && navigator.vibrate && navigator.userActivation?.hasBeenActive) navigator.vibrate(25);
  window.dispatchEvent(new CustomEvent("bolkhata:reply", { detail: res }));
}

async function loadState() {
  const r = await fetch("/api/state");
  render(await r.json());
}
let aiOn = false;
function refreshAiChip() { $("#aiChip").textContent = aiOn ? t("aiOn") : t("aiOff"); }
async function loadConfig() {
  try { aiOn = (await (await fetch("/api/config")).json()).llm; } catch { aiOn = false; }
  refreshAiChip();
}

// ---------------------------------------------------------------- speech in
// Brave exposes the API but its speech service always fails, so treat it like a browser without voice.
const SR = navigator.brave ? null : (window.SpeechRecognition || window.webkitSpeechRecognition);
let rec = null, listening = false, finalText = "", micError = false;

function setMic(s) {
  const m = $("#mic");
  m.classList.toggle("listening", s === "listening");
  m.classList.toggle("thinking", s === "thinking");
  $("#micHint").textContent = s === "listening" ? t("listening") : s === "thinking" ? t("thinking") : t("micHint");
}

if (SR) {
  rec = new SR();
  rec.lang = lang === "hi" ? "hi-IN" : "en-IN";
  rec.interimResults = true;
  rec.continuous = false;
  rec.maxAlternatives = 1;
  rec.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) finalText += r[0].transcript; else interim += r[0].transcript;
    }
    $("#interim").textContent = finalText + interim;
  };
  rec.onerror = (e) => {
    if (e.error === "aborted") return;
    micError = true;
    const key = { "not-allowed": "micDenied", "service-not-allowed": "micDenied", "network": "micNetwork",
      "audio-capture": "micNone", "no-speech": "heardNothing" }[e.error] || "micNetwork";
    addTurn("bot err", `<p>${t(key)}</p>`);
    say(t(key));
  };
  rec.onend = () => {
    listening = false;
    setMic("idle");
    const text = finalText.trim() || $("#interim").textContent.trim();
    finalText = "";
    if (text) send(text);
    else if (!micError) addTurn("bot err", `<p>${t("heardNothing")}</p>`);
    micError = false;
  };
} else {
  $("#noMic").hidden = false;
}

function toggleMic() {
  if (!rec) { $("#typeInput").focus(); return; }
  if (listening) { rec.stop(); return; }
  stopSpeaking();
  finalText = "";
  $("#interim").textContent = "";
  micError = false;
  try { rec.start(); listening = true; setMic("listening"); } catch { try { rec.abort(); } catch {} listening = false; setMic("idle"); }
}

$("#mic").addEventListener("click", toggleMic);
document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && document.activeElement === document.body) { e.preventDefault(); toggleMic(); }
});
$("#typeForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const v = $("#typeInput").value;
  $("#typeInput").value = "";
  send(v);
});
document.querySelectorAll(".lang button").forEach((b) => b.addEventListener("click", () => {
  lang = b.dataset.lang; store.set("bk-lang", lang); applyLang();
}));

// ---------------------------------------------------------------- customer sheet
async function openSheet(id) {
  const d = await (await fetch(`/api/customers/${id}`)).json();
  $("#sheetName").textContent = d.name;
  $("#sheetPhone").textContent = d.phone ? `+91 ${d.phone}` : t("noPhone");
  const lbl = d.balance > 0 ? t("due") : d.balance < 0 ? t("advance") : t("settled");
  $("#sheetBal").textContent = `${rs(d.balance)} ${lbl}`;
  $("#sheetBal").style.color = d.balance > 0 ? "var(--due)" : "var(--paid)";
  const wa = $("#sheetWa");
  wa.hidden = !(d.balance > 0);
  const msg = lang === "hi"
    ? `नमस्ते ${d.name} जी, दुकान के खाते में आपके ${rs(d.balance)} बाकी हैं। सुविधा से चुका दीजिए। धन्यवाद! (BolKhata से भेजा गया)`
    : `Hello ${d.name}, a balance of ${rs(d.balance)} is due on your shop account. Please clear it when convenient. Thank you! (sent via BolKhata)`;
  wa.href = `https://wa.me/${d.phone ? "91" + d.phone : ""}?text=${encodeURIComponent(msg)}`;
  const ul = $("#sheetEntries");
  ul.innerHTML = "";
  for (const e of d.entries) {
    const li = document.createElement("li");
    li.innerHTML = `<span><span class="k ${e.kind}">${t(e.kind)}</span>${e.said ? `<span class="said">“${esc(e.said)}”</span>` : ""}</span>
      <span><b>${rs(e.amount)}</b> <span class="muted" style="font-size:13px">${ago(e.created_at)}</span></span>`;
    ul.appendChild(li);
  }
  $("#sheet").showModal();
}
$("#sheetClose").addEventListener("click", () => $("#sheet").close());
$("#sheet").addEventListener("click", (e) => { if (e.target.id === "sheet") $("#sheet").close(); });

// ---------------------------------------------------------------- test hook
// Feeds a sentence through the same path as a recognised utterance, with the
// live-caption effect. Used by automated tests and the recorded demo.
window.bolkhata = {
  async simulate(text, { charMs = 45, speak = false } = {}) {
    speakReplies = speak;
    setMic("listening");
    const el = $("#interim");
    el.textContent = "";
    const words = text.split(" ");
    for (let i = 0; i < words.length; i++) {
      el.textContent = words.slice(0, i + 1).join(" ");
      await new Promise((r) => setTimeout(r, charMs * (words[i].length + 1)));
    }
    await new Promise((r) => setTimeout(r, 250));
    await send(text);
  },
  setLang(l) { lang = l; applyLang(); },
};

applyLang();
loadState();
loadConfig();
