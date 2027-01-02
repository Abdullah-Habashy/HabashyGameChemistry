"use strict";
const $ = (sel, root = document) => root.querySelector(sel);
const app = $("#app");
const state = { me: null, view: "play", chapterId: 0, board: "d", teacherTab: "overview", play: null,
  topics: new Set(), topicList: [], startOpen: false, showNumbers: false, openSections: new Set(),
  mList: [], mChapters: new Set(), mOff: new Set() };

// ---------------------------------------------------------------- helpers
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// Formulas, numbers and units are written left to right inside Arabic text. A run is a stretch of Latin letters, digits,
// small raised or lowered characters and the signs between them. Its edges are then cleaned, so that nothing that belongs
// to the Arabic sentence is pulled into it: a bracket whose partner is outside the run, a comma, a dash after a number.
const STRONG = /[A-Za-z0-9\u00b2\u00b3\u00b9\u2070-\u209c\u0370-\u03ff%\u00b0\u00bd\u02e3]/;
const RUN = /[A-Za-z0-9\u00b2\u00b3\u00b9\u2070-\u209c\u0370-\u03ff%\u00b0\u00bd\u02e3+\-\u2212\u2013=\u2192\u21cc()\[\]\u00d7\u00f7\/\u00b7.,:\u221a<>\u2248\u2261^_ ]+/g;
const count = (str, ch) => str.split(ch).length - 1;
function ltrRuns(text) {
  const runs = [];
  const add = (s, e) => {
    for (let moved = true; moved && s < e;) {
      moved = false;
      const run = text.slice(s, e), first = run[0], last = run[run.length - 1];
      const open = count(run, "(") - count(run, ")"), openSq = count(run, "[") - count(run, "]");
      if (last === ")" ? open < 0 : last === "]" ? openSq < 0 : !STRONG.test(last)) { e--; moved = true; continue; }
      const keep = STRONG.test(first) || first === "\u221a" || (first === "(" && open <= 0) || (first === "[" && openSq <= 0)
        || ("+-\u2212".includes(first) && STRONG.test(run[1] || ""));
      if (!keep) { s++; moved = true; }
    }
    if (s >= e) return;
    // A bracket left without its partner in the middle splits the run there, and stays with the Arabic sentence.
    const stack = [];
    let lone = -1;
    for (let i = s; i < e && lone < 0; i++) {
      if ("([".includes(text[i])) stack.push(i);
      else if (")]".includes(text[i]) && stack.pop() === undefined) lone = i;
    }
    if (lone < 0 && stack.length) lone = stack[0];
    if (lone < 0) runs.push([s, e]); else { add(s, lone); add(lone + 1, e); }
  };
  for (const m of text.matchAll(RUN)) add(m.index, m.index + m[0].length);
  return runs;
}
function fmt(text) {
  text = String(text ?? "");
  let out = "", last = 0;
  for (const [s, e] of ltrRuns(text)) {
    out += esc(text.slice(last, s)) + `<bdi dir="ltr">${esc(text.slice(s, e))}</bdi>`;
    last = e;
  }
  // "A → نواتج": an arrow that leaves a formula for an Arabic word follows the reading direction.
  return (out + esc(text.slice(last))).replace(/(<\/bdi>\s*)\u2192(\s*[\u0600-\u06ff])/g, "$1\u2190$2");
}

