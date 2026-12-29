"use strict";
const $ = (sel, root = document) => root.querySelector(sel);
const app = $("#app");
const state = { me: null, view: "play", chapterId: 0, board: "d", teacherTab: "overview", play: null, exam: null,
  topics: new Set(), topicList: [], examOpen: false, examSize: 10, showNumbers: false,
  mList: [], mChapters: new Set(), mOff: new Set() };

// ---------------------------------------------------------------- helpers
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// Formulas and numbers are written left to right inside Arabic text.
const SUP = "\\u2070\\u00b9\\u00b2\\u00b3\\u2074-\\u207b", SUB = "\\u2080-\\u208b\\u2099";
const LTR = new RegExp(
  `[A-Za-z0-9${SUP}${SUB}\\[(+\\-\\u2212][A-Za-z0-9${SUP}${SUB}+\\-\\u2212=\\u2192\\u21cc()\\[\\]\\u00b0\\u00d7\\u00f7/\\u00b7.,:\\u221a ]*[A-Za-z0-9${SUP}${SUB}\\])\\u00b0]|[A-Za-z0-9]`, "g");
function fmt(text) {
  text = String(text ?? "");
  let out = "", last = 0;
  for (const m of text.matchAll(LTR)) {
    out += esc(text.slice(last, m.index)) + `<bdi dir="ltr">${esc(m[0])}</bdi>`;
    last = m.index + m[0].length;
  }
  return out + esc(text.slice(last));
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
  const colors = ["#0f766e", "#c26a00", "#1f6fd1", "#8a5a2b"];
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

async function api(path, body) {
  let res;
  try {
    res = await fetch(path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch (e) {
    throw new Error(`تعذّر الاتصال بالسيرفر (${location.host}). اتأكد إن الإنترنت شغال وحاول تاني.`);
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (res.status === 401 && state.me) { state.me = null; showAuth(); }
  if (!res.ok) {
    throw new Error((data && data.detail) || `السيرفر رجّع خطأ رقم ${res.status} عند طلب ${path}. بلّغ المدرس بالرقم ده.`);
  }
  return data;
}

function toast(text, kind = "") {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.textContent = text;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), 4200);
}
const fail = (e) => toast(e.message, "bad");

// ---------------------------------------------------------------- sound
let audioCtx = null;
let soundOn = localStorage.getItem("hg_sound") !== "off";
function drawSoundButton() { const b = $("#sound-btn"); if (b) { b.textContent = soundOn ? "🔊" : "🔇"; b.title = soundOn ? "إيقاف الصوت" : "تشغيل الصوت"; } }
// Browsers only allow sound after a tap, so the audio context is prepared inside the tap itself.
function unlockSound() {
  if (!soundOn) return;
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") audioCtx.resume();
  } catch (e) { audioCtx = null; }
}
function playChime() {
  if (!soundOn || !audioCtx) return;
  const t0 = audioCtx.currentTime + 0.02;
  [[1046.5, 0], [1318.5, 0.09], [1568, 0.18], [2093, 0.27]].forEach(([freq, at], i) => {
    const osc = audioCtx.createOscillator(), gain = audioCtx.createGain();
    osc.type = i === 3 ? "sine" : "triangle";
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, t0 + at);
    gain.gain.exponentialRampToValueAtTime(0.22, t0 + at + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + at + (i === 3 ? 0.6 : 0.28));
    osc.connect(gain).connect(audioCtx.destination);
    osc.start(t0 + at); osc.stop(t0 + at + 0.65);
  });
}

function modal(html) { const m = $("#modal"); m.innerHTML = `<div class="box">${html}</div>`; m.hidden = false; }
function closeModal() { $("#modal").hidden = true; $("#modal").innerHTML = ""; }
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

function chapterOptions(selected, allLabel = "كل الأبواب") {
  return `<option value="0">${allLabel}</option>` + state.me.chapters.map((c) =>
    `<option value="${c.id}" ${c.id === Number(selected) ? "selected" : ""}>${esc(c.name)}</option>`).join("");
}

// ---------------------------------------------------------------- shell
// Racing icons live in web/icons (one consistent set); ic("car") gives the <img> for one.
const ic = (name, cls = "") => `<img class="ic ${cls}" src="/static/icons/${name}.svg" alt="" draggable="false">`;
const pageHead = (icon, title, sub = "") => `<div class="page-head">${ic(icon, "lg")}<div><h2>${title}</h2>${sub ? `<p class="muted">${sub}</p>` : ""}</div></div>`;
// A progress bar drawn as a race track: the car sits at the percentage and the finish flag is at the end.
const track = (pct, cls = "") => `<div class="track ${cls}"><i style="width:${pct}%"></i><span class="car" style="--p:${pct}%">${ic("car")}</span></div>`;
const STUDENT_NAV = [["play", "wheel", "حل"], ["mistakes", "pitstop", "أخطائي"], ["boards", "podium", "الشرف"], ["home", "helmet", "بياناتي"]];
const TEACHER_NAV = [["teacher", "clipboard", "التقرير"], ["boards", "podium", "الشرف"]];

