// Quran Ustaad – MVP: Surah Al-Fatiha
//
// Two modes:
//   Recite  – tap a word to hear it; drag across words to hear that whole part (connected).
//   Explain – ("Stuck?") tap a word or drag over a part: the ustaad explains it step by step,
//             highlighting the exact letters. Arabic sounds inside explanations come from the real
//             reciter or a native Arabic voice, never the English/Bangla voice. 🔊 Hear it = reciter.
//
// Data: data/001.json, made by pipeline/build_surah.py (word timings + rule explanations).

const SURAH = "001";
const SLOW_RATE = 0.6;
const GAP_MS = 450;          // pause between normal and slow playback

const $ = (id) => document.getElementById(id);
const toArabicDigits = (n) => String(n).replace(/\d/g, (d) => "٠١٢٣٤٥٦٧٨٩"[d]);
const UI = {
  en: { recite: "Tap a word to hear it. Drag across words to hear a whole part.",
        explain: "Stuck? Tap a word, or drag across a part, and the ustaad will explain it.",
        again: "Repeat", hear: "Hear it", step: "STEP", listen_body: "Listen carefully first. Then we'll go through each rule.",
        m_recite: "▶ Recite", m_explain: "✋ Stuck? Explain", play_all: "Play surah",
        learn: "📘 Lesson 1: The natural stretch", basics: "Explain from the start", reset: "Forget what I've learned", reset_done: "Done: basics will be taught again" },
  bn: { recite: "একটা শব্দে চাপ দিয়ে শোনো। কয়েকটা শব্দের উপর আঙুল টেনে পুরো অংশ শোনো।",
        explain: "আটকে গেছ? একটা শব্দে চাপ দাও বা কয়েকটা শব্দের উপর টানো, উস্তাদ বুঝিয়ে দেবেন।",
        again: "আবার বলো", hear: "শোনো", step: "ধাপ", listen_body: "আগে মনোযোগ দিয়ে শোনো। তারপর একে একে প্রতিটা নিয়ম দেখব।",
        m_recite: "▶ তিলাওয়াত", m_explain: "✋ আটকে গেছ? বুঝে নাও", play_all: "পুরো সূরা",
        learn: "📘 পাঠ ১: স্বাভাবিক টান (ইংরেজিতে)", basics: "শুরু থেকে বুঝিয়ে বলো", reset: "যা শিখেছি ভুলে যাও", reset_done: "ঠিক আছে: মূল বিষয়গুলো আবার শেখানো হবে" },
};

let data, buffer, ctx, lesson;
const LEARNED_KEY = "qu_learned_concepts";
let learned = new Set();
try { learned = new Set(JSON.parse(localStorage.getItem(LEARNED_KEY) || "[]")); } catch {}
const saveLearned = () => { try { localStorage.setItem(LEARNED_KEY, JSON.stringify([...learned])); } catch {} };
let mode = "recite";
let lang = "en";
let words = [];               // flat list of words in order; each gets .idx
const wordById = new Map();
const els = new Map();        // word id -> button
let current = null;           // active playback
let lastPlayed = null;