// Small line/bar chart drawn from a question's graph data (coordinates are on a 0-10 grid).
let graphSeq = 0;
function graphSvg(g, small) {
  if (!g) return "";
  const hasLegend = (g.lines || []).some((l) => l.l);
  const W = small ? 300 : 560, H = small ? 200 : 300, Lm = small ? 34 : 46;
  const Rm = hasLegend ? (small ? 86 : 120) : (small ? 14 : 20), Tm = 12, Bm = small ? 30 : 44;
  const pw = W - Lm - Rm, ph = H - Tm - Bm, fs = small ? 11 : 13, id = `gah${++graphSeq}`;
  const X = (v) => Lm + v / 10 * pw, Y = (v) => Tm + ph - v / 10 * ph;
  const colors = ["#3de8ff", "#ffb347", "#c6ff3d", "#ff8fb0"];
  const ltr = (t) => esc(t).replace(/[A-Za-z0-9\[(][A-Za-z0-9\u2070-\u209f\u00b2\u00b3\u00b9+\-\u2212()\[\]. ]*/g, (m) => "\u2066" + m + "\u2069");
  let o = `<svg class="graph" viewBox="0 0 ${W} ${H}" role="img" aria-label="رسم بياني: ${esc(g.y || "")} مقابل ${esc(g.x || "")}">
    <defs><marker id="${id}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="currentColor"/></marker></defs>
    <line x1="${Lm}" y1="${Tm + ph}" x2="${Lm + pw + 8}" y2="${Tm + ph}" stroke="currentColor" stroke-width="1.6" marker-end="url(#${id})"/>
    <line x1="${Lm}" y1="${Tm + ph}" x2="${Lm}" y2="${Tm - 4}" stroke="currentColor" stroke-width="1.6" marker-end="url(#${id})"/>
    <text x="${Lm + pw / 2}" y="${H - 4}" font-size="${fs}" text-anchor="middle" fill="currentColor">${ltr(g.x || "")}</text>
    <text x="12" y="${Tm + ph / 2}" font-size="${fs}" text-anchor="middle" fill="currentColor" transform="rotate(-90 12 ${Tm + ph / 2})">${ltr(g.y || "")}</text>`;
  for (const [v, t] of g.xt || []) o += `<text x="${X(v)}" y="${Tm + ph + 14}" font-size="${fs - 1}" text-anchor="middle" fill="currentColor" direction="ltr">${esc(t)}</text>`;
  for (const [v, t] of g.yt || []) o += `<text x="${Lm - 5}" y="${Y(v) + 4}" font-size="${fs - 1}" text-anchor="end" fill="currentColor" direction="ltr">${esc(t)}</text><line x1="${Lm - 3}" x2="${Lm}" y1="${Y(v)}" y2="${Y(v)}" stroke="currentColor"/>`;
  if (g.zero != null) o += `<line x1="${Lm}" x2="${Lm + pw}" y1="${Y(g.zero)}" y2="${Y(g.zero)}" stroke="currentColor" stroke-dasharray="4 3" opacity=".6"/><text x="${Lm - 5}" y="${Y(g.zero) + 4}" font-size="${fs - 1}" text-anchor="end" fill="currentColor">0</text>`;
  for (const [x, v] of g.bars || []) {
    const base = g.zero != null ? g.zero : 0;
    o += `<rect x="${X(x) - pw / 28}" y="${Math.min(Y(v), Y(base))}" width="${pw / 14}" height="${Math.abs(Y(v) - Y(base))}" fill="${colors[0]}" opacity=".8"/>`;
  }
  (g.lines || []).forEach((l, i) => {
    const col = colors[(l.c || 0) % 4], P = l.p.map(([x, y]) => [X(x), Y(y)]);
    let d;
    if (l.s && P.length > 2) {  // smooth curve through the points
      d = `M${P[0]}`;
      for (let k = 0; k < P.length - 1; k++) {
        const p0 = P[k - 1] || P[k], p1 = P[k], p2 = P[k + 1], p3 = P[k + 2] || p2;
        d += ` C${p1[0] + (p2[0] - p0[0]) / 6},${p1[1] + (p2[1] - p0[1]) / 6} ${p2[0] - (p3[0] - p1[0]) / 6},${p2[1] - (p3[1] - p1[1]) / 6} ${p2[0]},${p2[1]}`;
      }
    } else d = "M" + P.map((p) => p.join(",")).join(" L");
    o += `<path d="${d}" fill="none" stroke="${col}" stroke-width="${small ? 2.4 : 2.8}" ${l.d ? 'stroke-dasharray="7 5"' : ""} stroke-linecap="round"/>`;
    if (l.dots) for (const p of P) o += `<circle cx="${p[0]}" cy="${p[1]}" r="${small ? 3 : 4}" fill="${col}"/>`;
    if (l.l) {
      const ly = Tm + 10 + i * (fs + 8), lx = Lm + pw + 16;
      o += `<line x1="${lx}" x2="${lx + 18}" y1="${ly}" y2="${ly}" stroke="${col}" stroke-width="3" ${l.d ? 'stroke-dasharray="5 3"' : ""}/><text x="${lx + 22}" y="${ly + 4}" font-size="${fs}" fill="${col}" font-weight="700" text-anchor="start" direction="ltr">${ltr(l.l)}</text>`;
    }
  });
  for (const [x, y, t] of g.ann || []) o += `<text x="${X(x)}" y="${Y(y)}" font-size="${fs + 2}" text-anchor="middle" fill="currentColor" font-weight="700">${ltr(t)}</text>`;
  return o + "</svg>";
}
const qGraph = (g) => (g ? `<div class="q-graph">${graphSvg(g)}</div>` : "");
// An option is its drawing when the question has one drawing per option, otherwise its text.
const optBody = (text, g) => (g ? `<span class="opt-graph">${graphSvg(g, true)}</span>` : fmt(text));
const eqLines = (list) => (list || []).map((e) => `<div class="eq" dir="ltr">${esc(e)}</div>`).join("");
const num = (n) => Number(n).toLocaleString("ar-EG");

// Inside the platform's locked lesson frame the browser refuses localStorage and cookies. There the few things
// this device would remember live in memory and on the server, and a token in a header stands in for the cookie.
const store = (() => {
  try { localStorage.getItem("hg_sound"); return localStorage; } catch (e) { /* locked frame */ }
  const map = new Map();
  const send = (key, value) => { if (state.me && key !== "hg_dev") api("/api/keep", { key, value }).catch(fail); };
  return { locked: true, getItem: (k) => (map.has(k) ? map.get(k) : null), fill: (all) => Object.entries(all).forEach(([k, v]) => map.set(k, v)),
    setItem: (k, v) => { map.set(k, String(v)); send(k, String(v)); }, removeItem: (k) => { map.delete(k); send(k, null); } };
})();
let bearer = "";

async function api(path, body) {
  const signed = bearer ? { Authorization: "Bearer " + bearer } : {};
  let res;
  try {
    res = await fetch(path, body === undefined ? { headers: signed } : {
      method: "POST", headers: { "Content-Type": "application/json", ...signed }, body: JSON.stringify(body),
    });
  } catch (e) {
    throw Object.assign(new Error(`تعذّر الاتصال بالسيرفر (${location.host}). اتأكد إن الإنترنت شغال وحاول تاني.`), { offline: true });
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (res.status === 401 && state.me) { const from = state.me.platform; state.me = null; from ? showReopen() : showAuth(); }
  if (!res.ok) {
    throw new Error((data && data.detail) || `السيرفر رجّع خطأ رقم ${res.status} عند طلب ${path}. بلّغ المدرس بالرقم ده.`);
  }
  return data;
}

// A message stays as long as its words take to read, then fades away by itself.
function toast(text, kind = "", ms = 0) {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.textContent = text;
  $("#toasts").append(el);
  const stay = ms || Math.max(2600, 1200 + 380 * String(text).trim().split(/\s+/).length);
  setTimeout(() => el.classList.add("out"), stay);
  setTimeout(() => el.remove(), stay + 700);
}
const fail = (e) => toast(e.message, "bad");

// ---------------------------------------------------------------- sound
let audioCtx = null;
let soundOn = store.getItem("hg_sound") !== "off";
function drawSoundButton() { const b = $("#sound-btn"); if (b) { b.innerHTML = `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 10v4h3l4 4V6L7 10z"/>${soundOn ? '<path d="M15 9a4 4 0 0 1 0 6"/><path d="M17.5 6.5a8 8 0 0 1 0 11"/>' : '<path d="M15 9.5l5 5"/><path d="M20 9.5l-5 5"/>'}</svg>`; b.title = soundOn ? "إيقاف الصوت" : "تشغيل الصوت"; } }
// Browsers only allow sound after a tap, so the audio context is prepared inside the tap itself.
function unlockSound() {
  if (!soundOn) return;
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") audioCtx.resume();
  } catch (e) { audioCtx = null; }
}
// Recorded sounds (web/sfx): the engine, the launch, the horn, the gear shift and the quiet crowd behind a run.
const SFX = {};
function sfx(name, vol = 0.5, rate = 1) {
  if (!soundOn) return;
  try {
    const a = SFX[name] || (SFX[name] = new Audio(`/static/sfx/${name}.mp3`));
    a.pause(); a.currentTime = 0; a.volume = vol; a.preservesPitch = false; a.playbackRate = rate; a.play().catch(() => {});
  } catch (e) { /* a missing or blocked sound never stops the run */ }
}
// The sounds of a run are fetched before the first answer, so the first ding does not wait for a download.
function warmSounds() {
  if (!soundOn) return;
  for (const name of ["ding", "honk", "shift", "tick", "brake", "window"]) {
    if (!SFX[name]) { try { SFX[name] = Object.assign(new Audio(`/static/sfx/${name}.mp3`), { preload: "auto" }); SFX[name].load(); } catch (e) { /* no sound */ } }
  }
}
const CROWD_VOL = 0.09;
let crowd = null, crowdFade = null;
// The crowd's level slides to its target instead of jumping.
function fadeCrowd(to, ms, then) {
  clearInterval(crowdFade);
  if (!crowd) return then && then();
  const from = crowd.volume, t0 = Date.now();
  crowdFade = setInterval(() => {
    const k = Math.min(1, (Date.now() - t0) / ms);
    crowd.volume = from + (to - from) * k;
    if (k >= 1) { clearInterval(crowdFade); then && then(); }
  }, 40);
}
const windowLabel = () => (soundOn ? "ارفع الإزاز" : "نزّل الإزاز");
// Muting while solving: a small square shows the car window going up with its motor's sound, and the noise
// outside fades with it. Taps on the button wait until the glass has stopped. GLASS_MS matches glass-up in style.css.
const GLASS_MS = 1200;
let glassMoving = false;
function windowSound() {
  if (glassMoving) return;
  glassMoving = true;
  const closing = soundOn;
  document.querySelectorAll(".glass-box").forEach((b) => b.remove());
  const box = document.createElement("div");
  box.className = "glass-box " + (closing ? "up" : "down");
  box.innerHTML = `<svg viewBox="0 0 120 84" aria-hidden="true"><defs><clipPath id="door-win"><path d="M12 74 30 18q3-8 12-8h56q10 0 10 10v54z"/></clipPath>
    <linearGradient id="door-glass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#bff4ff" stop-opacity=".85"/><stop offset=".5" stop-color="#3de8ff" stop-opacity=".4"/><stop offset="1" stop-color="#bff4ff" stop-opacity=".7"/></linearGradient></defs>
    <g clip-path="url(#door-win)"><rect width="120" height="84" fill="#070b1d"/><g class="waves" fill="none" stroke="#ffb347" stroke-width="3" stroke-linecap="round"><path d="M50 36a10 10 0 0 1 0 14"/><path d="M60 29a20 20 0 0 1 0 28"/><path d="M70 22a30 30 0 0 1 0 42"/></g>
    <rect class="pane" width="120" height="84" fill="url(#door-glass)"/></g>
    <path d="M12 74 30 18q3-8 12-8h56q10 0 10 10v54z" fill="none" stroke="#dfe5ff" stroke-width="3.5" stroke-linejoin="round"/></svg><b>${closing ? "بنرفع الإزاز…" : "بننزّل الإزاز…"}</b>`;
  document.body.append(box);
  store.setItem("hg_sound", closing ? "off" : "on");
  if (closing) fadeCrowd(0, GLASS_MS);
  else { soundOn = true; unlockSound(); warmSounds(); if (crowd) crowd.volume = 0; ambience(Boolean(state.play)); fadeCrowd(CROWD_VOL, GLASS_MS); }
  sfx("window", 0.4);
  setTimeout(() => {
    glassMoving = false;
    if (closing) { soundOn = false; ambience(false); }
    drawSoundButton();
    const b = $("#window-btn"); if (b) b.textContent = windowLabel();
    box.querySelector("b").textContent = closing ? "الصوت اتكتم" : "الصوت رجع";
  }, GLASS_MS);
  setTimeout(() => box.classList.add("out"), GLASS_MS + 900);
  setTimeout(() => box.remove(), GLASS_MS + 1300);
}
function ambience(on) {
  if (on && soundOn) {
    crowd = crowd || Object.assign(new Audio("/static/sfx/crowd.mp3"), { loop: true, volume: CROWD_VOL });
    if (crowd.paused) crowd.play().catch(() => {});
  } else if (crowd) crowd.pause();
}
// The crowd stops when the page is hidden (screen locked, another tab) and comes back with it.
document.addEventListener("visibilitychange", () => ambience(!document.hidden && Boolean(state.play)));
// Every other sound is made here from plain tones, so there are no audio files to load.
function tone(freq, at, dur, { type = "triangle", vol = 0.2, to = 0 } = {}) {
  if (!soundOn || !audioCtx) return;
  const t = audioCtx.currentTime + 0.02 + at, osc = audioCtx.createOscillator(), gain = audioCtx.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t);
  if (to) osc.frequency.exponentialRampToValueAtTime(to, t + dur);
  gain.gain.setValueAtTime(0.0001, t);
  gain.gain.exponentialRampToValueAtTime(vol, t + 0.02);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  osc.connect(gain).connect(audioCtx.destination);
  osc.start(t); osc.stop(t + dur + 0.05);
}
// A right answer: a rising run of notes, a semitone higher for every right answer in a row.
function playChime(combo = 1) {
  // A soft dashboard "ding"; it climbs a semitone with each right answer in a row, up to seven.
  sfx("ding", 0.3, Math.pow(2, Math.min(Math.max(combo, 1) - 1, 7) / 12));
}
// A wrong answer or time running out: a short low braking sound.
const playBrake = () => sfx("brake", 0.1);
const playTick = () => sfx("tick", 0.25);
const playLamp = () => sfx("beep", 0.28);
const playGo = () => sfx("beep", 0.32, 1.5);
// A title or a badge: the finish-flag fanfare.
function playFanfare(at = 0) { setTimeout(() => sfx("cheer", 0.3), at * 1000); }
// Winning a car: a full card with its photo instead of a passing line.
function celebrateCar(days) {
  const c = CARS.find((x) => x[0] === days);
  if (!c) return false;
  holdAuto();
  modal(`<div class="win-car"><span class="hero-kicker">عربية جديدة في الجراج</span>
    <img src="/static/img/${c[2]}.jpg" alt=""><h2>مبروك! كسبت ${c[1]}</h2>
    <p class="muted">${num(days)} ${days > 10 ? "يوم متتالي" : "أيام متتالية"} من غير ما تفوّت يوم</p>
    <button class="btn big block" data-action="closeModal">يلا نكمّل</button></div>`);
  return true;
}

function modal(html) { const m = $("#modal"); m.innerHTML = `<div class="box">${html}</div>`; m.hidden = false; syncHistory(); }
function closeModal() { $("#modal").hidden = true; $("#modal").innerHTML = ""; }
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

function chapterOptions(selected, allLabel = "كل الأبواب") {
  return `<option value="0">${allLabel}</option>` + state.me.chapters.map((c) =>
    `<option value="${c.id}" ${c.id === Number(selected) ? "selected" : ""}>${esc(c.name)}</option>`).join("");
}

// ---------------------------------------------------------------- shell
// One set of racing line icons, drawn in the text colour; ic("flags") gives the <svg> for one.
const FLAG = '<path d="M5 21V4"/><path d="M5 4h13l-2.5 4L18 12H5"/>';
const GAUGE = '<path d="M4.2 17a9 9 0 1 1 15.6 0"/><path d="M12 14l4-5"/><circle cx="12" cy="14" r="1.5"/><path d="M7 20h10"/>';
const WRENCH = '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>';
const PODIUM = '<path d="M9 21V9h6v12"/><path d="M9 14H3v7h18V11h-6"/><path d="M12 3v3"/>';
const ICONS = {
  flags: FLAG, speedometer: GAUGE, piston: GAUGE, pitstop: WRENCH, wrench: WRENCH, podium: PODIUM,
  wheel: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.2"/><path d="M3.4 10.5h6.5"/><path d="M14.1 10.5h6.5"/><path d="M12 14.2V21"/>',
  helmet: '<path d="M3 13a9 9 0 0 1 18 0v3a2 2 0 0 1-2 2H8a5 5 0 0 1-5-5z"/><path d="M21 11.5h-7a2 2 0 0 0 0 4h7"/>',
  trophy: '<path d="M8 4h8v5a4 4 0 0 1-8 0z"/><path d="M8 6H5a3 3 0 0 0 3 4"/><path d="M16 6h3a3 3 0 0 1-3 4"/><path d="M12 13v4"/><path d="M8.5 20h7"/>',
  laurel: '<path d="M7.5 20.5A8.5 8.5 0 0 1 5 6"/><path d="M16.5 20.5A8.5 8.5 0 0 0 19 6"/><path d="M4.6 10.5L2.3 9.6"/><path d="M4.4 14.5l-2.4.6"/><path d="M19.4 10.5l2.3-.9"/><path d="M19.6 14.5l2.4.6"/><path d="M12 7.5l1.3 2.6 2.9.4-2.1 2 .5 2.9-2.6-1.4-2.6 1.4.5-2.9-2.1-2 2.9-.4z"/>',
  finish: '<path d="M5 21V4"/><path d="M5 4h14v9H5"/><path d="M12 4v9"/><path d="M5 8.5h14"/>',
  "pin-flag": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/>',
  cone: '<path d="M12 4l5.5 14h-11z"/><path d="M4 21h16"/><path d="M9.6 11h4.8"/>',
  grandstand: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20h4"/>',
  lights: '<circle cx="12" cy="13" r="7"/><path d="M12 13V9"/><path d="M10 3h4"/>',
  medal: '<circle cx="12" cy="14" r="5"/><path d="M9 3l3 6 3-6"/>',
  power: '<path d="M12 4v8"/><path d="M7.5 7a7 7 0 1 0 9 0"/>',
  track: '<circle cx="6" cy="18" r="2"/><circle cx="18" cy="6" r="2"/><path d="M8 18h6a3 3 0 0 0 0-6h-4a3 3 0 0 1 0-6h6"/>',
  // One circuit outline per chapter, so each chapter has a track of its own.
  track1: '<rect x="3" y="7" width="18" height="10" rx="5"/><path d="M12 5.5v3"/>',
  track2: '<path d="M5 6h9a5 5 0 0 1 0 10h-2v2a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2z"/><path d="M9 4.5v3"/>',
  track3: '<path d="M4 8a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v2a3 3 0 0 1-3 3h-3l-2 3h5a2 2 0 0 1 0 4H7a3 3 0 0 1-3-3z"/><path d="M12 3.5v3"/>',
  track4: '<path d="M4 18L9 5a2 2 0 0 1 3.6-.3L20 16a2 2 0 0 1-1.7 3H5.5A1.5 1.5 0 0 1 4 18z"/><path d="M12 17.5v3"/>',
  clipboard: '<rect x="6" y="5" width="12" height="16" rx="2"/><path d="M9 5V3h6v2"/><path d="M9 11h6"/><path d="M9 15h4"/>',
// Each chapter has its own sign and colour: a periodic-table cell, a titration, the two-way arrows, a battery.
  chem1: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M7.5 17.5v-9h4.3"/><path d="M7.5 13h3.4"/><path d="M13 14.9h4.4a2.25 2.25 0 1 0-.7 1.8"/>',
  chem2: '<path d="M12 2.5v6"/><path d="M10.3 5h3.4"/><path d="M12 10.3v.4"/><path d="M10.2 12.8h3.6"/><path d="M10.6 12.8v2.4l-4 5.4a.8.8 0 0 0 .65 1.3h9.5a.8.8 0 0 0 .65-1.3l-4-5.4v-2.4"/><path d="M8.5 18.6h7"/>',
  chem3: '<path d="M4 9h15.5"/><path d="M15.5 5l4 4"/><path d="M20 15H4.5"/><path d="M8.5 19l-4-4"/>',
  chem4: '<rect x="2.5" y="7" width="16.5" height="10" rx="2"/><path d="M21.5 10.5v3"/><path d="M11.8 9l-2.6 3.3h3.2L9.8 15.6"/>',
};
const chapterNo = (id) => (Math.max(0, state.me.chapters.findIndex((c) => c.id === id)) % 4) + 1;
const chapterTrack = (id) => "chem" + chapterNo(id);
const ic = (name, cls = "") => `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || FLAG}</svg>`;
const pageHead = (icon, title, sub = "") => `<div class="page-head">${ic(icon, "lg")}<div><h2>${title}</h2>${sub ? `<p class="muted">${sub}</p>` : ""}</div></div>`;
// Streak badges are cars, cheapest first: days in a row, name, photo.
const CARS = [[3, "BMW M4", "car-m4"], [7, "نيسان GT-R", "car-gtr"], [14, "بورش 911", "car-911"], [30, "فيراري", "car-ferrari"]];
// Cups for right answers in a row.
const COMBOS = [[5, "انطلاقة قوية"], [10, "لفة مثالية"], [25, "أسرع لفة"], [50, "بطل الحلبة"]];
// The car a student has reached, shown beside the name on the boards.
const carTag = (days) => { const c = CARS.find((x) => x[0] === days); return c ? ` <img class="row-car" src="/static/img/${c[2]}.jpg" alt="${c[1]}" title="${c[1]}">` : ""; };
const STUDENT_NAV = [["play", "wheel", "حل"], ["mistakes", "pitstop", "أخطائي"], ["plan", "flags", "الإنجاز"], ["boards", "podium", "الشرف"], ["home", "helmet", "بياناتي"]];
const TEACHER_NAV = [["teacher", "clipboard", "التقرير"], ["boards", "podium", "الشرف"]];

function drawShell() {
  // While solving, the header steps aside: only the question stays on screen.
  $("#topbar").hidden = Boolean(state.play);
  // Each tab has its own faded photo behind it; while solving there is none, so nothing pulls the eye from the question.
  document.body.dataset.scene = state.play ? "" : state.view;
  // Solving one chapter puts that chapter's photo and colour behind the questions.
  document.body.dataset.ch = state.play && state.play.chapterId ? chapterNo(state.play.chapterId) : "";
  ambience(Boolean(state.play));
  $("#to-platform").hidden = window.top !== window;
  $('[data-action="logout"]').hidden = state.me.platform;   // the lesson is their only way back in
  const rank = $("#top-rank"), today = state.me.role === "student" && state.me.rank_today.rank;
  rank.hidden = !today;
  if (today) rank.innerHTML = `<b>${num(today)}</b>النهاردة`;
  const nav = $("#nav");
  nav.hidden = false;
  const items = state.me.role === "teacher" ? TEACHER_NAV : STUDENT_NAV;
  nav.innerHTML = items.map(([v, ico, label]) =>
    `<button data-go="${v}" class="${state.view === v ? "on" : ""}"><span class="ico">${ic(ico)}</span>${label}</button>`).join("");
  drawSoundButton();
  const bell = $("#bell-count");
  bell.hidden = !state.me.unread;
  bell.textContent = state.me.unread;
}

// The platform's logo in the header leads back to it. A page the platform's lesson opened is locked: the platform cannot
// run in it, so it is closed and the platform's own page is there behind it. Inside the lesson frame the platform is
// already around the game, so the logo is hidden.
const PLATFORM_HOME = "https://abdullah-habashy.com/";
async function toPlatform() {
  await Promise.race([saving, wait(2500)]);   // the last answer is saved before leaving
  if (!store.locked) { location.href = PLATFORM_HOME; return; }
  window.close();
  setTimeout(() => toast("المتصفح رفض يقفل الصفحة. اقفلها إنت، وهتلاقي المنصة مفتوحة وراها.", "bad"), 600);
}

// The phone's back button takes one step back inside the app before it leaves the site:
// it closes the open box, then leaves the question, then returns to the first page.
// Every step forward adds a history entry numbered n; `hist` is the entry we stand on.
let hist = (history.state && history.state.n) || 0;
const rootView = () => (state.me.role === "teacher" ? "teacher" : "play");
function backDepth() {
  if (!state.me) return 0;
  return ($("#modal").hidden ? 0 : 1) + (state.play ? 1 : 0) + (state.view !== rootView() ? 1 : 0);
}
function syncHistory() { while (hist < backDepth()) history.pushState({ n: ++hist }, ""); }
window.addEventListener("popstate", (e) => {
  const n = (e.state && e.state.n) || 0;
  if (n > hist) { hist = n; return; }   // the forward button: nothing to redo
  hist = n;
  if (!backDepth()) return history.go(-(n + 1));   // nothing left to step back from: leave the site
  if (!$("#modal").hidden) closeModal();
  else if (state.play) go(state.play.source === "mistakes" ? "mistakes" : "play");
  else go(rootView());
  syncHistory();
});

// The student's numbers are read after the last answers have been saved (or after a short wait on a bad network).
async function refreshMe() { await Promise.race([saving, wait(2500)]); state.me = await api("/api/me"); state.signup = state.me.signup; }

async function go(view) {
  stopPlayTimers();
  state.play = null;
  state.view = view;
  syncHistory();
  window.scrollTo(0, 0);
  try {
    if (view !== "play-run") await refreshMe();
    drawShell(); drawDevBar();
    if (needsBatch()) return viewBatch();
    if (state.me.ask_experience) return viewRate();
    await VIEWS[view]();
  } catch (e) { if (state.me) { app.innerHTML = `<div class="error">${esc(e.message)}</div>`; } }
}

document.addEventListener("click", (e) => {
  const goEl = e.target.closest("[data-go]");
  if (goEl) {
    if (goEl.dataset.chapter !== undefined) { state.chapterId = Number(goEl.dataset.chapter); state.topics.clear(); }
    return go(goEl.dataset.go);
  }
  const act = e.target.closest("[data-action]");
  if (act && ACTIONS[act.dataset.action]) ACTIONS[act.dataset.action](act);
});

// ---------------------------------------------------------------- developer link
// Opening the app with #dev=KEY keeps the key on this device and shows a bar for trying things
// on this account only: pretend it is another day, or choose the batch again.
const DEV_STORE = "hg_dev";
(() => {
  const m = location.hash.match(/^#dev=(.+)$/);
  if (m) { store.setItem(DEV_STORE, decodeURIComponent(m[1])); history.replaceState(null, "", location.pathname); }
})();
const devKey = () => store.getItem(DEV_STORE) || "";
function drawDevBar() {
  let bar = $("#dev-bar");
  if (!devKey() || !state.me) { if (bar) bar.remove(); return; }
  if (!bar) { bar = document.createElement("div"); bar.id = "dev-bar"; app.before(bar); }
  const t = state.me.dev_today;
  bar.innerHTML = `<b>وضع المطوّر</b><span class="grow">${t ? "النهارده عندك: " + esc(t) : "التاريخ الحقيقي"} · على حسابك بس</span>
    <input type="date" id="dev-date" value="${esc(t)}"><button class="btn small" data-action="devDate">اعتبره النهارده</button>
    ${t ? `<button class="btn small ghost" data-action="devReal">التاريخ الحقيقي</button>` : ""}
    <button class="btn small ghost" data-action="devBatch">اختار الدفعة من جديد</button>
    ${state.me.fuel ? `<button class="btn small ghost" data-action="devFuelShow">ورّيني جملة البنزين</button>` : ""}
    ${state.me.role === "teacher" ? "" : `<button class="btn small ghost" data-action="devRate">ورّيني شاشة التقييم</button><button class="btn small ghost" data-action="devRank">ورّيني احتفال الألقاب</button>`}
    <button class="link" data-action="devOff">اقفل الوضع</button>`;
}
async function devCall(body) {
  try { await api("/api/dev", { key: devKey(), ...body }); await go(rootView()); } catch (e) { fail(e); }
}

// ---------------------------------------------------------------- reserve fuel: the student's own lines
// Up to three lines the student writes about why they study. They come back as a quiet card at three
// moments: the day's first visit to the play page, a run of wrong answers, and pressing pause.
const oneLine = (s) => String(s || "").trim().replace(/\s+/g, " ");
// The editor of these lines, opened from "بياناتي" only: entering the app shows one screen, the daily rating.
function viewFuel() {
  const f = state.me.fuel;
  if (!state.fuelDraft) state.fuelDraft = [...f.phrases];
  const d = state.fuelDraft, full = d.length >= f.max;
  app.innerHTML = `<div class="card fuel-edit"><h2>حط شوية بنزين احتياطي في الشنطة</h2>
    <p class="muted">اكتب لنفسك جملة تفكّرك إنت بتذاكر ليه.</p>
    <div class="picks">${f.presets.map((t) => pick("fuelPreset", t, esc(t), d.includes(t), full && !d.includes(t) ? "disabled" : "")).join("")}</div>
    <div class="row"><input type="text" id="fuel-text" class="grow" maxlength="${f.chars}" placeholder="جملتك، وممكن تبقى آية" autocomplete="off" ${full ? "disabled" : ""}>
      <button class="btn small" data-action="fuelAdd" ${full ? "disabled" : ""}>زوّد</button></div>
    <p class="note">الجملة دي ليك، والدكتور بس اللي ممكن يشوفها.</p>
    ${d.map((t, i) => `<div class="fuel-line"><span class="grow">«${esc(t)}»</span><button class="link" data-action="fuelDrop" data-i="${i}" title="امسح الجملة">✕</button></div>`).join("")}
    <p class="muted">${num(d.length)} من ${num(f.max)} جمل · كل جملة لحد ${num(f.chars)} حرف</p>
    <button class="btn big block" data-action="fuelSave" id="fuel-save">حفظ</button>
    <button class="link fuel-later" data-action="fuelCancel">إلغاء</button></div>`;
}
function fuelHome() {
  const f = state.me.fuel;
  if (!f) return "";
  return `<div class="card"><div class="row"><h3 class="grow">${ic("pitstop")}البنزين الاحتياطي</h3><button class="btn small ghost" data-action="fuelEdit">${f.phrases.length ? "عدّل" : "اكتب جملة"}</button></div>
    ${f.phrases.length ? f.phrases.map((t) => `<p class="fuel-say">«${esc(t)}»</p>`).join("") : `<p class="muted">لسه ما كتبتش جملة تفكّرك إنت بتذاكر ليه.</p>`}
    <p class="note">الجمل دي ليك، والدكتور بس اللي ممكن يشوفها.</p></div>`;
}
// The student's number. A platform student types it (the platform sends only the name); in an account made here it is the sign-in number.
function phoneLine() {
  const me = state.me;
  if (me.role !== "student") return "";
  const shown = me.phone ? `<bdi dir="ltr">${esc(me.phone)}</bdi>` : "";
  if (!me.platform) return `<p class="my-phone"><span class="muted">موبايلك</span>${shown}</p>`;
  if (me.phone && !state.phoneEdit) return `<p class="my-phone"><span class="muted">موبايلك</span>${shown}<button class="link" data-action="phoneEdit">عدّل</button></p>`;
  return `<form class="my-phone" id="phone-form"><input type="tel" name="phone" class="grow" inputmode="numeric" autocomplete="tel" dir="ltr" placeholder="رقم موبايلك" aria-label="رقم موبايلك" value="${esc(me.phone)}">
    <button class="btn small">حفظ</button><small class="muted">الدكتور بس اللي بيشوف رقمك.</small></form>`;
}
document.addEventListener("submit", async (e) => {
  if (e.target.id !== "phone-form") return;
  e.preventDefault();
  try {
    state.me.phone = (await api("/api/phone", { phone: e.target.phone.value })).phone;
    state.phoneEdit = false;
    toast("اتحفظ رقمك.", "ok");
    await viewHome();
  } catch (err) { fail(err); }
});
// The card itself: the line in quotes, no sound, gone with one tap. `then` runs after it closes, or at once when there is no line.
function fuelPop(text, then) {
  const el = document.createElement("div");
  el.id = "fuel-pop";
  el.innerHTML = `<div class="fuel-card"><p>«${esc(text)}»</p><small>إنت اللي كاتبها</small></div>`;
  el.onclick = () => { el.remove(); if (then) then(); };
  document.body.append(el);
}
function showFuel(moment, then) {
  const f = state.me && state.me.fuel;
  if (!f || !f.phrases.length || $("#fuel-pop")) { if (then) then(); return; }
  api("/api/fuel/show", { moment }).then((r) => { if (r.text) fuelPop(r.text, then); else if (then) then(); }).catch(() => { if (then) then(); });
}
const fuelSay = (list) => (list || []).map((t) => `<small class="fuel-say">«${esc(t)}»</small>`).join("");

// ---------------------------------------------------------------- the camp: batch choice and the 30-day plan
const LOCK_IC = `<svg class="ic sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>`;
const needsBatch = () => Boolean(state.me && state.me.camp && !state.me.camp.batch);
// Asked once, before anything else: the batch decides which topics are open each day.
function viewBatch() {
  const camp = state.me.camp || state.plan;
  app.innerHTML = `<div class="card batch-card"><h2>${ic("flags")}أنت في دفعة إيه؟</h2>
    <p class="muted">دفعتك بتحدد جدولك: كل يوم بتتفتح لك جزئيات اليوم، واللي قبلها بيفضل مفتوح.</p>
    <div class="picks batches">${camp.batches.map((b) => b.closed
      ? pick("pickBatch", b.id, `<b>${esc(b.label)}</b><small>${LOCK_IC}بدأت قبل كده: للحسابات المسجلة بس</small>`, false, "disabled", "shut")
      : pick("pickBatch", b.id, `<b>${esc(b.label)}</b><small>${esc(b.range)}</small>`, b.id === state.batchPick)).join("")}</div>
    ${state.signup && camp.batches.some((b) => b.closed) ? `<p class="note">دفعتك من اللي بدأوا؟ <button class="link" data-action="authTab" data-tab="register">اعمل حساب برقم موبايلك</button> وبعدها اخترها.</p>` : ""}
    <button class="btn big block" data-action="confirmBatch" ${state.batchPick ? "" : "disabled"}>تأكيد الدفعة</button>
    <p class="note">الاختيار مرة واحدة. لو اخترت غلط، تغيير الدفعة من المدرس بس.</p></div>`;
}
// One line on the play page: which day of the plan today is, and what it asks for.
function campLine() {
  const camp = state.me.camp;
  if (!camp || !camp.batch) return "";
  if (!camp.day) return `<div class="card camp-line"><b>${esc(camp.label)}</b><p class="muted">دفعتك تبدأ يوم ${esc(camp.starts)}. أول جزئية هتتفتح لك يومها.</p></div>`;
  const d = camp.days[camp.day - 1];
  const head = camp.today ? `اليوم ${num(d.n)} من ${num(camp.days.length)}` : `أجازة النهاردة · آخر يوم: ${num(d.n)} من ${num(camp.days.length)}`;
  const state_ = d.review ? "" : d.finished ? " ✅" : ` · ${num(d.done)} من ${num(d.total)}`;
  return `<div class="card camp-line"><div class="row"><b class="grow">${esc(camp.label)} · ${head}</b><button class="link" data-go="plan">الجدول كله</button></div>
    <p>${fmt(d.task)}<span class="muted">${state_}</span></p></div>`;
}
// The achievement tab: the days of the plan, each with two ticks. The lesson is ticked by hand; the solving ticks itself
// once every question of the day has been answered, and its button leads to those questions until then.
async function viewPlan() {
  state.plan = await api("/api/plan");
  drawPlan();
  const fresh = state.plan.batch && state.plan.days.filter((d) => d.fresh).pop();
  if (fresh) return cheer(fresh, "solve");
  const now = app.querySelector(".camp-day.now");
  if (now && state.plan.day > 4) now.scrollIntoView({ block: "center" });
}
function drawPlan() {
  const plan = state.plan;
  if (!plan.batch) return viewBatch();
  const days = plan.days;
  const cell = (d, kind, on, label, more = "") => `<button class="tick ${on ? "on" : ""}" data-action="planTick" data-v="${d.n}" data-kind="${kind}"
    aria-pressed="${on}" aria-label="${label} يوم ${num(d.n)}"><i>${on ? "✓" : ""}</i>${label}${on || !more ? "" : ` <small>${more}</small>`}</button>`;
  app.innerHTML = pageHead("flags", "الإنجاز") + `<div class="card">
    ${plan.day ? "" : `<b>دفعتك تبدأ يوم ${esc(plan.starts)}</b>`}
    <p class="muted">دوس «الشرح» لما تخلص الفيديو. «الحل» بينوّر لوحده لما تجاوب كل أسئلة اليوم.</p>
    <div class="camp-days">${days.map((d) => `<div class="camp-day plan-day ${d.open ? "" : "closed"} ${d.today ? "now" : ""} ${d.watched && d.solved ? "fin" : ""}"><span class="camp-n">${num(d.n)}</span>
      <div class="grow"><span class="plan-date">${esc(d.date)}${d.today ? " · النهاردة" : ""}</span><b>${fmt(d.task)}</b></div>
      <div class="ticks">${cell(d, "watch", d.watched, "الشرح")}${cell(d, "solve", d.solved, "الحل", d.review || !d.done ? "" : num(Math.min(99, Math.floor(100 * d.done / d.total))) + "٪")}</div></div>`).join("")}</div></div>`;
}
// Confetti, with light rays behind it, thrown from one point of the screen.
function burst(x, y, pieces = 44, rays = true, ms = 2400) {
  const fx = document.createElement("div");
  fx.className = "cheer";
  fx.style.left = x + "px"; fx.style.top = y + "px";
  const colors = ["#c6ff3d", "#ffd84a", "#38e8ff", "#ff5c8a", "#fff"];
  fx.innerHTML = (rays ? `<i class="rays"></i>` : "") + Array.from({ length: pieces }, (_, i) => {
    const a = Math.random() * Math.PI * 2, far = 90 + Math.random() * 190;
    return `<b style="--x:${Math.round(Math.cos(a) * far)}px;--y:${Math.round(Math.sin(a) * far - 70)}px;--r:${Math.round(Math.random() * 900 - 450)}deg;background:${colors[i % 5]};animation-delay:${Math.round(Math.random() * 180)}ms"></b>`;
  }).join("");
  document.body.append(fx);
  setTimeout(() => fx.remove(), ms);
  return fx;
}
// A tick that has just turned green: light rays and confetti from the button, with the crowd's cheer.
function cheer(d, kind) {
  const btn = app.querySelector(`.tick[data-v="${d.n}"][data-kind="${kind}"]`);
  if (!btn) return;
  const box = btn.getBoundingClientRect();
  if (box.top < 90 || box.bottom > innerHeight - 90) btn.scrollIntoView({ block: "center", behavior: "instant" });
  btn.classList.add("lit");
  const at = btn.getBoundingClientRect();
  burst(at.left + at.width / 2, at.top + at.height / 2);
  setTimeout(() => btn.classList.remove("lit"), 2400);
  playFanfare();
  toast(d.watched && d.solved ? `برافو! يوم ${num(d.n)} خلص شرح وحل.` : kind === "watch" ? `برافو! خلصت شرح يوم ${num(d.n)}.` : `برافو! خلصت حل يوم ${num(d.n)}.`, "ok");
}
async function planTick(el) {
  const d = state.plan.days.find((x) => x.n === Number(el.dataset.v)), kind = el.dataset.kind;
  const jump = kind === "solve" && !d.review;
  if (!d.open && !(jump && !state.me.camp)) return toast(`اليوم ده لسه ما جاش: ميعاده ${d.date}.`, "bad");
  if (jump) {
    if (d.solved) return toast("خلصت كل أسئلة اليوم ده.");
    // Straight to this day's questions, already picked.
    state.chapterId = d.topics[0][0];
    state.topics = new Set(d.topics.map(([c, lesson]) => topicKey(c, lesson)));
    return go("play");
  }
  const key = kind === "watch" ? "watched" : "solved", on = !d[key];
  d[key] = on; drawPlan();
  if (on) { unlockSound(); cheer(d, kind); }
  try { await api("/api/plan/mark", { day: d.n, kind, on }); } catch (e) { d[key] = !on; if (state.view === "plan") drawPlan(); fail(e); }
}

// ---------------------------------------------------------------- auth
// Closed sign-up (HG_OPEN_SIGNUP=0): the platform is the way in, and only older accounts see the form.
async function showAuth(tab = "", error = "") {
  $("#topbar").hidden = true; $("#nav").hidden = true;
  if (state.signup === undefined) state.signup = await api("/api/entry").then((r) => r.signup, () => false);
  if (!state.signup && tab !== "login") { showGate(); return; }
  const reg = tab === "register";
  app.innerHTML = `<div class="auth">
    <div class="auth-hero"><div class="auth-art"><img src="/static/img/driver.webp" alt=""></div>
      <h1>سباق الكيمياء</h1>
      <p class="sub">حل أسرع، اتقدّم في الترتيب، واكسب لقب الباب</p></div>
    <div class="card">
      ${!state.signup ? "" : `<div class="tabs fill">
        <button class="${reg ? "" : "on"}" data-action="authTab" data-tab="login">دخول</button>
        <button class="${reg ? "on" : ""}" data-action="authTab" data-tab="register">حساب جديد</button>
      </div>`}
      ${error ? `<div class="error">${esc(error)}</div>` : ""}
      <form id="auth-form">
        ${reg ? `<label>الاسم (ثنائي على الأقل) — هيظهر في لوحة الشرف</label><input type="text" name="name" maxlength="40" required autocomplete="name">` : ""}
        <label>رقم الموبايل</label><input type="tel" name="phone" inputmode="numeric" placeholder="01xxxxxxxxx" required autocomplete="tel" dir="ltr">
        <label>كلمة السر${reg ? " (6 حروف أو أرقام على الأقل)" : ""}</label><input type="password" name="password" required autocomplete="${reg ? "new-password" : "current-password"}" dir="ltr">
        <button class="btn block">${reg ? "إنشاء الحساب" : "دخول"}</button>
      </form>
    </div>
    ${!state.signup ? `<button class="btn ghost block skip" data-action="authTab" data-tab="">رجوع</button>` : state.me ? "" : `<button class="btn ghost block skip" data-action="guest">تجاوز</button>
    <p class="muted skip-note">دخول من غير تسجيل: تحل عادي، بس مش هتظهر في لوحة الشرف.</p>`}</div>`;
  $("#auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    try {
      await api(reg ? "/api/register" : "/api/login", data);
      await start();
    } catch (err) { showAuth(tab, err.message); }
  });
}