function drawShell() {
  $("#topbar").hidden = false;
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

async function refreshMe() { state.me = await api("/api/me"); }

async function go(view) {
  if (state.exam && state.exam.running && view !== "exam") {
    if (!confirm("لو خرجت دلوقتي الامتحان هيتلغي ومش هيتحسب. تخرج؟")) return;
    stopExamTimer();
    state.exam = null;
  }
  state.view = view;
  window.scrollTo(0, 0);
  try {
    if (view !== "play-run") await refreshMe();
    drawShell();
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

// ---------------------------------------------------------------- auth
function showAuth(tab = "login", error = "") {
  $("#topbar").hidden = true; $("#nav").hidden = true;
  const reg = tab === "register";
  app.innerHTML = `<div class="auth">
    <div class="auth-hero"><div class="auth-art">${ic("flags")}${ic("car")}</div>
      <h1>تحدي الكيمياء</h1>
      <p class="sub">حل أسرع، اتقدّم في الترتيب، واكسب لقب الباب</p></div>
    <div class="card">
      <div class="tabs fill">
        <button class="${reg ? "" : "on"}" data-action="authTab" data-tab="login">دخول</button>
        <button class="${reg ? "on" : ""}" data-action="authTab" data-tab="register">حساب جديد</button>
      </div>
      ${error ? `<div class="error">${esc(error)}</div>` : ""}
      <form id="auth-form">
        ${reg ? `<label>الاسم (ثنائي على الأقل) — هيظهر في لوحة الشرف</label><input type="text" name="name" maxlength="40" required autocomplete="name">` : ""}
        <label>رقم الموبايل</label><input type="tel" name="phone" inputmode="numeric" placeholder="01xxxxxxxxx" required autocomplete="tel" dir="ltr">
        <label>كلمة السر${reg ? " (6 حروف أو أرقام على الأقل)" : ""}</label><input type="password" name="password" required autocomplete="${reg ? "new-password" : "current-password"}" dir="ltr">
        <button class="btn block">${reg ? "إنشاء الحساب" : "دخول"}</button>
      </form>
    </div></div>`;
  $("#auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    try {
      await api(reg ? "/api/register" : "/api/login", data);
      await start();
    } catch (err) { showAuth(tab, err.message); }
  });
}

// ---------------------------------------------------------------- my data
function rankLine(r, label) {
  if (!r.rank) return `<p><b>${label}:</b> لسه ما حلّتش أسئلة جديدة صح. ابدأ دلوقتي وادخل اللوحة!</p>`;
  const tail = r.above
    ? `فاضلك <b>${num(r.above.need)}</b> ${r.above.need === 1 ? "إجابة صحيحة" : "إجابات صحيحة"} وتعدّي <b>${esc(r.above.name)}</b>`
    : `أنت المتصدر ${ic("medal", "sm")} حافظ على مكانك`;
  return `<p><b>${label}:</b> ترتيبك <b>${num(r.rank)}</b> بـ ${num(r.correct)} إجابة صحيحة — ${tail}</p>`;
}

async function viewHome() {
  const me = state.me;
  const pct = Math.min(100, Math.round(100 * me.today_answers / me.daily_goal));
  const titles = me.chapters.filter((c) => c.holds_title);
  const goalText = me.goal_met_today
    ? "عدّيت خط نهاية اليوم ✅ كمّل وزوّد ترتيبك"
    : `فاضل ${num(me.daily_goal - me.today_answers)} سؤال وتحقق هدف اليوم`;
  const streakHint = me.next_streak_badge
    ? `الوسام الجاي عند ${num(me.next_streak_badge)} يوم متتالي`
    : "جمعت كل أوسمة الأيام المتتالية!";
  // The numbers stay folded away until the student asks for them.
  const numbers = !state.showNumbers ? "" : `
    <div class="stats">
      <div class="stat">${ic("flags")}<b>${num(me.solved)}</b><span>سؤال محلول صح</span></div>
      <div class="stat">${ic("pin-flag")}<b>${me.accuracy === null ? "—" : num(me.accuracy) + "٪"}</b><span>الدقة من أول محاولة</span></div>
      <div class="stat">${ic("piston")}<b>${num(me.combo)}</b><span>صح متتالية الآن (أفضل ${num(me.best_combo)})</span></div>
      <div class="stat">${ic("cone")}<b>${num(me.mistakes)}</b><span>في أخطائي</span></div>
    </div>
    <div class="card"><h3>${ic("track")}حلبات الأبواب</h3>${me.chapters.map((c) => {
      const p = c.total ? Math.round(100 * c.correct / c.total) : 0;
      return `<div class="chapter">
        <div class="row"><span class="grow">${esc(c.name)}</span><b>${num(p)}٪</b></div>
        ${track(p, "slim")}
        <div class="row wrap"><span class="muted grow">${num(c.correct)} من ${num(c.total)} سؤال${c.mistakes ? ` · ${num(c.mistakes)} في الأخطاء` : ""}</span>
        <button class="btn small ghost" data-go="play" data-chapter="${c.id}">${c.correct || c.mistakes ? "يلا نكمل حل" : "ابدأ حل"}</button></div></div>`;
    }).join("")}</div>`;
  app.innerHTML = `
    <div class="card hero">
      <div class="hero-top">${ic("helmet", "xl")}<div class="grow"><span class="hero-kicker">المتسابق</span><h2>${esc(me.name)}</h2></div>
        <div class="hero-streak">${ic("speedometer")}<b>${num(me.streak)}</b><small>يوم متتالي</small></div></div>
      <div class="row" style="justify-content:space-between"><span>سباق اليوم</span><b>${num(me.today_answers)} / ${num(me.daily_goal)}</b></div>
      ${track(pct)}
      <p class="muted">${goalText} · ${streakHint}</p>
    </div>
    <div class="card rank-card"><h3>${ic("podium")}ترتيبك في السباق</h3>${rankLine(me.rank_today, "النهاردة")}${rankLine(me.rank_week, "الأسبوع ده")}</div>
    ${titles.length ? `<div class="card"><h3>${ic("laurel")}ألقابك</h3>${titles.map((c) => `
      <div class="row" style="margin-top:6px"><span class="chip gold grow">${esc(c.title)}</span>
      <button class="btn small gold" data-action="shareTitle" data-title="${esc(c.title)}" data-chapter="${esc(c.name)}" data-correct="${c.correct}">شارك اللقب</button></div>`).join("")}</div>` : ""}
    <button class="btn ghost block fold" data-action="toggleNumbers" aria-expanded="${Boolean(state.showNumbers)}">${ic("speedometer")}أرقامي<span class="caret">${state.showNumbers ? "▴" : "▾"}</span></button>
    ${numbers}
    <div class="card"><h3>${ic("medal")}الأوسمة</h3>${me.badges.length
      ? `<div class="badges">${me.badges.map((b) => `<span class="chip gold">${ic("medal", "sm")}${esc(b.label)}</span>`).join("")}</div>`
      : `<p class="muted">لسه مفيش أوسمة. حقق هدف اليوم ${num(3)} أيام متتالية، أو جاوب ${num(5)} أسئلة جديدة صح ورا بعض.</p>`}</div>`;
}

// ---------------------------------------------------------------- choosing what to solve
// A chosen topic is remembered as "chapterId|lesson".
const topicKey = (chapterId, lesson) => `${chapterId}|${lesson}`;
function chosenTopics() {
  return [...state.topics].map((k) => { const i = k.indexOf("|"); return [Number(k.slice(0, i)), k.slice(i + 1)]; });
}
// Every choice in the app is the same control: a dim button that lights up when picked.
const pick = (action, value, label, on, more = "") =>
  `<button class="pick ${on ? "on" : ""}" data-action="${action}" data-v="${esc(value)}" aria-pressed="${Boolean(on)}" ${more}>${label}</button>`;
// "أولًا: ..." keeps only what follows the ordinal, so the button stays short.
const shortLesson = (lesson) => { const cut = lesson.indexOf(": "); return cut > 0 && cut < 14 ? lesson.slice(cut + 2) : lesson; };
function chapterPick(action, c, on, more = "") {
  const cut = c.name.indexOf(": ");
  const label = cut > 0 ? `<b>${esc(c.name.slice(0, cut))}</b><small>${esc(c.name.slice(cut + 2))}</small>` : `<b>${esc(c.name)}</b>`;
  return pick(action, c.id, label, on, more);
}

function drawPlayPicks() {
  const box = $("#play-picks");
  if (!box) return;
  const chapter = state.topicList.find((c) => c.id === state.chapterId);
  let topics = `<p class="muted">اختار باب تظهر موضوعاته، أو دوس «ابدأ» وحل من كل الأبواب.</p>`;
  if (state.chapterId) {
    topics = !chapter ? `<p class="muted">جارٍ تحميل الموضوعات…</p>` : chapter.topics.map((t) => {
      const key = topicKey(chapter.id, t.lesson);
      return pick("toggleTopic", key, esc(shortLesson(t.lesson)), state.topics.has(key), `title="${esc(t.lesson)}"`);
    }).join("");
  }
  box.innerHTML = `<div class="picks four">${state.me.chapters.map((c) => chapterPick("pickChapter", c, c.id === state.chapterId)).join("")}</div>
    <div class="picks topics-area">${topics}</div>`;
}
function drawExamBox() {
  const box = $("#exam-box");
  if (!box) return;
  box.hidden = !state.examOpen;
  if (!state.examOpen) return;
  box.innerHTML = `<p class="muted">وضع الامتحان بوقت محدد (دقيقة لكل سؤال)، والأسئلة كلها في صفحة واحدة مش سؤال سؤال، والنتيجة في الآخر.</p>
    <div class="picks three">${state.me.exam_sizes.map((n) => pick("pickExamSize", n, `<b>${num(n)}</b><small>سؤال</small>`, n === state.examSize)).join("")}</div>
    <button class="btn block gold" data-action="startExam">ابدأ الامتحان</button>`;
}

// A paused run is kept on this device, so the student can come back to the same choice later.
const pauseKey = () => `hg_pause_${state.me.id}`;
function loadPause() { try { return JSON.parse(localStorage.getItem(pauseKey())); } catch (e) { return null; } }
function pauseCard(p) {
  const due = p.until && Date.now() >= p.until;
  const when = !p.until ? "هتكمّل بعد ما تخلص الفيديو" : due ? "ميعادك جه، يلا نكمل"
    : `هتكمّل الساعة ${new Date(p.until).toLocaleTimeString("ar-EG", { hour: "numeric", minute: "2-digit" })}`;
  return `<div class="card paused ${due ? "due" : ""}"><div class="row"><div class="grow"><b>واقف مؤقتًا</b><p class="muted">${esc(p.label)} · ${when}</p></div>
    <button class="btn" data-action="resumePause">كمّل</button><button class="link" data-action="dropPause" title="إلغاء التوقف">✕</button></div></div>`;
}

async function viewPlay() {
  const paused = loadPause();
  app.innerHTML = `${paused ? pauseCard(paused) : ""}
    <div class="card"><h2>${ic("track")}اختر الحلبة</h2><div id="play-picks"></div>
      <div class="row start-row"><button class="btn big grow" data-action="startPractice">ابدأ</button>
        <button class="link" data-action="toggleExam">وضع الامتحان</button></div>
      <div id="exam-box" hidden></div></div>`;
  drawPlayPicks(); drawExamBox();
  state.topicList = await api("/api/topics");
  // Only topics of the chosen chapter may stay picked: others would silently widen the choice.
  const known = new Set(state.topicList.flatMap((c) => c.topics.map((t) => topicKey(c.id, t.lesson))));
  for (const k of [...state.topics]) if (!known.has(k) || !k.startsWith(state.chapterId + "|")) state.topics.delete(k);
  drawPlayPicks();
}

// ---------------------------------------------------------------- solving, one question at a time
async function loadQuestion() {
  const p = state.play;
  const data = await api("/api/question/next", { chapter_id: p.chapterId, source: p.source, exclude: p.seen, topics: p.topics });
  p.question = data.question;
  p.result = null;
  if (p.question) p.seen.push(p.question.id);
  drawPractice();
}

function drawPractice() {
  const p = state.play, q = p.question;
  const back = p.source === "mistakes" ? "mistakes" : "play";
  const header = `<div class="row" style="margin-bottom:10px"><button class="btn small ghost" data-go="${back}">→ رجوع</button>
    <span class="grow muted">اتحل ${num(p.done)} · صح ${num(p.right)}${p.combo > 1 ? ` · <span class="combo">${ic("piston", "sm")}${num(p.combo)} متتالية</span>` : ""}</span>
    <span class="counter ${p.justCounted ? "bump" : ""}" title="رصيدك اليوم في لوحة الشرف">${ic("trophy", "sm")}<b>${num(p.score)}</b><small>اليوم</small>${p.justCounted ? `<i class="plus-one">+1</i>` : ""}</span></div>`;
  p.justCounted = false;
  // How much of the chosen questions is finished, drawn as a line and not as text.
  const finished = Math.min(p.total, p.base + p.done);
  const bar = p.total ? `<div class="progress" role="progressbar" aria-valuemin="0" aria-valuemax="${p.total}" aria-valuenow="${finished}"
    aria-label="خلصت ${finished} من ${p.total} سؤال"><i style="width:${100 * finished / p.total}%"></i></div>` : "";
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
    return `<button class="opt ${cls}" data-action="answer" data-k="${o.k}" ${r || p.busy ? "disabled" : ""}>${optBody(o.text, o.graph)}</button>`;
  }).join("");
  let feedback = "";
  if (r) {
    feedback = `<div class="feedback ${r.correct ? "ok" : "bad"}"><h3>${r.correct ? "✅ إجابة صحيحة" : "❌ إجابة خاطئة"}</h3>
      ${r.explanation ? `<p>${fmt(r.explanation)}</p>` : ""}${eqLines(r.equations)}
      ${r.events.map((ev) => `<div class="event">${esc(ev.text)}</div>`).join("")}</div>
      <div class="row"><button class="btn grow" data-action="nextQuestion">السؤال التالي ←</button></div>
      <p class="muted" style="margin-top:8px">هدف اليوم: ${num(Math.min(r.today_answers, r.daily_goal))} / ${num(r.daily_goal)}</p>`;
  }
  app.innerHTML = header + `<div class="card">
    <span class="chip">${esc(q.chapter || "")}</span> ${q.lesson ? `<span class="chip gold">${esc(q.lesson)}</span>` : ""}
    <div class="q-text">${fmt(q.text)}</div>${qGraph(q.graph)}${options}${feedback}
    <div class="row q-foot"><button class="link faint" data-action="reportQuestion" data-id="${q.id}">بلّغ عن خطأ</button>
      <span class="grow"></span><button class="link" data-action="pause">توقف مؤقتًا</button></div></div>` + bar;
}