// ---------------------------------------------------------------- load + render
async function init() {
  data = await (await fetch(`data/${SURAH}.json`)).json();
  $("sub").textContent = `Al-Fatiha · ${data.reciter.name}`;
  render();
  applyLang();

  ctx = new (window.AudioContext || window.webkitAudioContext)();
  lesson = await fetch(`data/lesson_${SURAH}_001.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  $("learnBtn").hidden = !lesson;

  const bytes = await (await fetch(data.audio.file)).arrayBuffer();
  buffer = await ctx.decodeAudioData(bytes);
  $("playAll").disabled = false;
}

function render() {
  const m = $("mushaf");
  for (const a of data.ayahs) {
    for (const w of a.words) {
      w.idx = words.length;
      w.ayah = a;
      words.push(w);
      wordById.set(w.id, w);
      const b = document.createElement("button");
      b.className = "w";
      b.dataset.idx = w.idx;
      b.setAttribute("aria-label", w.translit || w.text);
      // split into letter clusters (base letter + its marks) so single letters can be highlighted
      let pos = 0;
      for (const cl of w.text.match(/\P{M}\p{M}*|\p{M}+/gu)) {
        const s = document.createElement("span");
        s.className = "c";
        s.dataset.from = pos;
        s.dataset.to = pos + cl.length;
        s.textContent = cl;
        b.append(s);
        pos += cl.length;
      }
      els.set(w.id, b);
      m.append(b, " ");
    }
    const n = document.createElement("button");
    n.className = "ayah-no";
    n.textContent = `﴿${toArabicDigits(a.number)}﴾`;
    n.onclick = () => act(a.words[0].idx, a.words[a.words.length - 1].idx);
    m.append(n, " ");
  }
  setupDrag(m);
}

// ---------------------------------------------------------------- tap & drag selection
function setupDrag(m) {
  let start = null, end = null;
  const idxAt = (x, y) => {
    const el = document.elementFromPoint(x, y)?.closest(".w");
    return el ? +el.dataset.idx : null;
  };
  m.addEventListener("pointerdown", (e) => {
    const i = idxAt(e.clientX, e.clientY);
    if (i === null) return;
    e.preventDefault();
    start = end = i;
    markSelection(start, end);
  });
  window.addEventListener("pointermove", (e) => {
    if (start === null) return;
    const i = idxAt(e.clientX, e.clientY);
    if (i !== null && i !== end) { end = i; markSelection(start, end); }
  });
  window.addEventListener("pointerup", () => {
    if (start === null) return;
    const a = Math.min(start, end), b = Math.max(start, end);
    start = end = null;
    act(a, b);
  });
}

function markSelection(a, b) {
  const lo = Math.min(a, b), hi = Math.max(a, b);
  for (const w of words) els.get(w.id).classList.toggle("sel", w.idx >= lo && w.idx <= hi);
}

function act(a, b) {
  markSelection(a, b);
  if (mode === "recite") {
    if (a === b) playWord(words[a]);
    else playRange(a, b);
  } else {
    explain(a, b);
  }
}

// ---------------------------------------------------------------- audio engine
// Normal speed: Web Audio buffer slice (sample-accurate).
// Slow speed: the slice is turned into a small WAV and played with playbackRate + preservesPitch,
// so the reciter's voice keeps its pitch, just slower.
// stop() = stop everything (sound + any running lesson sequence). stopSound() = just the sound.
let seq = null;
function stop() {
  if (seq) { clearTimeout(seq.timer); seq = null; }
  stopSound();
  document.body.classList.remove("speaking");
}
function stopSound() {
  if (current) {
    if (current.source) { current.source.onended = null; try { current.source.stop(); } catch {} }
    if (current.el) { current.el.onended = null; current.el.pause(); }
    current = null;
  }
  lightWord(null);
}

// Play an MP3 file (the ustaad's voice).
function playVoice(url, onEnd) {
  stopSound();
  const el = new Audio(url);
  const job = { el, follow: false, pos: () => 0 };
  current = job;
  document.body.classList.add("speaking");
  const finish = () => {
    if (current !== job) return;   // already stopped or replaced: do nothing
    current = null;
    document.body.classList.remove("speaking");
    onEnd && onEnd();
  };
  el.onended = el.onerror = finish;
  el.play().catch(finish);         // e.g. autoplay blocked: skip ahead instead of hanging
}

// Run a list of actions one after another, like a teacher's script:
//   {clip:[from,to], slow, follow} | {voice:url} | {pause:ms}
function runScript(actions, onDone) {
  stop();
  const me = { timer: null };
  seq = me;
  let i = 0;
  const next = () => {
    if (seq !== me) return;
    if (i >= actions.length) { seq = null; onDone && onDone(); return; }
    const a = actions[i++];
    if (a.voice) playVoice(a.voice, next);
    else if (a.clip) playClip(a.clip[0], a.clip[1], { slow: a.slow, follow: a.follow, onEnd: next, keepSeq: true });
    else if (a.pause) me.timer = setTimeout(next, a.pause);
  };
  next();
}

function playClip(fromMs, toMs, { slow = false, follow = false, onEnd = null, keepSeq = false } = {}) {
  if (!buffer) return;
  if (keepSeq) stopSound(); else stop();
  ctx.resume();
  const job = { fromMs, toMs, follow, cancelled: false };
  current = job;
  const done = () => {
    if (current !== job) return;
    current = null;
    lightWord(null);
    onEnd && onEnd();
  };
  if (!slow) {
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    src.start(0, fromMs / 1000, Math.max(0.05, (toMs - fromMs) / 1000));
    job.source = src;
    job.startedAt = ctx.currentTime;
    job.pos = () => fromMs + (ctx.currentTime - job.startedAt) * 1000;
    src.onended = done;
  } else {
    const el = new Audio(clipUrl(fromMs, toMs));
    el.playbackRate = SLOW_RATE;
    el.preservesPitch = el.mozPreservesPitch = el.webkitPreservesPitch = true;
    el.onended = done;
    el.play();
    job.el = el;
    job.pos = () => fromMs + el.currentTime * 1000;
  }
  requestAnimationFrame(tick);
  return job;
}

// Highlight follows the audio clock, so it stays in sync even if the page stutters.
function tick() {
  if (!current) return;
  if (current.follow) {
    const p = current.pos();
    lightWord(words.find((w) => p >= w.start_ms && p < w.end_ms) || null);
  }
  requestAnimationFrame(tick);
}

let lit = null;
function lightWord(w) {
  if (lit === w) return;
  if (lit) els.get(lit.id).classList.remove("on");
  lit = w;
  if (w) els.get(w.id).classList.add("on");
}

const clipCache = new Map();
function clipUrl(fromMs, toMs) {
  const key = `${fromMs}-${toMs}`;
  if (clipCache.has(key)) return clipCache.get(key);
  const sr = buffer.sampleRate, ch = buffer.numberOfChannels;
  const s0 = Math.floor((fromMs / 1000) * sr), s1 = Math.min(buffer.length, Math.ceil((toMs / 1000) * sr));
  const n = s1 - s0;
  const view = new DataView(new ArrayBuffer(44 + n * ch * 2));
  const str = (o, s) => [...s].forEach((c, i) => view.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); view.setUint32(4, 36 + n * ch * 2, true); str(8, "WAVE"); str(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, ch, true);
  view.setUint32(24, sr, true); view.setUint32(28, sr * ch * 2, true); view.setUint16(32, ch * 2, true);
  view.setUint16(34, 16, true); str(36, "data"); view.setUint32(40, n * ch * 2, true);
  const chans = [...Array(ch)].map((_, c) => buffer.getChannelData(c));
  let o = 44;
  for (let i = s0; i < s1; i++) for (let c = 0; c < ch; c++) {
    const v = Math.max(-1, Math.min(1, chans[c][i]));
    view.setInt16(o, v < 0 ? v * 0x8000 : v * 0x7fff, true); o += 2;
  }
  const url = URL.createObjectURL(new Blob([view], { type: "audio/wav" }));
  clipCache.set(key, url);
  return url;
}

// ---------------------------------------------------------------- recite mode
function playWord(w) {
  showWord(w);
  lastPlayed = () => playWord(w);
  $("replay").disabled = false;
  playClip(w.start_ms, w.end_ms, { onEnd: () => lightWord(null) });
  lightWord(w);
}

function playRange(a, b) {
  lastPlayed = () => playRange(a, b);
  $("replay").disabled = false;
  playClip(words[a].start_ms, words[b].end_ms, { follow: true });
}

function showWord(w) {
  $("pWord").textContent = w.text;
  $("pTranslit").textContent = w.translit || "";
  $("pMeaning").textContent = w.meaning_en || "";
}

// ---------------------------------------------------------------- explain mode
let steps = [], stepIdx = 0;

// ---------- hand-written lessons (Ayah 1 for now) ----------
const lessonSection = (wid) => lesson?.sections.find((s) => s.word === wid);

// Turn lesson sections into a flat list of steps. A concept is taught in full the first time
// (never learned before, and not already taught in this list); after that, a short reminder.
function lessonSteps(sections) {
  const out = [], taught = new Set();
  for (const sec of sections) for (const b of sec.beats) {
    if (!b.concept) { out.push({ type: "beat", beat: b, hl: b.hl }); continue; }
    out.push(...conceptSteps(b.concept, b.hl, !learned.has(b.concept) && !taught.has(b.concept)));
    taught.add(b.concept);
  }
  return out;
}

function conceptSteps(id, hl, full) {
  const c = lesson.concepts[id];
  if (!full) return [{ type: "beat", beat: c.recap, hl, concept: id, recap: true }];
  return c.intro.map((beat, i) => ({ type: "beat", beat, hl, concept: id, lastIntro: i === c.intro.length - 1 }));
}

function startLesson(sections) {
  steps = lessonSteps(sections);
  stepIdx = 0;
  $("explainPanel").hidden = false;
  document.body.classList.add("explaining");
  goTo(0);
}

function learnWholeAyah() {
  setMode("explain");
  const ws = data.ayahs[0].words;
  markSelection(ws[0].idx, ws[ws.length - 1].idx);
  startLesson(lesson.sections);
}

function explain(a, b) {
  const inRange = (r) => r.targets.some((t) => { const i = wordById.get(t.w).idx; return i >= a && i <= b; });
  const found = data.rules.filter(inRange);

  // Group identical explanations (same rule, same text) so a long selection doesn't repeat itself.
  const groups = new Map();
  for (const r of found) {
    const key = a === b ? r.id : r.rule + "|" + r.text.en.body;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  steps = [...groups.values()].map((rs) => ({ type: "rule", rules: rs }));
  if (!steps.length) return;
  stepIdx = 0;
  $("explainPanel").hidden = false;
  document.body.classList.add("explaining");
  goTo(0);
}

function clipOfRule(r) {
  const ws = r.targets.map((t) => wordById.get(t.w));
  return [Math.min(...ws.map((w) => w.start_ms)), Math.max(...ws.map((w) => w.end_ms))];
}

function clearLetters() { document.querySelectorAll(".c.hl").forEach((s) => s.classList.remove("hl")); }

// hl = { word_id: [letter indexes] }
function lightHl(hl) {
  clearLetters();
  for (const [wid, idxs] of Object.entries(hl || {})) {
    const cs = els.get(wid)?.querySelectorAll(".c") || [];
    for (const i of idxs) cs[i]?.classList.add("hl");
  }
  reveal(document.querySelector(".c.hl"));
}

function lightLetters(rules) {
  clearLetters();
  for (const r of rules) for (const t of r.targets) {
    for (const s of els.get(t.w).querySelectorAll(".c")) {
      if (+s.dataset.from < t.to && +s.dataset.to > t.from) s.classList.add("hl");
    }
  }
  reveal(document.querySelector(".c.hl"));
}

// Keep the part being explained visible above the explanation panel.
function reveal(el) {
  if (!el) return;
  const r = el.getBoundingClientRect();
  const panelTop = $("explainPanel").hidden ? innerHeight : $("explainPanel").getBoundingClientRect().top;
  if (r.top < 80 || r.bottom > panelTop - 16) {
    scrollBy({ top: r.top - (panelTop - 80) / 2, behavior: "smooth" });
  }
}

function goTo(k) {
  stepIdx = Math.max(0, Math.min(steps.length - 1, k));
  renderStep();
  playStep(false);
}

function renderStep() {
  const s = steps[stepIdx];
  const t = UI[lang];
  $("exStep").textContent = `${t.step} ${stepIdx + 1} / ${steps.length}`;
  $("exPrev").disabled = stepIdx === 0;
  $("exNext").disabled = stepIdx === steps.length - 1;
  $("exSound").hidden = true;
  $("exBoard").hidden = true;
  $("exBasics").hidden = true;
  $("exBody").style.whiteSpace = "pre-line";
  if (s.type === "beat") {
    const b = s.beat;
    lightHl(s.hl);
    $("exTitle").textContent = b.title[lang];
    $("exBody").textContent = b.show[lang];
    $("exLen").hidden = true;
    if (b.sound) { $("exSound").hidden = false; $("exSound").textContent = b.sound[lang]; }
    $("exBasics").hidden = !s.recap;
    if (s.lastIntro) { learned.add(s.concept); saveLearned(); }
    return;
  }
  if (s.type === "listen") {
    clearLetters();
    reveal(els.get(words[s.a].id));
    $("exTitle").textContent = data.ui_text[lang].listen_first;
    $("exBody").textContent = t.listen_body;
    $("exLen").hidden = true;
  } else {
    const r = s.rules[0], txt = r.text[lang];
    lightLetters(s.rules);
    drawBoard(r, txt);
    $("exTitle").textContent = txt.title;
    let body = txt.body;
    if (s.rules.length > 1) body += "\n\n" + data.ui_text[lang].repeated.replace("{n}", s.rules.length);
    $("exBody").textContent = body;
    $("exBody").style.whiteSpace = "pre-line";
    $("exLen").hidden = !txt.length;
    $("exLen").textContent = txt.length || "";
  }
}

// Chalkboard for one rule: the word(s) written large with the rule's letters in yellow,
// and the rule itself as a formula underneath (e.g.  ل + رّ  →  skip ل · double ر).
function drawBoard(r, txt) {
  const board = $("exBoard");
  board.replaceChildren();
  board.hidden = false;
  const wordsRow = document.createElement("div");
  wordsRow.className = "xb-words";
  for (const t of r.targets) {
    const w = wordById.get(t.w), we = document.createElement("span");
    let pos = 0;
    for (const cl of w.text.match(/\P{M}\p{M}*|\p{M}+/gu)) {
      const c = document.createElement("span");
      if (pos < t.to && pos + cl.length > t.from) c.className = "y";
      c.textContent = cl;
      we.append(c);
      pos += cl.length;
    }
    wordsRow.append(we, " ");
  }
  board.append(wordsRow);
  if (txt.formula) {
    const f = document.createElement("div");
    f.className = "xb-formula";
    for (const part of txt.formula.parts) {
      const e = document.createElement("span");
      const op = part === "+" || part === "=" || part === "∈";
      e.className = op ? "op" : "box";
      e.textContent = part === "∈" ? "is one of" : part;
      f.append(e);
    }
    const res = document.createElement("div");
    res.className = "res";
    res.textContent = "→ " + txt.formula.result + (txt.length ? " · " + txt.length : "");
    f.append(res);
    board.append(f);
  }
}

// The ustaad's script for one step: just the explanation, spoken.
// (No automatic replays: the learner taps 🔊 Hear it when they want the reciter.)
// When a step finishes and Auto is on, move to the next step by itself.
let auto = true;
function playStep() {
  const s = steps[stepIdx];
  let script;
  if (s.type === "beat") {
    script = beatScript(s.beat);
  } else {
    const ua = data.ui_audio?.[lang];
    const rep = s.rules.length > 1 && ua?.repeated[String(Math.min(s.rules.length, 12))];
    script = [...speechScript(s.rules[0].text[lang].speech), rep && { voice: rep }];
  }
  runScript(script.filter(Boolean), () => {
    if (auto && stepIdx < steps.length - 1) {
      seq = { timer: setTimeout(() => goTo(stepIdx + 1), 900) };
    }
  });
}

// "🔊 Hear it": the reciter, for the letters this step is about.
function hearStep() {
  const s = steps[stepIdx];
  const clip = s.type === "beat" ? hlClip(s.hl) : clipOfRule(s.rules[0]);
  playClip(clip[0], clip[1], { follow: true });
}

// Spoken parts -> playable script. A sentence like
//   "This letter is" [Arabic voice: بَاء] "It has a line underneath, so it says" [Arabic voice: بِ]
// plays its pieces back to back. {clip} parts are the real reciter.
function speechScript(parts) {
  const out = [];
  for (const p of parts || []) {
    if (out.length) out.push({ pause: 120 });
    if (p.clip) out.push({ clip: [wordById.get(p.clip[0]).start_ms, wordById.get(p.clip[1]).end_ms] });
    else if (p.audio) out.push({ voice: p.audio });
  }
  return out;
}

// A beat's steps -> playable script.
function beatScript(b) {
  const span = (a, z) => [wordById.get(a).start_ms, wordById.get(z).end_ms];
  return (b.steps || ["say"]).flatMap((st) => {
    if (st === "say") return speechScript(b.speech?.[lang]);
    if (st.pause) return { pause: st.pause };
    if (st.word) return { clip: span(st.word, st.word), slow: st.slow };
    if (st.range) return { clip: span(st.range[0], st.range[1]), slow: st.slow, follow: true };
    if (st.ayah) {
      const a = data.ayahs.find((x) => x.key === st.ayah);
      return { clip: span(a.words[0].id, a.words[a.words.length - 1].id), slow: st.slow, follow: true };
    }
  });
}

// The words a beat points at, as one clip (for the 🐢 button).
function hlClip(hl) {
  const ws = Object.keys(hl || {}).map((id) => wordById.get(id)).filter(Boolean);
  if (!ws.length) return [words[0].start_ms, words[words.length - 1].end_ms];
  return [Math.min(...ws.map((w) => w.start_ms)), Math.max(...ws.map((w) => w.end_ms))];
}

function closeExplain() {
  stop();
  clearLetters();
  markSelection(-1, -1);
  $("explainPanel").hidden = true;
  document.body.classList.remove("explaining");
}

// ---------------------------------------------------------------- modes, language, buttons
function setMode(m) {
  mode = m;
  document.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("on", b.dataset.mode === m));
  document.body.classList.toggle("explain-mode", m === "explain");
  $("recitePanel").hidden = m !== "recite";
  if (m === "recite") closeExplain();
  $("hint").textContent = UI[lang][m];
  stop();
}

function applyLang() {
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-lang]").forEach((b) => b.classList.toggle("on", b.dataset.lang === lang));
  document.querySelectorAll("[data-t]").forEach((el) => (el.textContent = UI[lang][el.dataset.t]));
  $("hint").textContent = UI[lang][mode];
  if (!$("explainPanel").hidden) goTo(stepIdx);   // re-teach this step in the new language
}

document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => setMode(b.dataset.mode)));
document.querySelectorAll("[data-lang]").forEach((b) => (b.onclick = () => { lang = b.dataset.lang; applyLang(); }));
$("playAll").onclick = () => { setMode("recite"); markSelection(-1, -1); playRange(0, words.length - 1); };
$("replay").onclick = () => lastPlayed && lastPlayed();
$("exPrev").onclick = () => goTo(stepIdx - 1);
$("exNext").onclick = () => goTo(stepIdx + 1);
$("exAgain").onclick = () => playStep(false);
$("exHear").onclick = hearStep;
$("exClose").onclick = closeExplain;
$("learnBtn").onclick = () => { location.href = "lesson.html?id=01"; };
$("exBasics").onclick = () => {   // reminder -> teach the concept again from zero
  const s = steps[stepIdx];
  steps.splice(stepIdx, 1, ...conceptSteps(s.concept, s.hl, true));
  goTo(stepIdx);
};
$("resetLearned").onclick = () => { learned.clear(); saveLearned(); $("resetLearned").textContent = UI[lang].reset_done; };
$("exAuto").onclick = () => {
  auto = !auto;
  $("exAuto").classList.toggle("on", auto);
  $("exAuto").setAttribute("aria-pressed", auto);
};
document.addEventListener("keydown", (e) => {
  if ($("explainPanel").hidden) return;
  if (e.key === "ArrowLeft") goTo(stepIdx + 1);   // RTL: left = forward
  if (e.key === "ArrowRight") goTo(stepIdx - 1);
  if (e.key === "Escape") closeExplain();
});

init().catch((e) => {
  $("sub").textContent = "Failed to load: " + e.message;
  console.error(e);
});