function showGate() {
  app.innerHTML = `<div class="auth"><div class="auth-hero"><div class="auth-art"><img src="/static/img/driver.webp" alt=""></div><h1>سباق الكيمياء</h1></div>
    <div class="card"><h3>الدخول من المنصة</h3><p>افتح درس «سباق الكيمياء» من حسابك على المنصة، وهتدخل على طول.</p>
    <button class="btn block" data-action="toPlatform">افتح المنصة</button></div>
    <button class="btn ghost block skip" data-action="authTab" data-tab="login">عندي حساب قديم هنا</button></div>`;
}

// Students of the platform have no password here: their lesson is the way in.
function showReopen(error = "") {
  $("#topbar").hidden = true; $("#nav").hidden = true;
  app.innerHTML = `<div class="auth"><div class="auth-hero"><div class="auth-art"><img src="/static/img/driver.webp" alt=""></div><h1>سباق الكيمياء</h1></div>
    <div class="card"><h3>ارجع للمنصة</h3><p>${esc(error || "وقت الدخول خلص. افتح درس «سباق الكيمياء» من المنصة تاني.")}</p>
    <p class="muted">كل اللي حليته محفوظ.</p></div></div>`;
}

// ---------------------------------------------------------------- my data
function rankLine(r, label) {
  if (!r.rank) return `<p><b>${label}:</b> لسه ما حلّتش أسئلة جديدة صح. ابدأ دلوقتي وادخل اللوحة!</p>`;
  const tail = r.above
    ? `فاضلك <b>${num(r.above.need)}</b> نقطة وتعدّي <b>${esc(r.above.name)}</b>`
    : `أنت المتصدر ${ic("medal", "sm")} حافظ على مكانك`;
  return `<p><b>${label}:</b> ترتيبك <b>${num(r.rank)}</b> بـ ${num(r.correct)} نقطة — ${tail}</p>`;
}