// ---------------------------------------------------------------- exam
let examTick = null;
function stopExamTimer() { clearInterval(examTick); examTick = null; }

function drawExam() {
  const x = state.exam;
  app.innerHTML = `<div class="timer" id="exam-timer"><span>${ic("lights", "sm")}الوقت المتبقي</span><b>--:--</b></div>` +
    x.questions.map((q, i) => `<div class="card"><span class="chip">سؤال ${num(i + 1)} من ${num(x.questions.length)}</span>
      <div class="q-text">${fmt(q.text)}</div>${qGraph(q.graph)}
      ${q.options.map((o) => `<button class="opt ${x.answers[q.id] === o.k ? "sel" : ""}" data-action="examPick" data-q="${q.id}" data-k="${o.k}">${optBody(o.text, o.graph)}</button>`).join("")}</div>`).join("") +
    `<button class="btn block" data-action="examSubmit">تسليم الامتحان</button>`;
  tickExam();
}
function tickExam() {
  const x = state.exam, el = $("#exam-timer");
  if (!x || !x.running || !el) return;
  const left = Math.max(0, Math.round((x.endsAt - Date.now()) / 1000));
  $("b", el).textContent = `${String(Math.floor(left / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")}`;
  el.classList.toggle("low", left <= 30);
  if (left <= 0) { toast("انتهى الوقت: تم تسليم الامتحان تلقائيًا."); submitExam(true); }
}
async function submitExam(auto) {
  const x = state.exam;
  if (!x || !x.running) return;
  const blank = x.questions.length - Object.keys(x.answers).length;
  if (!auto && blank && !confirm(`فيه ${blank} سؤال من غير إجابة. تسلّم كده؟`)) return;
  x.running = false; stopExamTimer();
  try {
    const res = await api("/api/exam/submit", { exam_id: x.exam_id, answers: x.answers });
    state.exam = null;
    drawExamResult(res);
  } catch (e) { state.exam = null; app.innerHTML = `<div class="error">${esc(e.message)}</div><button class="btn" data-go="play">رجوع</button>`; }
}
function drawExamResult(res) {
  const pct = Math.round(100 * res.score / res.total);
  window.scrollTo(0, 0);
  app.innerHTML = `<div class="card hero result">${ic(pct >= 50 ? "car-medal" : "finish", "xxl")}<h2>نتيجتك ${num(res.score)} من ${num(res.total)}</h2><p class="result-pct">${num(pct)}٪</p></div>
    ${res.events.map((ev) => `<div class="event" style="margin-bottom:8px">${esc(ev.text)}</div>`).join("")}
    ${res.items.map((it, i) => `<div class="card"><span class="chip ${!it.answered ? "" : it.correct ? "ok" : "bad"}">سؤال ${num(i + 1)} · ${!it.answered ? "بدون إجابة" : it.correct ? "صح" : "غلط"}</span>
      <div class="q-text">${fmt(it.text)}</div>${qGraph(it.graph)}
      ${it.answered ? it.options.map((o, k) => `<button class="opt ${k === it.correct_choice ? "right" : k === it.chosen ? "wrong" : ""}" disabled>${optBody(o, (it.option_graphs || [])[k])}</button>`).join("")
        + (it.explanation ? `<div class="feedback ${it.correct ? "ok" : "bad"}">${fmt(it.explanation)}${eqLines(it.equations)}</div>` : "")
        : `<p class="muted">لم تُجب عنه، فسيظهر لك مرة أخرى كسؤال جديد.</p>`}
      <button class="link faint" data-action="reportQuestion" data-id="${it.id}">بلّغ عن خطأ</button></div>`).join("")}
    <div class="row wrap"><button class="btn grow" data-go="play">حل تاني</button><button class="btn ghost grow" data-go="home">بياناتي</button></div>`;
}

// ---------------------------------------------------------------- mistakes
// state.mChapters: chapters picked (none picked = all). state.mOff: topics the student left out.
function mistakeScope() {
  const inChapters = state.mList.filter((m) => !state.mChapters.size || state.mChapters.has(m.chapter_id));
  return { inChapters, picked: inChapters.filter((m) => !state.mOff.has(topicKey(m.chapter_id, m.lesson))) };
}
async function viewMistakes() {
  state.mList = await api("/api/mistakes");
  drawMistakes(true);
}
function drawMistakes(pop) {
  const { inChapters, picked } = mistakeScope();
  const lessons = new Map();
  for (const m of inChapters) lessons.set(topicKey(m.chapter_id, m.lesson), m.lesson);
  const has = new Set(state.mList.map((m) => m.chapter_id));
  const lessonPicks = lessons.size < 2 ? "" : `<div class="picks topics-area">${[...lessons].map(([key, lesson]) =>
      pick("toggleMTopic", key, esc(shortLesson(lesson)), !state.mOff.has(key), `title="${esc(lesson)}"`)).join("")}</div>
    <div class="row"><button class="link" data-action="mAll">الكل</button><button class="link" data-action="mNone">ولا واحد</button></div>`;
  const groups = state.me.chapters.map((c) => {
    const items = picked.filter((m) => m.chapter_id === c.id);
    return !items.length ? "" : `<div class="card"><h3>${esc(c.name)}</h3>${items.map((m) => `<div class="chapter">
      <div>${fmt(m.text)}</div>${m.lesson ? `<span class="chip gold">${esc(shortLesson(m.lesson))}</span>` : ""}</div>`).join("")}</div>`;
  }).join("");
  app.innerHTML = `<div class="card"><h2>${ic("pitstop")}أخطائي</h2>
    <p class="note ${pop ? "pop" : ""}">السؤال بيخرج من أخطائك لما تحله صح في يومين مختلفين. الإجابة الصح في نفس يوم الغلط بتتحسب مراجعة بس.</p>
    ${state.mList.length ? `<div class="picks four">${state.me.chapters.map((c) =>
      chapterPick("toggleMChapter", c, state.mChapters.has(c.id), has.has(c.id) ? "" : "disabled")).join("")}</div>${lessonPicks}
    <button class="btn big block" data-action="startMistakes" ${picked.length ? "" : "disabled"}>${ic("wrench")}ذاكر أخطائي (${num(picked.length)})</button>` : ""}</div>
    ${state.mList.length ? groups : `<div class="card empty">${ic("flags", "xxl")}<h3>مفيش أخطاء هنا. شغل ممتاز!</h3></div>`}`;
}