// ---------------------------------------------------------------- phone notifications
// A device that allowed notifications gets the student's reminder and the teacher's messages while the app is closed.
const PUSH_OK = !store.locked && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const IS_IOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
const REMIND = [[15, "ربع ساعة"], [60, "ساعة"], [180, "٣ ساعات"]];
const clock = (ms) => new Date(ms).toLocaleTimeString("ar-EG", { hour: "numeric", minute: "2-digit" });
function keyBytes(b64) { const raw = atob(b64.replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from(raw, (c) => c.charCodeAt(0)); }
async function pushSub() {
  if (!PUSH_OK) return null;
  const reg = await navigator.serviceWorker.getRegistration("/");
  return reg ? reg.pushManager.getSubscription() : null;
}
// Run at every start: the device follows whoever is signed in on it now.
async function syncPush() {
  state.pushOn = false;
  try {
    const sub = await pushSub();
    if (sub && Notification.permission === "granted") { await api("/api/push/subscribe", sub.toJSON()); state.pushOn = true; }
  } catch (e) { /* stays off: the card on "بياناتي" offers to switch it on again */ }
}
async function enablePush() {
  if (await Notification.requestPermission() !== "granted") throw new Error("المتصفح رفض الإشعارات للموقع ده. افتح إعدادات الموقع في المتصفح، اسمح بالإشعارات، وجرّب تاني.");
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const { key } = await api("/api/push/key");
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  await api("/api/push/subscribe", sub.toJSON());
  state.pushOn = true;
}
function pushCard() {
  if (store.locked) return "";   // the platform's lesson frame has no notifications at all
  let body;
  if (!PUSH_OK) body = IS_IOS && !navigator.standalone
    ? `<p class="muted">على الآيفون الإشعارات بتشتغل بعد ما تضيف التطبيق للشاشة الرئيسية: دوس زرار المشاركة في المتصفح، اختار «إضافة إلى الشاشة الرئيسية»، وافتح التطبيق من الأيقونة الجديدة.</p>`
    : `<p class="muted">المتصفح ده مش بيدعم الإشعارات. افتح التطبيق من متصفح كروم أو فايرفوكس.</p>`;
  else if (Notification.permission === "denied") body = `<p class="muted">الإشعارات مقفولة للموقع ده من المتصفح. افتح إعدادات الموقع في المتصفح واسمح بالإشعارات، وبعدها حدّث الصفحة.</p>`;
  else if (!state.pushOn) body = `<p class="muted">فعّلها عشان يوصلك تذكيرك ورسائل المدرس حتى والتطبيق مقفول.</p>
    <button class="btn block" data-action="pushOn">فعّل الإشعارات</button>`;
  else {
    const due = state.me.reminder_at && state.me.reminder_at * 1000 > Date.now() ? state.me.reminder_at * 1000 : 0;
    body = `<p class="muted">الإشعارات شغّالة على الجهاز ده. <button class="link" data-action="pushOff">إيقاف</button></p>` + (due
      ? `<div class="row"><b class="grow">هفكّرك الساعة ${clock(due)}</b><button class="btn small ghost" data-action="remind" data-min="0">إلغاء التذكير</button></div>`
      : `<b>فكّرني أرجع أحل بعد</b><div class="picks">${REMIND.map(([m, label]) => `<button class="pick" data-action="remind" data-min="${m}">${label}</button>`).join("")}
          <button class="pick" data-action="remindOther">مدة تانية</button></div>
        <div class="row" id="remind-other" hidden><input type="number" id="remind-min" min="1" max="1440" inputmode="numeric" placeholder="عدد الدقايق">
          <button class="btn small" data-action="remindCustom">ظبّط</button></div>`);
  }
  return `<div class="card" id="push-card"><h3>${ic("grandstand")}الإشعارات والتذكير</h3>${body}</div>`;
}
function redrawPush() { const card = $("#push-card"); if (card) card.outerHTML = pushCard(); }
async function setReminder(minutes) {
  try {
    const r = await api("/api/reminder", { minutes });
    state.me.reminder_at = r.reminder_at;
    toast(r.reminder_at ? `تمام، هفكّرك الساعة ${clock(r.reminder_at * 1000)}.` : "التذكير اتلغى.");
  } catch (e) { fail(e); }
  redrawPush();
}

// How far the student got: answered questions fill the bar. A finished section or chapter is green only when
// every answer is right; while wrong ones are left it is amber and says how many.
const doneState = (done, right, total) => (!total || done < total ? "" : right >= total ? "fin" : "fix");
const doneBar = (done, right, total) => `<div class="bar chapter-bar ${doneState(done, right, total)}"><i style="width:${total ? 100 * done / total : 0}%"></i></div>`;
function doneSay(done, right, total) {
  const st = doneState(done, right, total);
  return st === "fin" ? "✓ كله صح" : st === "fix" ? `خلص · فاضل ${num(total - right)} غلط` : done ? `${num(done)} من ${num(total)}` : `${num(total)} سؤال`;
}
function sectionRows(topics) {
  return topics.map((t, i) => { const st = doneState(t.done, t.solved, t.total);
    return `<li class="section ${st}"><i class="n">${st === "fin" ? "✓" : num(i + 1)}</i><div class="grow"><div class="row"><span class="grow">${esc(shortLesson(t.lesson))}</span><b>${doneSay(t.done, t.solved, t.total)}</b></div>
      ${doneBar(t.done, t.solved, t.total)}</div></li>`; }).join("");
}
// One chapter: its photo and name, how much is finished in big digits, and its sections in a tray of their own.
function chapterCard(c) {
  const topics = (state.topicList.find((x) => x.id === c.id) || { topics: [] }).topics;
  const done = topics.reduce((n, t) => n + t.done, 0), right = topics.reduce((n, t) => n + t.solved, 0);
  const finished = topics.filter((t) => t.done >= t.total).length;
  const [no, title] = c.name.includes(": ") ? c.name.split(": ") : ["", c.name];
  return `<article class="chap ch${chapterNo(c.id)} ${doneState(done, right, c.total)} ${c.locked ? "shut" : ""}" ${c.locked ? `data-action="shutChapter" data-v="${c.id}"` : ""}>
    <header>${ic(chapterTrack(c.id))}<div class="grow"><small>${esc(no)}</small><h4>${esc(title)}</h4></div></header>
    <div class="chap-body">
      <div class="row"><p class="chap-count grow">${done ? `<b>${num(done)}</b> <span>من ${num(c.total)} سؤال خلصتهم</span>` : `<span>${num(c.total)} سؤال · لسه ما بدأتش</span>`}</p>
        ${c.locked ? `<span class="chip shut-chip">${LOCK_IC}مقفول</span>` : `<button class="btn small" data-go="play" data-chapter="${c.id}">${done ? "كمّل حل" : "ابدأ حل"}</button>`}</div>
      ${doneBar(done, right, c.total)}
      ${done ? `<p class="chap-facts">${[[right, "صح", "good"], [done - right, "غلط", "wrong"], [c.total - done, "فاضل", ""]].filter(([n]) => n)
        .map(([n, label, kind]) => `<span class="${kind}">${num(n)} ${label}</span>`).join("")}</p>` : ""}
      ${c.locked ? "" : `<details class="sections" data-sections="${c.id}" ${state.openSections.has(c.id) ? "open" : ""}>
        <summary><span class="grow">أقسام الباب</span><small>${finished ? `خلصت ${num(finished)} من ${num(topics.length)}` : `${num(topics.length)} ${topics.length > 10 ? "قسم" : "أقسام"}`}</small><svg class="turn" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9l7 7 7-7"/></svg></summary>
        <ol>${sectionRows(topics)}</ol></details>`}
    </div></article>`;
}

async function viewHome() {
  const me = state.me;
  if (state.showNumbers) state.topicList = await api("/api/topics");
  const pct = Math.min(100, Math.round(100 * me.today_answers / me.daily_goal));
  const titles = me.chapters.filter((c) => c.holds_title);
  // Today's goal in plain words: what it is, how far the student is, and what reaching it gives.
  const left = Math.max(0, me.daily_goal - me.today_answers);
  const goalNow = me.goal_met_today ? `اللي تم النهاردة: ${num(me.today_answers)} سؤال ✅`
    : `اللي تم النهاردة: ${num(me.today_answers)} من ${num(me.daily_goal)} أسئلة`;
  const goalText = me.goal_met_today ? "خلصت أسئلة اليوم."
    : `فاضلك ${num(left)} ${left === 1 ? "سؤال" : "أسئلة"} عشان تكون خلصت أسئلة اليوم.`;
  const streakHint = me.next_streak_badge ? ` لما توصل ${num(me.next_streak_badge)} ${me.next_streak_badge > 10 ? "يوم متتالي" : "أيام متتالية"} تكسب ${(CARS.find((c) => c[0] === me.next_streak_badge) || [0, "وسام"])[1]}.` : "";
  const owned = new Set(me.badges.map((b) => b.code));
  // The numbers stay folded away until the student asks for them.
  const numbers = !state.showNumbers ? "" : `
    <div class="stats">
      <div class="stat">${ic("flags")}<b>${num(me.solved)}</b><span>سؤال محلول صح</span></div>
      <div class="stat">${ic("pin-flag")}<b>${me.accuracy === null ? "—" : num(me.accuracy) + "٪"}</b><span>الدقة من أول محاولة</span></div>
      <div class="stat">${ic("piston")}<b>${num(me.combo)}</b><span>صح متتالية الآن (أفضل ${num(me.best_combo)})</span></div>
      <div class="stat">${ic("cone")}<b>${num(me.mistakes)}</b><span>في أخطائي</span></div>
    </div>
    <h3 class="chaps-title">${ic("track")}حلبات الأبواب</h3>
    <div class="chaps">${me.chapters.map(chapterCard).join("")}</div>`;
  app.innerHTML = `
    <div class="card hero driver">
      <div class="driver-fig" aria-hidden="true"><img src="/static/img/driver.webp" alt=""></div>
      <div class="hero-top"><div class="grow"><span class="hero-kicker">المتسابق</span><h2>${esc(me.name)}</h2></div>
        <div class="hero-streak">${ic("speedometer")}<b>${num(me.streak)}</b><small>يوم متتالي</small></div></div>
      <div class="goal-head"><b>${goalNow}</b></div>
      <div class="progress goal-bar" role="progressbar" aria-valuemin="0" aria-valuemax="${me.daily_goal}" aria-valuenow="${Math.min(me.today_answers, me.daily_goal)}"><i style="width:${pct}%"></i></div>
      <p class="muted">${goalText}${streakHint}</p>
      ${phoneLine()}
    </div>
    ${fuelHome()}
    ${me.role === "guest" && state.signup ? `<div class="card"><p>أنت داخل كزائر: مش بتظهر في لوحة الشرف ومش بتكسب ألقاب، ولو خرجت تقدّمك بيضيع.</p>
      <button class="btn block" data-action="authTab" data-tab="register">اعمل حساب واحفظ تقدّمك</button></div>` : ""}
    ${pushCard()}
    ${titles.length ? `<div class="card"><h3>${ic("laurel")}ألقابك</h3>${titles.map((c) => `
      <div class="row" style="margin-top:6px"><span class="chip gold grow">${esc(c.title)}</span>
      <button class="btn small gold" data-action="shareTitle" data-title="${esc(c.title)}" data-chapter="${esc(c.name)}" data-correct="${c.correct}">شارك اللقب</button></div>`).join("")}</div>` : ""}
    <button class="btn ghost block fold" data-action="toggleNumbers" aria-expanded="${Boolean(state.showNumbers)}">${ic("speedometer")}أرقامي<span class="caret">${state.showNumbers ? "▴" : "▾"}</span></button>
    ${numbers}
    <div class="card"><h3>${ic("medal")}جراج الأوسمة</h3>
      <p class="muted">كل ما أيامك المتتالية تزيد، تكسب عربية أغلى.</p>
      <div class="garage">${CARS.map(([days, name, img]) => { const got = owned.has("streak" + days);
        return `<div class="car ${got ? "" : "locked"}"><img src="/static/img/${img}.jpg" alt="" loading="lazy"><b>${name}</b><small>${got ? "معاك ✅ · " : "🔒 "}${num(days)} ${days > 10 ? "يوم متتالي" : "أيام متتالية"}</small></div>`; }).join("")}</div>
      <h3 style="margin-top:16px">${ic("trophy")}كؤوس الصح ورا بعض</h3>
      <div class="cups">${COMBOS.map(([n, name]) => `<div class="cup ${owned.has("combo" + n) ? "" : "locked"}">${ic("trophy", "lg")}<b>${name}</b><small>${owned.has("combo" + n) ? "معاك ✅ · " : "🔒 "}${num(n)} صح ورا بعض</small></div>`).join("")}</div></div>
    <button class="link write-us" data-action="openFeedback">عندك اقتراح أو مشكلة؟ اكتب لنا</button>`;
}

// ---------------------------------------------------------------- choosing what to solve
// A chosen topic is remembered as "chapterId|lesson".
const topicKey = (chapterId, lesson) => `${chapterId}|${lesson}`;
function chosenTopics() {
  return [...state.topics].map((k) => { const i = k.indexOf("|"); return [Number(k.slice(0, i)), k.slice(i + 1)]; });
}
// What a tap on a closed chapter says.
const SHUT_SAY = "لسه المحطة بتملأ بنزين ⛽";
// Every choice in the app is the same control: a dim button that lights up when picked.
const pick = (action, value, label, on, more = "", cls = "") =>
  `<button class="pick ${cls} ${on ? "on" : ""}" data-action="${action}" data-v="${esc(value)}" aria-pressed="${Boolean(on)}" ${more}>${label}</button>`;
// "أولًا: ..." keeps only what follows the ordinal, so the button stays short.
const shortLesson = (lesson) => { const cut = lesson.indexOf(": "); return cut > 0 && cut < 14 ? lesson.slice(cut + 2) : lesson; };
function chapterPick(action, c, on, more = "", photo = false) {
  // A closed chapter is shown faded with a lock; a tap on it only says why.
  const shut = c.locked;
  if (shut) { action = "shutChapter"; more = `aria-disabled="true"`; }
  const cut = c.name.indexOf(": ");
  const label = cut > 0 ? `<b>${esc(c.name.slice(0, cut))}</b><small>${esc(c.name.slice(cut + 2))}</small>` : `<b>${esc(c.name)}</b>`;
  return pick(action, c.id, ic(chapterTrack(c.id)) + label + (shut && photo ? `<i class="shut"><svg class="ic sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>${c.opens ? "يفتح " + esc(c.opens) : "مقفول"}</i>` : ""), on && !shut, more, `ch ch${chapterNo(c.id)}${photo ? " photo" : ""}${shut ? " shut" : ""}`);
}

// Only an open chapter can be the chosen one; when a single chapter is open it is chosen already.
function settleChapter() {
  const open = state.me.chapters.filter((c) => !c.locked);
  if (state.chapterId && !open.some((c) => c.id === state.chapterId)) { state.chapterId = 0; state.topics.clear(); }
  if (!state.chapterId && open.length === 1 && open.length < state.me.chapters.length) state.chapterId = open[0].id;
}
function drawPlayPicks() {
  const box = $("#play-picks");
  if (!box) return;
  const chapter = state.topicList.find((c) => c.id === state.chapterId);
  let topics = `<p class="muted">اختار باب واحد تظهر موضوعاته، وبعدها دوس «ابدأ».</p>`;
  if (state.chapterId) {
    topics = !chapter ? `<p class="muted">جارٍ تحميل الموضوعات…</p>` : chapter.topics.map((t) => {
      const key = topicKey(chapter.id, t.lesson);
      if (t.open === false) { state.topics.delete(key); return pick("toggleTopic", key, `${esc(shortLesson(t.lesson))}<small class="opens">${LOCK_IC}${t.opens ? "يفتح " + esc(t.opens) : "مقفول"}</small>`, false, "disabled", "shut"); }
      return pick("toggleTopic", key, esc(shortLesson(t.lesson)), state.topics.has(key), `title="${esc(t.lesson)}"`);
    }).join("");
  }
  box.innerHTML = `<div class="picks chapters">${state.me.chapters.map((c) => chapterPick("pickChapter", c, c.id === state.chapterId, "", true)).join("")}</div>
    <div class="picks topics-area">${topics}</div>`;
}
// One Start button; tapping it asks how: plain, or against the clock for a bigger score.
function drawStart() {
  const box = $("#start-box");
  if (!box) return;
  const me = state.me;
  box.innerHTML = !state.startOpen ? `<button class="btn engine" data-action="openStart" title="ابدأ الحل">${ic("speedometer")}<span>ابدأ</span></button>`
    : `<div class="picks two"><button class="btn big" data-action="startPractice">ابدأ عادي</button>
        <div class="timed-col"><button class="btn big line" data-action="startTimed">${ic("lights")}ابدأ بوقت</button>
          <p class="note">لو بدأت بوقت: ${num(me.timed_seconds)} ثانية لكل سؤال، والإجابة الصح بـ ${num(me.timed_points)} نقطة بدل نقطة.</p></div></div>`;
}

// A paused run is kept on this device, so the student can come back to the same choice later.
const pauseKey = () => `hg_pause_${state.me.id}`;
function loadPause() { try { return JSON.parse(store.getItem(pauseKey())); } catch (e) { return null; } }
function pauseCard(p) {
  const due = p.until && Date.now() >= p.until;
  const when = p.why === "soon" ? "راجع على طول" : p.why === "video" ? "هتكمّل بعد ما تشوف الفيديو تاني"
    : p.why === "tomorrow" && !due ? "هتكمّل بكره" : !p.until ? "هتكمّل بعد ما تخلص الفيديو" : due ? "ميعادك جه، يلا نكمل"
    : `هتكمّل الساعة ${new Date(p.until).toLocaleTimeString("ar-EG", { hour: "numeric", minute: "2-digit" })}`;
  return `<div class="card paused ${due ? "due" : ""}"><div class="row"><div class="grow"><b>واقف مؤقتًا</b><p class="muted">${esc(p.label)} · ${when}</p></div>
    <button class="btn" data-action="resumePause">كمّل</button><button class="link" data-action="dropPause" title="إلغاء التوقف">✕</button></div></div>`;
}

async function viewPlay() {
  const paused = loadPause();
  app.innerHTML = `${paused ? pauseCard(paused) : ""}${campLine()}
    <div class="card"><h2>${ic("track")}اختر الحلبة</h2><div id="play-picks"></div>
      <div class="start-row" id="start-box"></div></div>
`;
  state.startOpen = false;
  settleChapter();
  drawPlayPicks(); drawStart();
  state.topicList = await api("/api/topics");
  // Only topics of the chosen chapter may stay picked: others would silently widen the choice.
  const known = new Set(state.topicList.flatMap((c) => c.topics.map((t) => topicKey(c.id, t.lesson))));
  for (const k of [...state.topics]) if (!known.has(k) || !k.startsWith(state.chapterId + "|")) state.topics.delete(k);
  drawPlayPicks();
}

// ---------------------------------------------------------------- solving, one question at a time
const fetchNext = (p) => api("/api/question/next", { chapter_id: p.chapterId, source: p.source, exclude: p.seen, topics: p.topics });
// The result travels with the question, scrambled, so it shows the moment a choice is tapped.
function unseal(q) {
  const raw = Uint8Array.from(atob(q.sealed), (c) => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(raw.slice(16).map((b, i) => b ^ raw[i % 16])));
}
// Answers are saved behind the screen, one after the other in the order they were tapped. A lost connection is tried
// again; the tag tells the server it is the same tap.
const wait = (ms) => new Promise((ok) => { setTimeout(ok, ms); });
let saving = Promise.resolve();
function inOrder(job) { const run = saving.then(job); saving = run.catch(() => {}); return run; }
async function saveAnswer(body) {
  for (const pause of [1000, 3000, 6000, 0]) {
    try { return await api("/api/answer", body); } catch (e) {
      if (!e.offline || !pause) throw e.offline ? new Error("النت قطع وآخر إجابة ما اتحفظتش، فمش هتتحسب. السؤال هيرجعلك تاني.") : e;
      await wait(pause);
    }
  }
}
// The next question is asked for while the student reads the result of this one, so moving on does not wait for the network.
function fetchAhead(p) { p.ahead = fetchNext(p); p.ahead.catch(() => {}); }
async function loadQuestion() {
  const p = state.play;
  stopPlayTimers();
  const ahead = p.ahead; p.ahead = null;
  const data = (ahead && await ahead.catch(() => null)) || await fetchNext(p);
  if (state.play !== p) return;
  p.question = data.question;
  p.result = null; p.expired = false; p.auto = false;
  if (p.question) p.seen.push(p.question.id);
  p.shownAt = Date.now(); p.ticked = 0;
  if (p.question && p.timed) {
    // The clock of a timed question starts on the server when the question reaches the screen.
    const id = p.question.id;
    inOrder(() => api("/api/question/shown", { question_id: id })).catch(() => {});
    p.endsAt = Date.now() + state.me.timed_seconds * 1000; questionTick = setInterval(tickQuestion, 250);
  }
  drawPractice();
}

// Two clocks while solving: the limit of a timed question, and the short wait before moving on after a right answer.
const AUTO_NEXT_MS = 3000;
let questionTick = null, autoNext = null;
function stopPlayTimers() { clearInterval(questionTick); clearTimeout(autoNext); questionTick = null; autoNext = null; }
function tickQuestion() {
  const p = state.play, el = $("#q-timer");
  if (!p || !p.question || p.result || p.expired) return;
  const left = Math.max(0, Math.ceil((p.endsAt - Date.now()) / 1000));
  if (el) { el.innerHTML = lightsBody(left); el.classList.toggle("low", left <= 5); el.classList.toggle("mid", left > 5 && left <= state.me.timed_seconds * 2 / 3); }
  if (left > 0 && left <= 5 && left !== p.ticked) { p.ticked = left; playTick(); }
  if (left <= 0) { p.expired = true; p.log.push("out"); playBrake(); stopPlayTimers(); fetchAhead(p); drawPractice(); }
}
// Stops the automatic move to the next question, e.g. when the student wants to read or report.
// The clock of a timed question, as the five lamps over a starting grid: they go out one by one.
const LAMPS = 5;
function lightsBody(left) {
  const lit = Math.ceil(LAMPS * left / state.me.timed_seconds);
  return Array.from({ length: LAMPS }, (_, k) => `<i class="${k < lit ? "on" : ""}"></i>`).join("") + `<b>${num(left)}</b>`;
}
// "Start with time" opens with a traffic light: red, yellow, then green and off it goes.
let gridTimer = null;
function gridStart(go) {
  const m = $("#modal");
  m.innerHTML = `<div class="signal"><i class="r"></i><i class="y"></i><i class="g"></i></div>`;
  m.hidden = false;
  let k = 0;
  clearTimeout(gridTimer);
  const step = () => {
    const lamps = m.querySelectorAll(".signal i");
    if (m.hidden || !lamps.length) return;   // closed by a tap outside: the start is called off
    if (k === 3) { closeModal(); return go(); }
    lamps.forEach((l, n) => l.classList.toggle("on", n === k));
    if (k < 2) playLamp(); else playGo();
    k += 1; gridTimer = setTimeout(step, k === 3 ? 450 : 750);
  };
  step();
}
// Pressing a start button: the car takes off and the screen rushes forward into the first question.
function launch(go) {
  sfx("launch", 0.45);
  document.body.classList.add("launching");
  setTimeout(() => {
    document.body.classList.remove("launching");
    document.body.classList.add("landing"); app.classList.add("arrive");
    go();
    setTimeout(() => { document.body.classList.remove("landing"); app.classList.remove("arrive"); }, 620);
  }, 620);
}
// Right answers in a row shift the gears up; it changes nothing in the score.
const gearOf = (combo) => 1 + [3, 6, 10].filter((n) => combo >= n).length;
// The gear stick seen from above: an H gate with four ends, the knob sits on the current gear (1 top left, 2 under it, 3 top right, 4 under it).
function gearStick(g) {
  const at = (n) => [n < 3 ? 16 : 44, n % 2 ? 12 : 36], [x, y] = at(g);
  return `<button class="gear" data-action="gearInfo" aria-label="الغيار ${num(g)} من ${num(4)}: دوس عشان تعرف فايدته"><svg viewBox="0 0 60 48" aria-hidden="true">
    <defs><radialGradient id="knob" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#fbffe6"/><stop offset=".35" stop-color="#c6ff3d"/><stop offset="1" stop-color="#5d8a00"/></radialGradient></defs>
    <rect x="1" y="1" width="58" height="46" rx="9" fill="#070b1d" stroke="#4a57a0"/>
    <path d="M16 12v24M44 12v24M16 24h28" fill="none" stroke="#dfe5ff" stroke-width="3.4" stroke-linecap="round"/>
    ${[1, 2, 3, 4].filter((n) => n !== g).map((n) => `<circle cx="${at(n)[0]}" cy="${at(n)[1]}" r="4.2" fill="#070b1d" stroke="#dfe5ff" stroke-width="1.6"/>`).join("")}
    <circle class="knob" cx="${x}" cy="${y}" r="9.6" fill="url(#knob)" stroke="#070b1d" stroke-width="1.4"/>
    <text x="${x}" y="${y + 4.2}" text-anchor="middle" font-size="12.5" font-weight="700" fill="#0b1026">${num(g)}</text></svg></button>`;
}
const LAP = 10;
function holdAuto() {
  const p = state.play;
  if (!p || !p.auto) return;
  clearTimeout(autoNext); autoNext = null; p.auto = false;
  drawPractice();
}

// What only the server knows about an answer (timed points, notes, today's count) joins the result when it arrives.
const pointsChip = (r) => (r.points > 1 ? ` <span class="chip gold">+${num(r.points)} نقطة</span>` : "");
const eventLines = (r) => r.events.map((ev) => `<div class="event">${esc(ev.text)}</div>`).join("");
const todayLine = (r) => (r.today_answers >= r.daily_goal ? `اللي تم النهاردة: ${num(r.today_answers)} سؤال ✅ خلصت أسئلة اليوم`
  : `اللي تم النهاردة: ${num(r.today_answers)} من ${num(r.daily_goal)} أسئلة`);
function fillResult(r) {
  for (const [id, html] of [["r-points", pointsChip(r)], ["r-events", eventLines(r)], ["r-today", todayLine(r)]]) {
    const el = $("#" + id); if (el) el.innerHTML = html;
  }
}
function drawPractice() {
  const p = state.play, q = p.question;
  const back = p.source === "mistakes" ? "mistakes" : "play";
  const header = `<div class="row" style="margin-bottom:10px"><button class="btn small ghost" data-go="${back}">→ رجوع</button>
    <span class="grow muted">اتحل ${num(p.done)} · صح ${num(p.right)}${p.combo > 1 ? ` · <span class="combo">${ic("piston", "sm")}${num(p.combo)} متتالية</span>` : ""}</span>
    ${gearStick(gearOf(p.combo))}
    ${p.timed && q && !p.result && !p.expired ? `<span class="q-timer" id="q-timer" title="الوقت الباقي للسؤال">${lightsBody(Math.max(0, Math.ceil((p.endsAt - Date.now()) / 1000)))}</span>` : ""}</div>`;
  // How much of the chosen questions is finished, drawn as a line and not as text.
  const finished = Math.min(p.total, p.base + p.done);
  const bar = p.total ? `<div class="progress" role="progressbar" aria-valuemin="0" aria-valuemax="${p.total}" aria-valuenow="${finished}"
    aria-label="خلصت ${finished} من ${p.total} سؤال"><i style="width:${100 * finished / p.total}%"></i></div>` : "";
  // The answers of the current lap (ten questions), one short mark each: right, wrong, or out of time; white is the question on screen.
  const live = Boolean(q) && !p.result && !p.expired, n = p.log.length;
  const recent = p.log.slice(live ? Math.floor(n / LAP) * LAP : Math.floor(Math.max(0, n - 1) / LAP) * LAP);
  const sectors = `<div class="sectors" aria-hidden="true">${recent.map((s) => `<i class="${s}"></i>`).join("")}${live ? `<i class="now"></i>` : ""}${"<i></i>".repeat(10 - recent.length - (live ? 1 : 0))}</div>`;
  if (!q) {
    const none = p.done === 0;
    app.innerHTML = header + `<div class="card empty">${ic("finish", "xxl")}<h3>${p.source === "mistakes"
      ? (none ? "مفيش أخطاء للمراجعة هنا" : "خلصت أخطاء الجلسة دي")
      : (none ? "حلّيت كل الأسئلة الجديدة في الاختيار ده" : "وصلت خط النهاية: خلصت الأسئلة الجديدة المتاحة")}</h3>
      <p>${p.source === "mistakes" ? "السؤال بيخرج من أخطائك لما تحله صح في يومين مختلفين." : "راجع أخطاءك أو اختار موضوعات أو باب تاني."}</p>
      <div class="row wrap" style="justify-content:center"><button class="btn" data-go="play">${p.source === "mistakes" ? "حل أسئلة جديدة" : "اختيار تاني"}</button>
      <button class="btn ghost" data-go="mistakes">أخطائي</button></div></div>` + bar;
    return;
  }
  const r = p.result;
  const options = q.options.map((o) => {
    let cls = "";
    if (r) { if (o.k === r.correct_choice) cls = "right"; else if (o.k === p.chosen) cls = "wrong"; }
    return `<button class="opt ${cls}" data-action="answer" data-k="${o.k}" ${r || p.expired ? "disabled" : ""}>${optBody(o.text, o.graph)}</button>`;
  }).join("") + (r || p.expired ? "" : `<button class="opt unsure" data-action="answer" data-k="-1">مش عارف</button>`);
  let feedback = "";
  if (r) {
    // A wrong answer needs no headline: the mark sits beside the line that explains it.
    const why = r.explanation ? fmt(r.explanation) : (r.correct ? "" : "الإجابة الصح متعلّمة بالأخضر.");
    const fast = p.fastNow ? `<p class="fast-note">${ic("lights", "sm")}أسرع إجابة ليك في الجولة: ${num(Math.round(p.bestMs / 100) / 10)} ثانية</p>` : "";
    const body = r.correct ? `<h3>✅ إجابة صحيحة<span id="r-points">${pointsChip(r)}</span></h3>${fast}${why ? `<p>${why}</p>` : ""}`
      : `<p class="why">${p.chosen >= 0 ? `<b class="x" aria-label="إجابة غلط">✕</b>` : ""}<span>${why}</span></p>`;
    feedback = `<div class="feedback ${r.correct ? "ok" : "bad"}">${body}${eqLines(r.equations)}
      <div id="r-events">${eventLines(r)}</div></div>
      <div class="next-bar"><button class="next" data-action="nextQuestion">السؤال التالي <svg class="go-on" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12H4M11 5l-7 7 7 7"/></svg></button>${p.auto
        ? `<button class="round" data-action="holdAuto" title="وقّف الانتقال التلقائي">استنى</button>
           <span class="round ring" aria-hidden="true"><svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="15"/></svg></span>` : ""}</div>
      <p class="muted" id="r-today" style="margin-top:8px">${todayLine(r)}</p>`;
  } else if (p.expired) {
    feedback = `<div class="feedback bad"><p class="why"><span>الوقت خلص. <small class="soft">السؤال ده ما اتحسبش، وهيرجعلك تاني.</small></span></p></div>
      <div class="next-bar"><button class="next" data-action="nextQuestion">السؤال التالي <svg class="go-on" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12H4M11 5l-7 7 7 7"/></svg></button></div>`;
  }
  app.innerHTML = header + `<div class="card q-card ch${chapterNo(q.chapter_id)}"><div class="q-banner" aria-hidden="true">${ic("chem" + chapterNo(q.chapter_id))}</div>
    <div class="q-text">${fmt(q.text)}</div>${qGraph(q.graph)}<div class="opts">${options}</div>
    <p class="q-where">${esc(q.chapter || "")}${q.lesson ? ` · ${esc(q.lesson)}` : ""}</p>${feedback}
    <div class="row q-foot"><button class="link faint" data-action="reportQuestion" data-id="${q.id}">بلّغ عن خطأ</button>
      <span class="grow"></span><button class="pause-btn" data-action="pause">⏸ توقف مؤقتًا</button></div>
    <button class="pause-btn window-btn" id="window-btn" data-action="windowSound">${windowLabel()}</button></div>` + sectors + bar;
}

// ---------------------------------------------------------------- mistakes
// state.mChapters: chapters picked (none picked = all). state.mOff: topics the student left out.
function mistakeScope() {
  const inChapters = state.mList.filter((m) => !state.mChapters.size || state.mChapters.has(m.chapter_id));
  return { inChapters, picked: inChapters.filter((m) => !state.mOff.has(topicKey(m.chapter_id, m.lesson))) };
}
async function viewMistakes() {
  state.mList = await api("/api/mistakes");
  // Nothing is picked at first: the student taps "الكل" or the topics they want.
  state.mChapters.clear();
  state.mOff = new Set(state.mList.map((m) => topicKey(m.chapter_id, m.lesson)));
  drawMistakes(true);
}
function drawMistakes(pop) {
  const { inChapters, picked } = mistakeScope();
  const lessons = new Map();
  for (const m of inChapters) lessons.set(topicKey(m.chapter_id, m.lesson), m.lesson);
  const has = new Set(state.mList.map((m) => m.chapter_id));
  const lessonPicks = !lessons.size ? "" : `<div class="picks topics-area">${[...lessons].map(([key, lesson]) =>
      pick("toggleMTopic", key, esc(shortLesson(lesson)), !state.mOff.has(key), `title="${esc(lesson)}"`)).join("")}</div>
    <div class="row"><button class="link" data-action="mAll">الكل</button><button class="link" data-action="mNone">ولا واحد</button></div>`;
  const groups = state.me.chapters.map((c) => {
    const items = picked.filter((m) => m.chapter_id === c.id);
    return !items.length ? "" : `<div class="card"><h3>${esc(c.name)}</h3>${items.map((m) => `<div class="chapter">
      <div>${fmt(m.text)}</div>${m.lesson ? `<span class="chip gold">${esc(shortLesson(m.lesson))}</span>` : ""}</div>`).join("")}</div>`;
  }).join("");
  app.innerHTML = `<div class="card"><h2>${ic("pitstop")}أخطائي</h2>
    <p class="note ${pop ? "pop" : ""}">السؤال بيخرج من أخطائك لما تحله صح في يومين مختلفين. الإجابة الصح في نفس يوم الغلط بتتحسب مراجعة بس.</p>
    <p class="note ${pop ? "pop second" : ""}">لو عدت حل سؤال قبل ${num(48)} ساعة من أول مرة حليته، الغلط فيه مش بيتسجل هنا. بنك أخطائك بيتبني من أول محاولة.</p>
    ${state.mList.length ? `<div class="picks four">${state.me.chapters.map((c) =>
      chapterPick("toggleMChapter", c, state.mChapters.has(c.id), has.has(c.id) ? "" : "disabled")).join("")}</div>${lessonPicks}
    <button class="btn big block" data-action="startMistakes" ${picked.length ? "" : "disabled"}>${ic("wrench")}ذاكر أخطائي (${num(picked.length)})</button>` : ""}</div>
    ${state.mList.length ? groups : `<div class="card empty">${ic("flags", "xxl")}<h3>مفيش أخطاء هنا. شغل ممتاز!</h3></div>`}`;
}

// ---------------------------------------------------------------- boards
const BOARDS = [["d", "النهاردة"], ["w", "الأسبوع ده"], ["m", "الشهر ده"], ["a", "كل الأوقات"], ["accuracy", "الدقة"], ["combo", "صح ورا بعض"], ["titles", "ألقاب الأبواب"], ["hall", "قاعة الأبطال"]];
const posCell = (rank) => `<span class="pos ${rank <= 3 ? "p" + rank : ""}">${num(rank)}</span>`;
// The title a total gives, then the symbols collected since it, for example "دايس بنزين 👑⭐⭐". The server holds both lists.
function rankText(points) {
  const at = Math.floor(points / 10) * 10, top = state.me.ranks.filter((r) => r[0] <= at).pop();
  let left = at - (top ? top[0] : 0), signs = "";
  for (const [size, sign] of state.me.rank_signs) for (; left >= size; left -= size) signs += sign;
  return [top ? top[1] : "", signs].filter(Boolean).join(" ");
}
function rankSay(at) {
  const title = state.me.ranks.find((r) => r[0] === at);
  if (title) return `لقب جديد: ${title[1]}`;
  const top = state.me.ranks.filter((r) => r[0] <= at).pop(), since = at - (top ? top[0] : 0), signs = state.me.rank_signs;
  return (signs.find((s) => s[0] === since) || signs[signs.length - 1])[2];
}
const rankTag = (points) => { const t = rankText(points); return t ? `<span class="rank-tag shine">${esc(t)}</span>` : ""; };
function rankMine(points) {
  const next = state.me.ranks.find((r) => r[0] > points);
  return `${rankTag(points) || `<b>أول نجمة عند ${num(10)} نقط</b>`}<p class="muted">معاك ${num(points)} نقطة${next ? ` · فاضلك ${num(next[0] - points)} على لقب «${esc(next[1])}»` : " · وصلت لآخر لقب"}</p>`;
}
// A slider and the student's own row, to see what each ten points put beside the name.
function rankTry() {
  const start = Math.min(2000, Math.max(10, Math.floor(state.me.points / 10) * 10));
  return `<div class="card rank-try"><h3>اسحب وشوف اسمك هيظهر إزاي</h3><p class="rank-n"><b id="rank-n"></b> نقطة</p>
    <input type="range" id="rank-range" min="10" max="2000" step="10" value="${start}" aria-label="عدد النقط"><p id="rank-say" aria-live="polite"></p></div>
    <div class="card tower"><div class="board-row me"><span class="grow name">${esc(state.me.name)}<span class="rank-tag shine" id="rank-show"></span></span><span class="score" id="rank-score"></span></div></div>`;
}
function bindRankTry() {
  const range = $("#rank-range");
  const draw = () => { const at = Number(range.value); $("#rank-n").textContent = $("#rank-score").textContent = num(at); $("#rank-show").textContent = rankText(at); $("#rank-say").textContent = rankSay(at); };
  range.addEventListener("input", draw); draw();
}
// Ten more points: a small burst for a star, a bigger one for a rocket, crown or diamond, the biggest for a title.
// It never takes a tap, so a question with a running timer stays usable under it.
function cheerRank(ev) {
  const star = !ev.title && ev.sign === "⭐", at = rankText(ev.at);
  const fx = burst(innerWidth / 2, innerHeight * (star ? 0.16 : 0.4), ev.title ? 70 : star ? 16 : 40, Boolean(ev.title), ev.title ? 2400 : star ? 1500 : 1700);
  const say = document.createElement("div");
  say.className = `rank-cheer ${ev.title ? "title" : star ? "star" : ""}`;
  say.innerHTML = ev.title ? `<small>لقب جديد</small><strong class="shine">${esc(ev.title)}</strong>` : `${star ? "" : `<i>${ev.sign}</i>`}<strong class="shine">${esc(at)}</strong>`;
  fx.append(say);
  if (!star) playFanfare();
}
// A board reads like a race classification: place, name, the gap to the one ahead, and the score.
function boardRows(rows, value, gap = null) {
  if (!rows.length) return `<div class="empty">اللوحة لسه فاضية. كن أول اسم فيها!</div>`;
  return rows.map((r, k) => `<div class="board-row ${r.rank <= 3 ? "p" + r.rank : ""} ${r.user_id === state.me.id ? "me" : ""}">${posCell(r.rank)}
    <span class="grow name">${esc(r.name)}${r.user_id === state.me.id ? " (أنت)" : ""}${carTag(r.car)}${r.streak ? ` <span class="muted streak-tag">${ic("speedometer", "sm")}${num(r.streak)}</span>` : ""}${rankTag(r.points)}</span>
    ${gap ? `<span class="gap" title="الفرق عن اللي قدامه">${k ? gap(rows[k - 1], r) : ""}</span>` : ""}<span class="score">${value(r)}</span></div>`).join("");
}
const pointsGap = (ahead, r) => { const d = Math.round(10 * (ahead.correct - r.correct)) / 10; return d ? "\u2212" + num(d) : "="; };
const dateFmt = (key, opts) => new Date(key + (key.length === 7 ? "-01" : "") + "T12:00:00").toLocaleDateString("ar-EG", opts);

async function viewBoards() {
  const b = state.board;
  let body = "";
  if (b === "how") body = rankTry();
  else if (["d", "w", "m", "a"].includes(b)) {
    const data = await api(`/api/board/period/${b}`);
    body = (state.me.role === "teacher" ? "" : `<div class="card rank-mine">${rankMine(data.points)}</div>`) + (state.me.role === "student" ? `<div class="card rank-card">${rankLine(data.me, "ترتيبك")}</div>` : "") +
      `<div class="card tower">${boardRows(data.rows, (r) => num(r.correct), pointsGap)}</div>
       <p class="muted">الترتيب بالنقط: السؤال الصح بنقطة، وبـ ${num(state.me.timed_points)} نقطة لو حلّيته في «ابدأ بوقت». كل سؤال بيتحسب مرة واحدة، وعند التساوي الأسبق هو الأعلى.</p>`;
  } else if (b === "accuracy") {
    const data = await api("/api/board/accuracy"), me = data.me;
    const mine = me.rank ? `ترتيبك <b>${num(me.rank)}</b> بدقة ${num(me.percent)}٪`
      : `لازم تحل ${num(me.min)} سؤالًا جديدًا على الأقل عشان تدخل اللوحة (حلّيت ${num(me.attempts)}).`;
    body = (state.me.role === "student" ? `<div class="card rank-card"><p>${mine}</p></div>` : "") +
      `<div class="card tower">${boardRows(data.rows, (r) => `${num(r.percent)}٪ <span class="muted">من ${num(r.attempts)}</span>`)}</div>
       <p class="muted">نسبة الإجابات الصحيحة من أول محاولة.</p>`;
  } else if (b === "combo") {
    const data = await api("/api/board/combo");
    body = `<div class="card tower">${boardRows(data.rows, (r) => `${ic("piston", "sm")}${num(r.best)}`)}</div>
      <p class="muted">أكبر عدد أسئلة جديدة جاوبتها صح ورا بعض من غير ولا غلطة.</p>`;
  } else if (b === "titles") {
    const data = await api("/api/board/titles");
    body = data.map((t) => `<div class="card"><span class="chip gold">${ic("laurel", "sm")}${esc(t.title)}</span><p class="muted">${esc(t.chapter)}</p>
      ${t.holder ? `<p><b>${esc(t.holder.name)}</b> — ${num(t.holder.correct)} إجابة صحيحة</p>` : `<p>اللقب لسه متاح! أول طالب يحل ${num(t.min)} أسئلة صح في الباب ياخده.</p>`}
      ${state.me.role !== "student" ? "" : t.holder && t.holder.is_me
        ? `<button class="btn small gold" data-action="shareTitle" data-title="${esc(t.title)}" data-chapter="${esc(t.chapter)}" data-correct="${t.holder.correct}">شارك اللقب</button>`
        : `<div class="row wrap"><span class="muted grow">أنت حلّيت ${num(t.my_correct)} — فاضلك ${num(t.need)} وتاخد اللقب</span>
           <button class="btn small ghost" ${state.me.chapters.some((c) => c.id === t.chapter_id && c.locked) ? `data-action="shutChapter" data-v="${t.chapter_id}"` : `data-go="play" data-chapter="${t.chapter_id}"`}>${t.my_correct ? "يلا نكمل حل" : "ابدأ حل"}</button></div>`}</div>`).join("");
  } else {
    const h = await api("/api/board/hall");
    const list = (title, rows, label) => `<div class="card"><h3>${title}</h3>${rows.length ? rows.map((r) =>
      `<div class="board-row"><span class="pos p1">${ic("trophy", "sm")}</span><span class="grow">${esc(r.name)}<br><span class="muted">${label(r.key)}</span></span><span class="score">${num(r.correct)}</span></div>`).join("")
      : `<div class="empty">لسه مفيش أبطال سابقين هنا.</div>`}</div>`;
    body =
      list("أبطال الأيام السابقة", h.days, (k) => dateFmt(k, { weekday: "long", day: "numeric", month: "long" })) +
      list("أبطال الأسابيع السابقة", h.weeks, (k) => "أسبوع " + dateFmt(k, { day: "numeric", month: "long" })) +
      list("أبطال الشهور السابقة", h.months, (k) => dateFmt(k, { month: "long", year: "numeric" }));
  }
  app.innerHTML = pageHead("podium", "لوحة الشرف", "مين في المقدمة؟") +
    `<button class="rank-how ${b === "how" ? "on" : ""}" data-action="boardTab" data-tab="how">${ic("laurel")}إزاي تكسب الألقاب؟</button><div class="tabs">${BOARDS.map(([k, label]) => `<button class="${k === b ? "on" : ""}" data-action="boardTab" data-tab="${k}">${label}</button>`).join("")}</div>${body}`;
  if (b === "how") bindRankTry();
}

// ---------------------------------------------------------------- notifications
async function viewNotifications() {
  const list = await api("/api/notifications");
  state.me.unread = 0; drawShell();
  const ICON = { title_lost: "flags", title_won: "laurel", badge: "medal", teacher: "clipboard", reminder: "speedometer" };
  app.innerHTML = `<div class="card"><h2>${ic("grandstand")}الإشعارات</h2>${list.length ? list.map((n) => `<div class="chapter"><div>${ic(ICON[n.kind] || "pin-flag", "sm")}${esc(n.text)}</div>
    <span class="muted">${new Date(n.ts * 1000).toLocaleString("ar-EG", { dateStyle: "medium", timeStyle: "short" })}</span></div>`).join("")
    : `<div class="empty">مفيش إشعارات لسه.</div>`}</div>`;
}

// ---------------------------------------------------------------- teacher
const TEACHER_TABS = [["overview", "نظرة عامة"], ["hardest", "أصعب الأسئلة"], ["reports", "بلاغات الأسئلة"], ["feedback", "رسائل الطلبة"], ["broadcast", "إشعار للطلبة"], ["goal", "هدف النهارده"], ["streaks", "أبطال الالتزام"]];
// What a student's message is about, and the three faces of the daily "how do you find the app?".
const FB_KINDS = [["suggest", "اقتراح"], ["problem", "مشكلة"], ["complaint", "شكوى"]];
const RATINGS = [[5, "ممتازة", "😍"], [4, "جيدة", "🙂"], [3, "عادية", "😐"]];
async function viewTeacher() {
  const t = state.teacherTab;
  let body = "";
  if (t === "overview") {
    const o = await api("/api/teacher/overview");
    body = `<div class="stats">
      <div class="stat"><b>${num(o.students)}</b><span>طالب مسجّل</span></div>
      <div class="stat"><b>${num(o.active_today)}</b><span>طالب حل اليوم</span></div>
      <div class="stat"><b>${num(o.answers_today)}</b><span>إجابة اليوم</span></div>
      <div class="stat"><b>${num(o.goal_today)}</b><span>خلصوا أسئلة اليوم</span></div>
      <div class="stat"><b>${num(o.questions)}</b><span>سؤال في البنك</span></div>
      <div class="stat"><b>${num(o.attempts)}</b><span>إجمالي الإجابات</span></div>
      <div class="stat"><b>${num(o.open_reports)}</b><span>بلاغ مفتوح</span></div>
      <div class="stat"><b>${num(o.open_feedback)}</b><span>رسالة من الطلبة</span></div></div>
      <div class="card"><h3>الأبواب المفتوحة للطلبة</h3>
        <p class="muted">الباب المقفول بيظهر للطالب باهت وما يقدرش يحل منه. أسئلته ونتايج الطلبة فيه محفوظة زي ما هي.</p>
        ${o.chapters.map((c) => `<div class="row lock-row"><span class="grow">${esc(c.name)}</span>
          <button class="btn small ${c.locked ? "ghost" : ""}" data-action="lockChapter" data-id="${c.id}" data-locked="${c.locked ? 1 : 0}">${c.locked ? "مقفول · افتحه" : "مفتوح · اقفله"}</button></div>`).join("")}</div>
      ${!o.camp ? "" : `<div class="card"><h3>دفعات المعسكر</h3>
        <p class="muted">كل دفعة بتفتح لطلبتها جزئيات يومها. قفل الباب من الكارت اللي فوق بيقفله على كل الدفعات.</p>
        ${o.camp.map((b) => `<div class="row lock-row"><span class="grow">${esc(b.label)}${b.id ? ` <small class="muted">· ${b.day ? "اليوم " + num(b.day) + " من ٣٠" : "لسه ما بدأتش"}</small>` : ""}</span><b>${num(b.students)} طالب</b></div>`).join("")}
        <h3>تغيير دفعة طالب</h3>
        <div class="row"><input type="text" id="st-q" class="grow" placeholder="اسم الطالب أو رقم موبايله" autocomplete="off"><button class="btn small" data-action="findStudent">بحث</button></div>
        <div id="st-list"></div></div>`}
      <div class="card"><h3>مستوى الطلاب في كل باب</h3><table><tr><th>الباب</th><th>الأسئلة</th><th>أول محاولة</th><th>نسبة الصح</th></tr>
      ${o.chapters.map((c) => `<tr><td>${esc(c.name)}</td><td>${num(c.questions)}</td><td>${num(c.attempts)}</td><td>${c.percent === null ? "—" : num(c.percent) + "٪"}</td></tr>`).join("")}</table></div>`;
  } else if (t === "hardest") {
    const rows = await api("/api/teacher/hardest" + (state.chapterId ? `?chapter_id=${state.chapterId}` : ""));
    body = `<select id="hard-chapter">${chapterOptions(state.chapterId)}</select>
      <p class="muted">أكثر الأسئلة التي أخطأ فيها الطلاب من أول محاولة (الأسئلة التي جاوب عنها 5 طلاب على الأقل).</p>` +
      (rows.length ? rows.map((r) => `<div class="card"><div class="row wrap"><span class="chip bad">${num(r.wrong_percent)}٪ خطأ</span><span class="chip">${num(r.attempts)} محاولة</span><span class="chip gold">${esc(r.lesson || r.chapter)}</span></div>
        <div class="q-text">${fmt(r.text)}</div><p>✅ الصحيحة: ${fmt(r.correct_option)}</p>
        ${r.common_wrong ? `<p>❌ أكثر خطأ شائع: ${fmt(r.common_wrong.text)} <span class="muted">(${num(r.common_wrong.count)} طالب)</span></p>` : ""}</div>`).join("")
        : `<div class="card empty">لسه مفيش إجابات كفاية لعمل التقرير.</div>`);
  } else if (t === "reports") {
    const rows = await api("/api/teacher/reports");
    body = rows.length ? rows.map((r) => `<div class="card"><span class="chip ${r.sure ? "bad" : ""}">${r.sure ? "الطالب متأكد" : "الطالب مش متأكد"}</span>
      <p class="muted">${esc(r.student)} · ${esc(r.chapter)} · سؤال رقم ${num(r.question_id)}</p>
      <div class="q-text">${fmt(r.text)}</div>${r.options.map((o, k) => `<div class="opt ${k === r.correct ? "right" : ""}">${fmt(o)}</div>`).join("")}
      <div class="feedback bad"><b>البلاغ:</b> ${esc(r.note)}</div>
      <div class="row wrap"><button class="btn small ghost" data-action="closeReport" data-id="${r.id}">تم المراجعة — إغلاق البلاغ</button>
      <button class="btn small danger" data-action="closeReport" data-id="${r.id}" data-disable="1">إيقاف السؤال</button></div></div>`).join("")
      : `<div class="card empty">مفيش بلاغات مفتوحة.</div>`;
  } else if (t === "feedback") {
    const f = await api("/api/teacher/feedback");
    const kinds = Object.fromEntries(FB_KINDS), marks = Object.fromEntries(RATINGS.map(([v, label, face]) => [v, `${face} ${label}`]));
    const dayName = (d) => (d === f.today ? "النهاردة" : new Date(d + "T12:00").toLocaleDateString("ar-EG", { weekday: "long", day: "numeric", month: "long" }));
    body = `<div class="card"><h3>تقييم الطلبة كل يوم</h3>${f.days.length ? f.days.map((d) => `<div class="rate-day"><b>${dayName(d.day)}</b>
        <span>${RATINGS.map(([v, label, face]) => `<span title="${label}">${face} ${num(d.counts[v] || 0)}</span>`).join("")}</span></div>`).join("")
        : `<p class="muted">لسه مفيش طالب قيّم التطبيق.</p>`}</div>` +
      (f.rows.length ? f.rows.map((r) => `<div class="card"><div class="row wrap">
        <span class="chip ${r.kind === "complaint" || r.kind === "problem" ? "bad" : r.kind === "rating" ? "gold" : ""}">${r.kind === "rating" ? marks[r.rating] : kinds[r.kind]}</span>
        <span class="muted grow">${esc(r.student)}${r.phone ? ` · <bdi dir="ltr">${esc(r.phone)}</bdi>` : ""} · ${new Date(r.ts * 1000).toLocaleDateString("ar-EG")}</span></div>
        <p>${esc(r.text)}</p>
        <button class="btn small ghost" data-action="closeFeedback" data-id="${r.id}">تم</button></div>`).join("")
        : `<div class="card empty">مفيش رسائل جديدة من الطلبة.</div>`);
  } else if (t === "broadcast") {
    const b = await api("/api/teacher/broadcasts");
    body = `<div class="card"><h3>ابعت إشعار لكل الطلبة</h3>
      <p class="muted">الرسالة بتظهر تحت الجرس عند كل الطلبة، وبتوصل إشعار على موبايل اللي فعّل الإشعارات: ${num(b.students)} طالب على ${num(b.devices)} جهاز دلوقتي.</p>
      <textarea id="bc-text" rows="3" maxlength="${b.max_chars}" placeholder="مثال: مراجعة الباب التالت النهاردة الساعة ٨"></textarea>
      <button class="btn block" data-action="sendBroadcast">ابعت لكل الطلبة</button></div>` +
      (b.rows.length ? `<div class="card"><h3>اللي اتبعت قبل كده</h3>${b.rows.map((r) => `<div class="chapter"><div>${esc(r.text)}</div>
        <span class="muted">${new Date(r.ts * 1000).toLocaleString("ar-EG", { dateStyle: "medium", timeStyle: "short" })} · ${num(r.students)} طالب · ${r.devices === null ? "جارٍ الإرسال للموبايلات" : `وصل ${num(r.devices)} جهاز`}</span></div>`).join("")}</div>` : "");
  } else if (t === "goal") {
    const g = await api("/api/teacher/goal");
    const phone = (p) => (p.guest ? `<span class="muted">زائر</span>` : `<bdi dir="ltr">${esc(p.phone)}</bdi>`);
    body = `<div class="card"><h3>جايزة الملتزمين النهارده</h3>
      ${g.winners.map((w) => `<div class="winner"><div class="grow"><small>الفايز</small><b>${esc(w.name)}</b>${phone(w)}</div>
        <button class="link" data-action="unpickWinner" data-id="${w.id}">إلغاء</button></div>`).join("")}
      <button class="btn block" data-action="pickWinner" ${g.can_pick ? "" : "disabled"}>${g.winners.length ? "اختار واحد كمان" : "اختار واحد"}</button>
      <p class="muted">${g.can_pick ? `السحب على ${num(g.can_pick)} طالب: خلّصوا هدف النهارده بحساب مسجّل وما كسبوش قبل كده.` : "مفيش حد يتسحب عليه دلوقتي."}</p></div>
      <div class="card"><h3>اللي خلّصوا هدف النهارده (${num(g.rows.length)})</h3>` +
      (g.rows.length ? `<table><tr><th>الطالب</th><th>الموبايل</th><th></th></tr>${g.rows.map((p) =>
        `<tr><td>${esc(p.name)}${fuelSay(p.fuel)}</td><td>${phone(p)}</td><td>${p.won === "today" ? `<span class="chip gold">فايز النهارده</span>` : p.won ? `<span class="chip">كسب قبل كده</span>` : ""}</td></tr>`).join("")}</table>`
        : `<div class="empty">لسه محدش خلّص هدف النهارده.</div>`) + `</div>`;
  } else {
    const rows = await api("/api/teacher/streaks");
    body = `<p class="muted">الطلاب اللي مكمّلين ٣ أيام متتالية أو أكتر — المرشحون لجوائز الالتزام.</p><div class="card">` +
      (rows.length ? `<table><tr><th>الطالب</th><th>الموبايل</th><th>أيام متتالية دلوقتي</th><th>أعلى رقم وصله</th></tr>${rows.map((r) =>
        `<tr><td>${esc(r.name)}${fuelSay(r.fuel)}</td><td dir="ltr">${esc(r.phone)}</td><td>${num(r.streak)}${carTag(Math.max(0, ...CARS.map((c) => c[0]).filter((d) => d <= r.best_streak)))}</td><td>${num(r.best_streak)}</td></tr>`).join("")}</table>`
        : `<div class="empty">لسه مفيش طالب وصل 3 أيام متتالية.</div>`) + `</div>`;
  }
  app.innerHTML = pageHead("mechanic", "غرفة المدرس", "متابعة الطلاب وبنك الأسئلة") + `<div class="tabs">${TEACHER_TABS.map(([k, label]) => `<button class="${k === t ? "on" : ""}" data-action="teacherTab" data-tab="${k}">${label}</button>`).join("")}</div>${body}`;
  const sel = $("#hard-chapter");
  if (sel) sel.addEventListener("change", (e) => { state.chapterId = Number(e.target.value); viewTeacher().catch(fail); });
}

// ---------------------------------------------------------------- share card
async function shareTitle(el) {
  const { title, chapter, correct } = el.dataset;
  modal(`<canvas id="share-canvas" width="1080" height="1080"></canvas>
    <div class="row wrap share-row"><button class="btn grow" data-action="shareSend">مشاركة</button>
    <a class="btn ghost grow" id="share-download" download="chemistry-title.png" style="text-align:center;text-decoration:none">تحميل الصورة</a>
    <button class="btn ghost" data-action="closeModal">إغلاق</button></div>`);
  try { await document.fonts.load('700 80px "IBM Plex Sans Arabic"'); await document.fonts.load('400 40px "IBM Plex Sans Arabic"'); } catch (e) { /* fallback font */ }
  const load = (src) => new Promise((done) => { const im = new Image(); im.onload = () => done(im); im.onerror = () => done(null); im.src = src; });
  const line = (name, color) => load("data:image/svg+xml," + encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="240" height="240" fill="none" stroke="${color}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`));
  // The car is the highest streak badge the student holds, if any.
  const days = Math.max(0, ...state.me.badges.filter((b) => b.code.startsWith("streak")).map((b) => Number(b.code.slice(6))));
  const car = CARS.find((x) => x[0] === days);
  const [photo, driver, laurel, carPic] = await Promise.all([load("/static/img/podium.jpg"), load("/static/img/driver.webp"),
    line("laurel", "#ffd84a"), car ? load(`/static/img/${car[2]}.jpg`) : null]);
  const c = $("#share-canvas"), g = c.getContext("2d"), W = 1080;
  g.fillStyle = "#0b1026"; g.fillRect(0, 0, W, W);
  if (photo) {   // the podium photo fills the square, darkened so the words stay clear
    const k = Math.max(W / photo.width, W / photo.height), w = photo.width * k, h = photo.height * k;
    g.globalAlpha = 0.5; g.drawImage(photo, (W - w) / 2, (W - h) / 2, w, h); g.globalAlpha = 1;
  }
  const shade = g.createLinearGradient(0, 0, W, W);
  shade.addColorStop(0, "rgba(11,16,38,.78)"); shade.addColorStop(1, "rgba(27,37,82,.9)");
  g.fillStyle = shade; g.fillRect(0, 0, W, W);
  g.shadowColor = "#3de8ff"; g.shadowBlur = 40;  // glowing frame
  g.strokeStyle = "#3de8ff"; g.lineWidth = 6; g.strokeRect(40, 40, 1000, 1000);
  g.shadowBlur = 0;
  // Chequered strip along the bottom of the frame.
  for (let x = 0; x < 25; x++) for (let y = 0; y < 2; y++) { g.fillStyle = (x + y) % 2 ? "#eef2ff" : "#0b1026"; g.fillRect(43 + x * 39.76, 957 + y * 40, 39.76, 40); }
  if (driver) {  // the driver stands on the left, feet on the chequered strip
    const h = 800, w = driver.width * h / driver.height;
    g.save(); g.shadowColor = "rgba(61,232,255,.6)"; g.shadowBlur = 36; g.filter = "brightness(1.25)";
    g.drawImage(driver, 78, 957 - h, w, h); g.restore();
  }
  const CX = 690, MAXW = 640;   // the words sit in the right part, clear of the driver
  g.textAlign = "center"; g.direction = "rtl";
  const font = (w, s) => { g.font = `${w} ${s}px "IBM Plex Sans Arabic", Tahoma, sans-serif`; };
  const fit = (text, w, size, y, color, glow) => {
    do { font(w, size); size -= 4; } while (g.measureText(text).width > MAXW && size > 24);
    g.save(); if (glow) { g.shadowColor = color; g.shadowBlur = 28; }
    g.fillStyle = color; g.fillText(text, CX, y); g.restore();
  };
  if (laurel) g.drawImage(laurel, CX - 85, 95, 170, 170);
  fit("حصلت على لقب", 400, 44, 325, "#8e98c9");
  fit(title, 800, 100, 450, "#c6ff3d", true);
  fit(state.me.name, 800, 68, 570, "#ffffff");
  fit(`${num(correct)} إجابة صحيحة`, 600, 46, 655, "#ffd84a");
  fit(chapter, 400, 36, 715, "#8e98c9");
  if (carPic) {  // the car the student drives, in a gold frame
    const w = 250, h = 156, x = CX - w / 2, y = 745;
    g.save(); g.beginPath(); g.roundRect(x, y, w, h, 18); g.clip();
    const k = Math.max(w / carPic.width, h / carPic.height);
    g.drawImage(carPic, x + (w - carPic.width * k) / 2, y + (h - carPic.height * k) / 2, carPic.width * k, carPic.height * k); g.restore();
    g.strokeStyle = "#ffd84a"; g.lineWidth = 4; g.beginPath(); g.roundRect(x, y, w, h, 18); g.stroke();
    fit(`عربيته: ${car[1]}`, 600, 32, 935, "#ffd84a");
  } else fit("سباق الكيمياء", 700, 56, 860, "#3de8ff", true);
  g.textAlign = "right"; font(700, 34); g.fillStyle = "#3de8ff"; g.fillText("سباق الكيمياء", 1010, 100);
  $("#share-download").href = c.toDataURL("image/png");
}
async function shareSend() {
  const c = $("#share-canvas");
  const blob = await new Promise((done) => c.toBlob(done, "image/png"));
  const file = new File([blob], "chemistry-title.png", { type: "image/png" });
  if (navigator.canShare && navigator.canShare({ files: [file] })) {
    try { await navigator.share({ files: [file], title: "سباق الكيمياء" }); } catch (e) { /* the student closed the share sheet */ }
  } else {
    toast("المتصفح ده مش بيدعم المشاركة المباشرة. اضغط «تحميل الصورة» وابعتها من المعرض.");
  }
}

function lightOne(el) {
  for (const b of el.parentElement.querySelectorAll(".pick")) { b.classList.toggle("on", b === el); b.setAttribute("aria-pressed", b === el); }
}
// The first screen of each day, from the second day of use: three faces, and a message to the teacher if they like.
function viewRate() {
  app.innerHTML = `<div class="card rate-card" id="exp-card"><h2>إيه تجربتك مع التطبيق؟</h2>
    <div class="picks faces">${RATINGS.map(([v, label, face]) => pick("pickRating", v, `<i>${face}</i>${label}`, false)).join("")}</div>
    <label for="exp-text">رسالة للدكتور عبدالله <small class="muted">(اختياري)</small></label>
    <textarea id="exp-text" rows="4" maxlength="500" placeholder="اكتب له اللي نفسك تقوله"></textarea>
    <button class="btn big block" id="exp-send" data-action="sendExperience" disabled>ابعت</button>
    <button class="link fuel-later" data-action="skipExperience">مش دلوقتي</button></div>`;
}
async function endExperience(thanks) {
  await go(state.view);
  if (thanks) toast(thanks, "ok");
}

// ---------------------------------------------------------------- actions
const ACTIONS = {
  authTab: (el) => showAuth(el.dataset.tab),
  guest: () => api("/api/guest", {}).then(start).catch(fail),
  logout: async () => { stopPlayTimers(); state.play = null;
    // The next person on this device must not get this account's notifications.
    const sub = await pushSub().catch(() => null);
    if (sub) await api("/api/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => {});
    await api("/api/logout", {}).catch(() => {}); state.me = null; showAuth(); },
  closeModal,
  goFirst: () => go(state.me.role === "teacher" ? "teacher" : "play"),
  openToday: () => { state.board = "d"; go("boards"); },
  toggleSound: () => { clearInterval(crowdFade); soundOn = !soundOn; store.setItem("hg_sound", soundOn ? "on" : "off"); drawSoundButton(); if (soundOn) { unlockSound(); playChime(); if (crowd) crowd.volume = CROWD_VOL; } ambience(Boolean(state.play)); },
  windowSound,
  boardTab: (el) => { state.board = el.dataset.tab; viewBoards().catch(fail); },
  pickWinner: async () => {
    try { const w = await api("/api/teacher/goal/pick", {}); await viewTeacher(); toast(`الفايز: ${w.name}`, "gold"); } catch (e) { fail(e); }
  },
  unpickWinner: async (el) => {
    try { await api("/api/teacher/goal/unpick", { user_id: Number(el.dataset.id) }); await viewTeacher(); } catch (e) { fail(e); }
  },
  teacherTab: (el) => { state.teacherTab = el.dataset.tab; viewTeacher().catch(fail); },
  shareTitle: (el) => shareTitle(el).catch(fail),
  shareSend: () => shareSend().catch(fail),
  // Solving is one chapter at a time: no start before a chapter is picked.
  openStart: () => { if (!state.chapterId) return toast("اختار باب الأول، وبعدها دوس «ابدأ».", "bad"); unlockSound(); sfx("ignite", 0.4); state.startOpen = true; drawStart(); },
  startPractice: () => { if (!state.chapterId) return; unlockSound(); launch(() => startPlay("new")); },
  startTimed: () => { if (!state.chapterId) return; unlockSound(); gridStart(() => launch(() => startPlay("new", null, true))); },
  holdAuto,
  startMistakes: () => {
    const { picked } = mistakeScope();
    const filtered = state.mChapters.size || state.mOff.size;
    const pairs = [...new Set(picked.map((m) => topicKey(m.chapter_id, m.lesson)))].map((k) => { const i = k.indexOf("|"); return [Number(k.slice(0, i)), k.slice(i + 1)]; });
    startPlay("mistakes", { chapterId: 0, topics: filtered ? pairs : [], total: picked.length, base: 0 });
  },
  devDate: () => { const v = $("#dev-date").value; if (!v) return toast("اختار تاريخ الأول.", "bad"); devCall({ today: v }); },
  devReal: () => devCall({ today: "" }),
  devBatch: () => devCall({ reset_batch: true }),
  devFuelShow: () => (state.me.fuel.phrases.length ? showFuel("dev") : toast("مفيش جمل على الحساب ده. اكتب جملة من «بياناتي» الأول.", "bad")),
  fuelPreset: (el) => { const d = state.fuelDraft, i = d.indexOf(el.dataset.v); if (i >= 0) d.splice(i, 1); else d.push(el.dataset.v); viewFuel(); },
  fuelAdd: () => { const t = oneLine($("#fuel-text").value); if (!t) return toast("اكتب الجملة الأول.", "bad"); if (!state.fuelDraft.includes(t)) state.fuelDraft.push(t); viewFuel(); },
  fuelDrop: (el) => { state.fuelDraft.splice(Number(el.dataset.i), 1); viewFuel(); },
  toPlatform,
  phoneEdit: async () => { state.phoneEdit = true; await viewHome(); const i = $("#phone-form input"); if (i) i.focus(); },
  fuelEdit: () => { state.fuelDraft = null; viewFuel(); window.scrollTo(0, 0); },
  fuelCancel: () => { state.fuelDraft = null; go("home"); },
  fuelSave: async () => {
    const list = [...state.fuelDraft], typed = oneLine(($("#fuel-text") || {}).value);
    if (typed && !list.includes(typed)) list.push(typed);
    try {
      await api("/api/fuel", { phrases: list });
      state.fuelDraft = null;
      toast(list.length ? "اتحطوا في الشنطة." : "الشنطة فاضية دلوقتي.", "ok");
      await go("home");
    } catch (e) { fail(e); }
  },
  devOff: async () => { await devCall({ today: "" }); store.removeItem(DEV_STORE); drawDevBar(); toast("اتقفل وضع المطوّر على الجهاز ده."); },
  planTick,
  pickBatch: (el) => { state.batchPick = el.dataset.v; viewBatch(); },
  confirmBatch: async (el) => {
    el.disabled = true;
    try { await api("/api/batch", { batch: state.batchPick }); state.batchPick = ""; await go(state.view === "plan" ? "plan" : rootView()); } catch (e) { el.disabled = false; fail(e); }
  },
  findStudent: async () => {
    const box = $("#st-list");
    try {
      const rows = await api("/api/teacher/students?q=" + encodeURIComponent($("#st-q").value));
      state.batchList = state.batchList || (await api("/api/teacher/overview")).camp.filter((b) => b.id);
      box.innerHTML = rows.length ? rows.map((s) => `<div class="st-row"><div><b>${esc(s.name)}</b> <small class="muted" dir="ltr">${esc(s.phone || "")}</small><small class="muted"> · ${esc(s.batch_label)}</small>${fuelSay(s.fuel)}</div>
        <div class="picks three">${state.batchList.map((b) => pick("setBatch", b.id, esc(b.label), b.id === s.batch, `data-id="${s.id}"`)).join("")}</div></div>`).join("")
        : `<p class="muted">مفيش طالب بالاسم أو الرقم ده.</p>`;
    } catch (e) { fail(e); }
  },
  setBatch: async (el) => {
    try { await api(`/api/teacher/students/${el.dataset.id}/batch`, { batch: el.dataset.v }); toast("اتغيرت دفعة الطالب.", "ok"); await ACTIONS.findStudent(); } catch (e) { fail(e); }
  },
  lockChapter: async (el) => {
    try { await api(`/api/teacher/chapters/${el.dataset.id}`, { locked: el.dataset.locked !== "1" }); await refreshMe(); await viewTeacher(); } catch (e) { fail(e); }
  },
  nextQuestion: (el) => { el.disabled = true; el.classList.add("going"); loadQuestion().catch(fail); },
  answer: (el) => {
    const p = state.play;
    if (!p || !p.question || p.result || p.expired) return;
    const q = p.question, key = unseal(q), took = Date.now() - p.shownAt, before = p.combo;
    p.chosen = Number(el.dataset.k);
    unlockSound(); stopPlayTimers();
    const right = p.chosen === key.c;
    // Only new questions move the run of right answers; going over mistakes leaves it as it is.
    if (p.source !== "mistakes") p.combo = right ? p.combo + 1 : 0;
    const r = { correct: right, correct_choice: key.c, explanation: key.e, equations: key.q, points: 0, events: [],
      today_answers: ++state.me.today_answers, daily_goal: state.me.daily_goal };
    p.result = r; p.done += 1; p.right += right ? 1 : 0;
    const save = inOrder(() => saveAnswer({ question_id: q.id, choice: p.chosen, timed: p.timed, tag: `${q.id}-${Date.now()}` }));
    fetchAhead(p);
    // In a timed run the quickest right answer so far is the purple one, like a fastest lap.
    p.fastNow = Boolean(p.timed && right && (!p.bestMs || took < p.bestMs));
    if (p.fastNow) { p.bestMs = took; p.log = p.log.map((x) => (x === "fast" ? "ok" : x)); }
    p.log.push(p.fastNow ? "fast" : right ? "ok" : "no");
    p.wrongRun = right ? 0 : (p.wrongRun || 0) + 1;
    if (state.me.fuel && p.wrongRun >= state.me.fuel.wrong_run) { p.wrongRun = 0; showFuel("wrong"); }
    if (right) playChime(p.combo); else if (p.chosen !== -1) sfx("honk", 0.07);
    if (gearOf(p.combo) > gearOf(before)) sfx("shift", 0.35);
    if (p.log.length % LAP === 0) {
      const lap = p.log.slice(-LAP).filter((x) => x === "ok" || x === "fast").length;
      toast(`لفة ${num(p.lapBase + p.log.length / LAP)}: ${num(lap)} صح من ${num(LAP)}`);
    }
    // A right answer moves on by itself after a short wait; a wrong one waits for the student to read why.
    if (right) {
      p.auto = true;
      autoNext = setTimeout(() => { if (state.play === p && p.auto && p.result === r) loadQuestion().catch(fail); }, AUTO_NEXT_MS);
    }
    drawPractice();
    save.then((saved) => {
      if (saved.repeat || !state.me) return;
      Object.assign(r, { points: saved.points, events: saved.events, today_answers: saved.today_answers, daily_goal: saved.daily_goal });
      if (state.play === p && p.result === r) fillResult(r);
      const shown = saved.events.filter((ev) => ["badge", "title", "goal"].includes(ev.kind));
      shown.forEach((ev) => {
        const code = ev.code || "";
        if (code.startsWith("streak") && celebrateCar(Number(code.slice(6)))) return;
        const cup = code.startsWith("combo") && COMBOS.find((x) => x[0] === Number(code.slice(5)));
        toast(cup ? `كاس جديد: ${cup[1]} (${num(cup[0])} صح ورا بعض)` : ev.text, "gold");
      });
      if (shown.some((ev) => ev.kind !== "goal")) playFanfare(0.75);
      const earned = saved.events.find((ev) => ev.kind === "rank");
      if (earned) cheerRank(earned);
    }).catch(fail);
  },
  shutChapter: (el) => {
    const c = state.me.chapters.find((x) => x.id === Number(el.dataset.v)), say = SHUT_SAY + (c && c.opens ? ` الباب هيفتح ${c.opens}.` : "");
    if (![...$("#toasts").children].some((t) => t.textContent === say)) toast(say, "gold");   // many taps, one message
  },
  // One chapter at a time: picking another one drops the first and its topics.
  pickChapter: (el) => { const id = Number(el.dataset.v); state.chapterId = state.chapterId === id ? 0 : id; state.topics.clear(); drawPlayPicks();
    if (!state.chapterId && state.startOpen) { state.startOpen = false; drawStart(); } },
  toggleTopic: (el) => { const k = el.dataset.v; if (!state.topics.delete(k)) state.topics.add(k); drawPlayPicks(); },
  toggleNumbers: () => { state.showNumbers = !state.showNumbers; viewHome().catch(fail); },
  toggleMChapter: (el) => { const id = Number(el.dataset.v); if (!state.mChapters.delete(id)) { state.mChapters.add(id); for (const m of state.mList) if (m.chapter_id === id) state.mOff.delete(topicKey(m.chapter_id, m.lesson)); }
    drawMistakes(false); },
  toggleMTopic: (el) => { const k = el.dataset.v; if (!state.mOff.delete(k)) state.mOff.add(k); drawMistakes(false); },
  mAll: () => { state.mOff.clear(); drawMistakes(false); },
  mNone: () => { for (const m of mistakeScope().inChapters) state.mOff.add(topicKey(m.chapter_id, m.lesson)); drawMistakes(false); },
  pause: () => { holdAuto(); showFuel("pause", ACTIONS.pauseMenu); },
  pauseMenu: () => { modal(`<h3>هكمّل بعد…</h3><div class="picks col">${[["soon", "ما أعمل حاجة وأرجع على طول"], ["tomorrow", "بكره"], ["video", "ما أشوف الفيديو تاني الأول"], ["mirrors", "ما أعدّل المرايات بس"]].map(([why, label]) =>
    `<button class="btn ghost block" data-action="setPause" data-v="${why}">${label}</button>`).join("")}</div>
    <p class="muted" style="margin:10px 0 0">أو فكّرني بعد:</p>
    <div class="picks three">${REMIND.map(([m, label]) => `<button class="btn ghost" data-action="setPause" data-v="timer" data-min="${m}">${label}</button>`).join("")}</div>
    <button class="link" data-action="closeModal">إلغاء</button>`); },
  setPause: (el) => {
    const p = state.play, why = el.dataset.v, mins = Number(el.dataset.min || 0);
    if (why === "mirrors") { closeModal(); toast("انجز يا خفيف", "dark"); return; }   // a joke choice: no pause, back to the question
    // "Tomorrow" comes due at the start of the next day; the other two have no set time.
    const next = new Date(); next.setHours(24, 0, 0, 0);
    if (!p) return closeModal();
    const chapter = state.me.chapters.find((c) => c.id === p.chapterId);
    const label = p.source === "mistakes" ? "أخطائي" : (chapter ? chapter.name : "كل الأبواب") + (p.topics.length ? ` · ${num(p.topics.length)} موضوع` : "");
    store.setItem(pauseKey(), JSON.stringify({ source: p.source, chapterId: p.chapterId, topics: p.topics, total: p.total,
      base: p.base + p.done, timed: p.timed, log: p.log.slice(Math.floor(p.log.length / LAP) * LAP), lapBase: p.lapBase + Math.floor(p.log.length / LAP), bestMs: p.bestMs, label, why, until: why === "tomorrow" ? next.getTime() : why === "timer" ? Date.now() + mins * 60000 : null }));
    closeModal(); stopPlayTimers(); state.play = null;
    if (why === "timer") {
      api("/api/reminder", { minutes: mins }).then((r) => { state.me.reminder_at = r.reminder_at; }).catch(fail);
      toast(state.pushOn ? "اتحفظ مكانك، وهيوصلك إشعار في ميعادك." : store.locked ? "اتحفظ مكانك. هتلاقي «كمّل» لما ترجع من درس المنصة." : "اتحفظ مكانك. فعّل الإشعارات من «بياناتي» عشان التذكير يوصلك والتطبيق مقفول.");
    } else toast("اتحفظ مكانك. هتلاقي «كمّل» في صفحة حل.");
    go("play");
  },
  dropPause: () => { store.removeItem(pauseKey()); viewPlay().catch(fail); },
  resumePause: () => {
    const saved = loadPause();
    if (!saved) return viewPlay().catch(fail);
    if (state.me.chapters.some((c) => c.id === saved.chapterId && c.locked)) return toast(SHUT_SAY, "gold");
    store.removeItem(pauseKey());
    if (saved.source !== "mistakes") { state.chapterId = saved.chapterId; state.topics = new Set(saved.topics.map(([c, l]) => topicKey(c, l))); }
    startPlay(saved.source, saved, Boolean(saved.timed));
  },
  reportQuestion: (el) => {
    holdAuto();
    modal(`<h3>بلّغ عن خطأ</h3><p class="muted">اكتب إيه الغلط (الإجابة، الصياغة، خطأ كتابي…) وهيوصل للمدرس.</p>
      <textarea id="report-note" rows="4" maxlength="500"></textarea>
      <button class="btn block" data-action="sendReport" data-id="${el.dataset.id}" data-sure="1">إرسال</button>
      <button class="btn ghost block" data-action="sendReport" data-id="${el.dataset.id}" data-sure="0">مش متأكد إنه خطأ</button>
      <button class="link" data-action="closeModal">إلغاء</button>`);
  },
  sendReport: async (el) => {
    try { await api("/api/report", { question_id: Number(el.dataset.id), note: $("#report-note").value, sure: el.dataset.sure !== "0" }); closeModal(); toast("شكرًا! البلاغ وصل للمدرس."); }
    catch (e) { fail(e); }
  },
  // One lit choice at a time, without redrawing: what the student typed stays in place.
  pickRating: (el) => { lightOne(el); $("#exp-send").disabled = false; }, pickFbKind: (el) => lightOne(el),
  openFeedback: () => modal(`<h3>اكتب لنا</h3><p class="muted">رسالتك بتوصل للمدرس مباشرة.</p>
    <div class="picks three" id="fb-kinds">${FB_KINDS.map(([k, label], i) => pick("pickFbKind", k, label, i === 0)).join("")}</div>
    <textarea id="fb-text" rows="4" maxlength="500" placeholder="اكتب اقتراحك أو المشكلة اللي قابلتك"></textarea>
    <button class="btn block" data-action="sendFeedback">ابعت</button>
    <button class="link" data-action="closeModal">إلغاء</button>`),
  sendFeedback: async () => {
    try { await api("/api/feedback", { kind: $("#fb-kinds .pick.on").dataset.v, text: $("#fb-text").value }); closeModal(); toast("شكرًا! رسالتك وصلت للمدرس."); }
    catch (e) { fail(e); }
  },
  sendExperience: async (el) => {
    el.disabled = true;   // one tap, one message
    try {
      await api("/api/feedback", { kind: "rating", rating: Number($("#exp-card .pick.on").dataset.v), text: $("#exp-text").value });
      await endExperience("شكرًا! رأيك وصل للدكتور عبدالله.");
    } catch (e) { el.disabled = false; fail(e); }
  },
  devRate: () => viewRate(),
  // Each tap shows the next celebration: star, rocket, crown, diamond, then a title.
  devRank: () => {
    const at = [210, 250, 300, 350, 400][state.devRank = ((state.devRank ?? -1) + 1) % 5], title = state.me.ranks.find((r) => r[0] === at);
    cheerRank({ at, title: title ? title[1] : "", sign: title ? "" : state.me.rank_signs.find((s) => s[0] === at - 200)[1] });
  },
  skipExperience: async () => {
    try { await api("/api/feedback", { kind: "rating", rating: null }); await endExperience(""); } catch (e) { fail(e); }
  },
  closeFeedback: async (el) => {
    try { await api(`/api/teacher/feedback/${el.dataset.id}`, {}); await viewTeacher(); } catch (e) { fail(e); }
  },
  pushOn: async () => { try { await enablePush(); toast("الإشعارات اتفعّلت على الجهاز ده.", "gold"); } catch (e) { fail(e); } redrawPush(); },
  pushOff: async () => {
    try { const sub = await pushSub(); if (sub) { await api("/api/push/unsubscribe", { endpoint: sub.endpoint }); await sub.unsubscribe(); } state.pushOn = false; }
    catch (e) { fail(e); }
    redrawPush();
  },
  remind: (el) => setReminder(Number(el.dataset.min)),
  remindOther: () => { $("#remind-other").hidden = false; $("#remind-min").focus(); },
  remindCustom: () => { const m = Math.round(Number($("#remind-min").value)); return m > 0 ? setReminder(m) : toast("اكتب عدد الدقايق الأول، مثلًا 30.", "bad"); },
  sendBroadcast: async () => {
    const text = $("#bc-text").value.trim();
    if (!confirm(`الرسالة دي هتتبعت لكل الطلبة ومش هينفع تتسحب:\n\n${text}\n\nأبعتها؟`)) return;
    try { const r = await api("/api/teacher/broadcast", { text }); toast(`اتبعتت لـ ${num(r.students)} طالب.`, "gold"); await viewTeacher(); } catch (e) { fail(e); }
  },
  // What the gear sign is for; one message at a time however often it is pressed.
  gearInfo: () => {
    if ($("#toasts .gear-note")) return;
    toast("ده الغيار: بيعلى كل ما تجاوب صح ورا بعض لحد الغيار الرابع، وبيرجع للأول مع أول غلطة. للحماس بس، مش بيغيّر نقطك.", "dark gear-note", 3000);   // short on purpose: a second press shows it again
  },
  closeReport: async (el) => {
    if (el.dataset.disable && !confirm("إيقاف السؤال هيخفيه من كل الطلاب. متأكد؟")) return;
    try { await api(`/api/teacher/reports/${el.dataset.id}`, { disable_question: Boolean(el.dataset.disable) }); await viewTeacher(); } catch (e) { fail(e); }
  },
};

// total/base feed the progress line: questions in the chosen scope, and how many were finished before this run.
function startPlay(source, saved = null, timed = false) {
  const chapterId = saved ? saved.chapterId : state.chapterId, topics = saved ? saved.topics : chosenTopics();
  let total = saved ? saved.total : 0, base = saved ? saved.base : 0;
  if (!saved) {
    const keys = new Set(topics.map(([c, l]) => topicKey(c, l)));
    for (const c of state.topicList) for (const t of c.topics) {
      if (keys.size ? keys.has(topicKey(c.id, t.lesson)) : (!chapterId || c.id === chapterId)) { total += t.total; base += t.done; }
    }
  }
  stopPlayTimers();
  state.play = { source, chapterId, topics, total, base, timed, seen: [], done: 0, right: 0, combo: state.me.combo, question: null, result: null,
    expired: false, auto: false, endsAt: 0, log: saved && saved.log ? saved.log : [], bestMs: (saved && saved.bestMs) || 0, fastNow: false, lapBase: (saved && saved.lapBase) || 0 };
  state.view = source === "mistakes" ? "mistakes" : "play";
  syncHistory();
  drawShell(); window.scrollTo(0, 0);
  warmSounds();
  loadQuestion().catch(fail);
}

// Remember which chapters have their sections open, so coming back to the page finds them the same.
app.addEventListener("toggle", (e) => {
  const id = Number(e.target.dataset.sections);
  if (id) state.openSections[e.target.open ? "add" : "delete"](id);
}, true);

const VIEWS = { home: viewHome, play: viewPlay, plan: viewPlan, mistakes: viewMistakes, boards: viewBoards, notifications: viewNotifications, teacher: viewTeacher };

// The lesson opens the app at #p=PASS&n=NAME. In the locked frame that address stays, so a reload signs in again.
async function enterFromPlatform() {
  const from = new URLSearchParams(location.hash.slice(1));
  if (!from.get("p")) return;
  const { token } = await api("/api/platform/enter", { pass: from.get("p"), name: from.get("n") || "" });
  if (store.locked) bearer = token;
  else history.replaceState(null, "", location.pathname);
}

async function start() {
  state.fuelDraft = null;
  try { await enterFromPlatform(); } catch (e) { return showReopen(e.message); }
  try { await refreshMe(); } catch (e) { return store.locked ? showReopen() : showAuth(); }
  if (store.locked) { store.fill(state.me.kept); soundOn = store.getItem("hg_sound") !== "off"; drawSoundButton(); }
  await syncPush();
  go(state.me.role === "teacher" ? "teacher" : "play");
}
// Tell the student once when the time they chose for coming back has arrived.
setInterval(() => {
  if (!state.me || state.me.role === "teacher") return;
  const p = loadPause();
  if (!p || !p.until || p.told || Date.now() < p.until) return;
  store.setItem(pauseKey(), JSON.stringify({ ...p, told: true }));
  toast("ميعاد رجوعك للحل جه. دوس «كمّل» في صفحة حل.", "gold");
  if (state.view === "play" && !state.play) viewPlay().catch(fail);
}, 30000);
start();