// ---------------------------------------------------------------- boards
const BOARDS = [["d", "النهاردة"], ["w", "الأسبوع ده"], ["m", "الشهر ده"], ["a", "كل الأوقات"], ["accuracy", "الدقة"], ["combo", "أطول سلسلة صح"], ["titles", "ألقاب الأبواب"], ["hall", "قاعة الأبطال"]];
const posCell = (rank) => `<span class="pos ${rank <= 3 ? "p" + rank : ""}">${num(rank)}</span>`;
function boardRows(rows, value) {
  if (!rows.length) return `<div class="empty">اللوحة لسه فاضية. كن أول اسم فيها!</div>`;
  return rows.map((r) => `<div class="board-row ${r.user_id === state.me.id ? "me" : ""}">${posCell(r.rank)}
    <span class="grow">${esc(r.name)}${r.streak ? ` <span class="muted streak-tag">${ic("speedometer", "sm")}${num(r.streak)}</span>` : ""}</span><span class="score">${value(r)}</span></div>`).join("");
}
const dateFmt = (key, opts) => new Date(key + (key.length === 7 ? "-01" : "") + "T12:00:00").toLocaleDateString("ar-EG", opts);

async function viewBoards() {
  const b = state.board;
  let body = "";
  if (["d", "w", "m", "a"].includes(b)) {
    const data = await api(`/api/board/period/${b}`);
    body = (state.me.role === "student" ? `<div class="card rank-card">${rankLine(data.me, "ترتيبك")}</div>` : "") +
      `<div class="card">${boardRows(data.rows, (r) => num(r.correct))}</div>
       <p class="muted">الترتيب بعدد الأسئلة المحلولة صح، وكل سؤال بيتحسب مرة واحدة. عند التساوي الأسبق هو الأعلى.</p>`;
  } else if (b === "accuracy") {
    const data = await api("/api/board/accuracy"), me = data.me;
    const mine = me.rank ? `ترتيبك <b>${num(me.rank)}</b> بدقة ${num(me.percent)}٪`
      : `لازم تحل ${num(me.min)} سؤالًا جديدًا على الأقل عشان تدخل اللوحة (حلّيت ${num(me.attempts)}).`;
    body = (state.me.role === "student" ? `<div class="card rank-card"><p>${mine}</p></div>` : "") +
      `<div class="card">${boardRows(data.rows, (r) => `${num(r.percent)}٪ <span class="muted">من ${num(r.attempts)}</span>`)}</div>
       <p class="muted">نسبة الإجابات الصحيحة من أول محاولة.</p>`;
  } else if (b === "combo") {
    const data = await api("/api/board/combo");
    body = `<div class="card">${boardRows(data.rows, (r) => `${ic("piston", "sm")}${num(r.best)}`)}</div>
      <p class="muted">أطول عدد إجابات صحيحة ورا بعض على أسئلة جديدة.</p>`;
  } else if (b === "titles") {
    const data = await api("/api/board/titles");
    body = data.map((t) => `<div class="card"><span class="chip gold">${ic("laurel", "sm")}${esc(t.title)}</span><p class="muted">${esc(t.chapter)}</p>
      ${t.holder ? `<p><b>${esc(t.holder.name)}</b> — ${num(t.holder.correct)} إجابة صحيحة</p>` : `<p>اللقب لسه متاح! أول طالب يحل ${num(t.min)} أسئلة صح في الباب ياخده.</p>`}
      ${state.me.role !== "student" ? "" : t.holder && t.holder.is_me
        ? `<button class="btn small gold" data-action="shareTitle" data-title="${esc(t.title)}" data-chapter="${esc(t.chapter)}" data-correct="${t.holder.correct}">شارك اللقب</button>`
        : `<div class="row wrap"><span class="muted grow">أنت حلّيت ${num(t.my_correct)} — فاضلك ${num(t.need)} وتاخد اللقب</span>
           <button class="btn small ghost" data-go="play" data-chapter="${t.chapter_id}">${t.my_correct ? "يلا نكمل حل" : "ابدأ حل"}</button></div>`}</div>`).join("");
  } else {
    const h = await api("/api/board/hall");
    const cur = (label, w) => `<div class="stat"><span>${label}</span><b style="font-size:16px">${w ? esc(w.name) : "—"}</b><span>${w ? num(w.correct) + " إجابة" : "لسه مفيش"}</span></div>`;
    const list = (title, rows, label) => `<div class="card"><h3>${title}</h3>${rows.length ? rows.map((r) =>
      `<div class="board-row"><span class="pos p1">${ic("trophy", "sm")}</span><span class="grow">${esc(r.name)}<br><span class="muted">${label(r.key)}</span></span><span class="score">${num(r.correct)}</span></div>`).join("")
      : `<div class="empty">لسه مفيش أبطال سابقين هنا.</div>`}</div>`;
    body = `<p class="muted">المتصدرون الآن</p><div class="stats" style="grid-template-columns:repeat(3,1fr)">${cur("النهاردة", h.current.day)}${cur("الأسبوع ده", h.current.week)}${cur("الشهر ده", h.current.month)}</div>` +
      list("أبطال الأيام السابقة", h.days, (k) => dateFmt(k, { weekday: "long", day: "numeric", month: "long" })) +
      list("أبطال الأسابيع السابقة", h.weeks, (k) => "أسبوع " + dateFmt(k, { day: "numeric", month: "long" })) +
      list("أبطال الشهور السابقة", h.months, (k) => dateFmt(k, { month: "long", year: "numeric" }));
  }
  app.innerHTML = pageHead("podium", "لوحة الشرف", "مين في المقدمة؟") + `<div class="tabs">${BOARDS.map(([k, label]) => `<button class="${k === b ? "on" : ""}" data-action="boardTab" data-tab="${k}">${label}</button>`).join("")}</div>${body}`;
}

// ---------------------------------------------------------------- notifications
async function viewNotifications() {
  const list = await api("/api/notifications");
  state.me.unread = 0; drawShell();
  const ICON = { title_lost: "flags", title_won: "laurel", badge: "medal" };
  app.innerHTML = `<div class="card"><h2>${ic("grandstand")}الإشعارات</h2>${list.length ? list.map((n) => `<div class="chapter"><div>${ic(ICON[n.kind] || "pin-flag", "sm")}${esc(n.text)}</div>
    <span class="muted">${new Date(n.ts * 1000).toLocaleString("ar-EG", { dateStyle: "medium", timeStyle: "short" })}</span></div>`).join("")
    : `<div class="empty">مفيش إشعارات لسه.</div>`}</div>`;
}

// ---------------------------------------------------------------- teacher
const TEACHER_TABS = [["overview", "نظرة عامة"], ["hardest", "أصعب الأسئلة"], ["reports", "بلاغات الأسئلة"], ["streaks", "أبطال الستريك"]];
async function viewTeacher() {
  const t = state.teacherTab;
  let body = "";
  if (t === "overview") {
    const o = await api("/api/teacher/overview");
    body = `<div class="stats">
      <div class="stat"><b>${num(o.students)}</b><span>طالب مسجّل</span></div>
      <div class="stat"><b>${num(o.active_today)}</b><span>طالب حل اليوم</span></div>
      <div class="stat"><b>${num(o.answers_today)}</b><span>إجابة اليوم</span></div>
      <div class="stat"><b>${num(o.goal_today)}</b><span>حققوا هدف اليوم</span></div>
      <div class="stat"><b>${num(o.questions)}</b><span>سؤال في البنك</span></div>
      <div class="stat"><b>${num(o.attempts)}</b><span>إجمالي الإجابات</span></div>
      <div class="stat"><b>${num(o.open_reports)}</b><span>بلاغ مفتوح</span></div></div>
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
  } else {
    const rows = await api("/api/teacher/streaks");
    body = `<p class="muted">الطلاب أصحاب السلاسل الجارية (3 أيام متتالية أو أكثر) — المرشحون لجوائز الالتزام.</p><div class="card">` +
      (rows.length ? `<table><tr><th>الطالب</th><th>الموبايل</th><th>السلسلة الحالية</th><th>أفضل سلسلة</th></tr>${rows.map((r) =>
        `<tr><td>${esc(r.name)}</td><td dir="ltr">${esc(r.phone)}</td><td>🔥 ${num(r.streak)}</td><td>${num(r.best_streak)}</td></tr>`).join("")}</table>`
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
    <div class="row wrap"><button class="btn grow" data-action="shareSend">مشاركة</button>
    <a class="btn ghost grow" id="share-download" download="chemistry-title.png" style="text-align:center;text-decoration:none">تحميل الصورة</a>
    <button class="btn ghost" data-action="closeModal">إغلاق</button></div>`);
  try { await document.fonts.load('700 80px "IBM Plex Sans Arabic"'); await document.fonts.load('400 40px "IBM Plex Sans Arabic"'); } catch (e) { /* fallback font */ }
  const picture = (name) => new Promise((done) => { const im = new Image(); im.onload = () => done(im); im.onerror = () => done(null); im.src = `/static/icons/${name}.svg`; });
  const [laurel, flags] = await Promise.all([picture("laurel"), picture("flags")]);
  const c = $("#share-canvas"), g = c.getContext("2d");
  const grad = g.createLinearGradient(0, 0, 1080, 1080);
  grad.addColorStop(0, "#15151e"); grad.addColorStop(1, "#3a0d12");
  g.fillStyle = grad; g.fillRect(0, 0, 1080, 1080);
  for (let i = 0; i < 27; i++) for (let j = 0; j < 2; j++) {  // chequered strips, top and bottom
    g.fillStyle = (i + j) % 2 ? "#ffffff" : "#15151e";
    g.fillRect(i * 40, j * 40, 40, 40); g.fillRect(i * 40, 1000 + j * 40, 40, 40);
  }
  g.strokeStyle = "#ffc400"; g.lineWidth = 8; g.strokeRect(40, 110, 1000, 860);
  g.textAlign = "center"; g.direction = "rtl";
  const font = (w, s) => { g.font = `${w} ${s}px "IBM Plex Sans Arabic", Tahoma, sans-serif`; };
  const fit = (text, w, size, y, color) => {
    do { font(w, size); size -= 4; } while (g.measureText(text).width > 940 && size > 24);
    g.fillStyle = color; g.fillText(text, 540, y);
  };
  if (laurel) g.drawImage(laurel, 430, 140, 220, 220);
  fit("حصلت على لقب", 400, 48, 430, "#d8d8e0");
  fit(title, 800, 104, 560, "#ffc400");
  fit(state.me.name, 800, 72, 690, "#ffffff");
  fit(`${num(correct)} إجابة صحيحة`, 600, 52, 790, "#ffffff");
  fit(chapter, 400, 40, 860, "#d8d8e0");
  if (flags) g.drawImage(flags, 300, 885, 64, 64);
  fit("تحدي الكيمياء", 700, 44, 935, "#ffc400");
  $("#share-download").href = c.toDataURL("image/png");
}
async function shareSend() {
  const c = $("#share-canvas");
  const blob = await new Promise((done) => c.toBlob(done, "image/png"));
  const file = new File([blob], "chemistry-title.png", { type: "image/png" });
  if (navigator.canShare && navigator.canShare({ files: [file] })) {
    try { await navigator.share({ files: [file], title: "تحدي الكيمياء" }); } catch (e) { /* the student closed the share sheet */ }
  } else {
    toast("المتصفح ده مش بيدعم المشاركة المباشرة. اضغط «تحميل الصورة» وابعتها من المعرض.");
  }
}

// ---------------------------------------------------------------- actions
const ACTIONS = {
  authTab: (el) => showAuth(el.dataset.tab),
  logout: async () => { if (state.exam && state.exam.running && !confirm("الامتحان الجاري هيتلغي. تخرج؟")) return; stopExamTimer(); state.exam = null; await api("/api/logout", {}).catch(() => {}); state.me = null; showAuth(); },
  closeModal,
  toggleSound: () => { soundOn = !soundOn; localStorage.setItem("hg_sound", soundOn ? "on" : "off"); drawSoundButton(); if (soundOn) { unlockSound(); playChime(); } },
  boardTab: (el) => { state.board = el.dataset.tab; viewBoards().catch(fail); },
  teacherTab: (el) => { state.teacherTab = el.dataset.tab; viewTeacher().catch(fail); },
  shareTitle: (el) => shareTitle(el).catch(fail),
  shareSend: () => shareSend().catch(fail),
  startPractice: () => startPlay("new"),
  startMistakes: () => {
    const { picked } = mistakeScope();
    const filtered = state.mChapters.size || state.mOff.size;
    const pairs = [...new Set(picked.map((m) => topicKey(m.chapter_id, m.lesson)))].map((k) => { const i = k.indexOf("|"); return [Number(k.slice(0, i)), k.slice(i + 1)]; });
    startPlay("mistakes", { chapterId: 0, topics: filtered ? pairs : [], total: picked.length, base: 0 });
  },
  nextQuestion: () => loadQuestion().catch(fail),
  answer: async (el) => {
    const p = state.play;
    if (!p || p.result || p.busy) return;
    p.busy = true; p.chosen = Number(el.dataset.k);
    unlockSound();
    try {
      const r = await api("/api/answer", { question_id: p.question.id, choice: p.chosen });
      p.result = r; p.done += 1; p.right += r.correct ? 1 : 0; p.combo = r.combo;
      if (r.counted) { p.score += 1; p.justCounted = true; playChime(); }
      r.events.filter((ev) => ["badge", "title", "goal"].includes(ev.kind)).forEach((ev) => toast(ev.text, "gold"));
    } catch (e) { fail(e); }
    p.busy = false;
    drawPractice();
  },
  // One chapter at a time: picking another one drops the first and its topics.
  pickChapter: (el) => { const id = Number(el.dataset.v); state.chapterId = state.chapterId === id ? 0 : id; state.topics.clear(); drawPlayPicks(); },
  toggleTopic: (el) => { const k = el.dataset.v; if (!state.topics.delete(k)) state.topics.add(k); drawPlayPicks(); },
  toggleExam: () => { state.examOpen = !state.examOpen; drawExamBox(); },
  pickExamSize: (el) => { state.examSize = Number(el.dataset.v); drawExamBox(); },
  toggleNumbers: () => { state.showNumbers = !state.showNumbers; viewHome().catch(fail); },
  toggleMChapter: (el) => { const id = Number(el.dataset.v); if (!state.mChapters.delete(id)) state.mChapters.add(id); drawMistakes(false); },
  toggleMTopic: (el) => { const k = el.dataset.v; if (!state.mOff.delete(k)) state.mOff.add(k); drawMistakes(false); },
  mAll: () => { state.mOff.clear(); drawMistakes(false); },
  mNone: () => { for (const m of mistakeScope().inChapters) state.mOff.add(topicKey(m.chapter_id, m.lesson)); drawMistakes(false); },
  pause: () => modal(`<h3>هكمّل بعد</h3><div class="picks two">${[[1, "ساعة"], [2, "ساعتين"], [3, "٣ ساعات"], [0, "لما أخلص الفيديو"]].map(([h, label]) =>
    `<button class="btn ghost" data-action="setPause" data-v="${h}">${label}</button>`).join("")}</div>
    <button class="link" data-action="closeModal">إلغاء</button>`),
  setPause: (el) => {
    const p = state.play, hours = Number(el.dataset.v);
    if (!p) return closeModal();
    const chapter = state.me.chapters.find((c) => c.id === p.chapterId);
    const label = p.source === "mistakes" ? "أخطائي" : (chapter ? chapter.name : "كل الأبواب") + (p.topics.length ? ` · ${num(p.topics.length)} موضوع` : "");
    localStorage.setItem(pauseKey(), JSON.stringify({ source: p.source, chapterId: p.chapterId, topics: p.topics, total: p.total,
      base: p.base + p.done, label, until: hours ? Date.now() + hours * 3600000 : null }));
    closeModal(); state.play = null;
    toast("اتحفظ مكانك. هتلاقي «كمّل» في صفحة حل.");
    go("play");
  },
  dropPause: () => { localStorage.removeItem(pauseKey()); viewPlay().catch(fail); },
  resumePause: () => {
    const saved = loadPause();
    if (!saved) return viewPlay().catch(fail);
    localStorage.removeItem(pauseKey());
    if (saved.source !== "mistakes") { state.chapterId = saved.chapterId; state.topics = new Set(saved.topics.map(([c, l]) => topicKey(c, l))); }
    startPlay(saved.source, saved);
  },
  startExam: async () => {
    try {
      const data = await api("/api/exam/start", { chapter_id: state.chapterId, size: state.examSize, topics: chosenTopics() });
      state.exam = { ...data, answers: {}, running: true, endsAt: Date.now() + data.seconds * 1000 };
      state.view = "exam"; drawShell(); window.scrollTo(0, 0);
      drawExam();
      examTick = setInterval(tickExam, 1000);
    } catch (e) { fail(e); }
  },
  examPick: (el) => {
    const x = state.exam; if (!x || !x.running) return;
    x.answers[el.dataset.q] = Number(el.dataset.k);
    el.parentElement.querySelectorAll(".opt").forEach((o) => o.classList.toggle("sel", o === el));
  },
  examSubmit: () => submitExam(false),
  reportQuestion: (el) => {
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
  closeReport: async (el) => {
    if (el.dataset.disable && !confirm("إيقاف السؤال هيخفيه من كل الطلاب. متأكد؟")) return;
    try { await api(`/api/teacher/reports/${el.dataset.id}`, { disable_question: Boolean(el.dataset.disable) }); await viewTeacher(); } catch (e) { fail(e); }
  },
};

// total/base feed the progress line: questions in the chosen scope, and how many were finished before this run.
function startPlay(source, saved = null) {
  const chapterId = saved ? saved.chapterId : state.chapterId, topics = saved ? saved.topics : chosenTopics();
  let total = saved ? saved.total : 0, base = saved ? saved.base : 0;
  if (!saved) {
    const keys = new Set(topics.map(([c, l]) => topicKey(c, l)));
    for (const c of state.topicList) for (const t of c.topics) {
      if (keys.size ? keys.has(topicKey(c.id, t.lesson)) : (!chapterId || c.id === chapterId)) { total += t.total; base += t.done; }
    }
  }
  state.play = { source, chapterId, topics, total, base, seen: [], done: 0, right: 0, combo: state.me.combo, question: null, result: null, busy: false,
    score: state.me.rank_today.correct, justCounted: false };
  state.view = source === "mistakes" ? "mistakes" : "play";
  drawShell(); window.scrollTo(0, 0);
  loadQuestion().catch(fail);
}

const VIEWS = { home: viewHome, play: viewPlay, mistakes: viewMistakes, boards: viewBoards, notifications: viewNotifications, teacher: viewTeacher };

window.addEventListener("beforeunload", (e) => { if (state.exam && state.exam.running) { e.preventDefault(); e.returnValue = ""; } });

async function start() {
  try { await refreshMe(); } catch (e) { return showAuth(); }
  go(state.me.role === "teacher" ? "teacher" : "play");
}
// Tell the student once when the time they chose for coming back has arrived.
setInterval(() => {
  if (!state.me || state.me.role !== "student") return;
  const p = loadPause();
  if (!p || !p.until || p.told || Date.now() < p.until) return;
  localStorage.setItem(pauseKey(), JSON.stringify({ ...p, told: true }));
  toast("ميعاد رجوعك للحل جه. دوس «كمّل» في صفحة حل.", "gold");
  if (state.view === "play" && !state.play) viewPlay().catch(fail);
}, 30000);
start();
