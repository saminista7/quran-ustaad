// Chalkboard lesson player.
// A lesson is a list of scenes. Each scene: the narrator speaks while the board shows the idea,
// then (optionally) the reciter says the example. Scenes advance by themselves, like a video,
// but the learner can pause, repeat or step at any time.
//
// Narration parts: local voice (mp3), Arabic voice (mp3), or the real reciter (clip of the surah).

const $ = (id) => document.getElementById(id);
const LESSON = new URLSearchParams(location.search).get("id") || "01";
const CLUSTERS = /\P{M}\p{M}*|\p{M}+/gu;
const toArabicDigits = (n) => String(n).replace(/\d/g, (d) => "٠١٢٣٤٥٦٧٨٩"[d]);

let lesson, data, buffer, ctx;
const wordById = new Map();
let idx = -1, run = 0, paused = false, sound = null, wordEls = new Map();

async function init() {
  lesson = await (await fetch(`data/board_${LESSON}.json`)).json();
  data = await (await fetch(`data/${String(lesson.surah).padStart(3, "0")}.json`)).json();
  for (const a of data.ayahs) for (const w of a.words) wordById.set(w.id, w);
  $("lessonTitle").textContent = $("startTitle").textContent = lesson.title;
  ctx = new (window.AudioContext || window.webkitAudioContext)();
  buffer = await ctx.decodeAudioData(await (await fetch(data.audio.file)).arrayBuffer());
  $("startBtn").disabled = false;
}

// ---------------------------------------------------------------- audio
function stopSound() {
  if (!sound) return;
  if (sound.src) { sound.src.onended = null; try { sound.src.stop(); } catch {} }
  if (sound.el) { sound.el.onended = sound.el.onerror = null; sound.el.pause(); }
  sound = null;
}
const sleep = (ms, token) => new Promise((res) => setTimeout(() => res(token === run), ms));

function voice(url, token) {
  return new Promise((res) => {
    const el = new Audio(url);
    sound = { el };
    el.onended = el.onerror = () => res(token === run);
    el.play().catch(() => res(token === run));
  });
}

function clip(fromId, toId, token, follow) {
  return new Promise((res) => {
    const from = wordById.get(fromId).start_ms, to = wordById.get(toId).end_ms;
    ctx.resume();
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    src.start(0, from / 1000, (to - from) / 1000);
    const t0 = ctx.currentTime;
    sound = { src };
    document.querySelector(".word")?.classList.add("playing");
    const tick = () => {
      if (sound?.src !== src) return;
      if (follow) {
        const pos = from + (ctx.currentTime - t0) * 1000;
        for (const [id, el] of wordEls) {
          const w = wordById.get(id);
          el.classList.toggle("on", pos >= w.start_ms && pos < w.end_ms);
        }
      }
      requestAnimationFrame(tick);
    };
    tick();
    src.onended = () => {
      document.querySelector(".word")?.classList.remove("playing");
      wordEls.forEach((el) => el.classList.remove("on"));
      res(token === run);
    };
  });
}

// ---------------------------------------------------------------- board drawing
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function arabicWord(text, hl, parent) {
  text.match(CLUSTERS).forEach((cl, i) => {
    const s = el("span", "c" + (hl?.includes(i) ? " hl" : ""), cl);
    parent.append(s);
  });
}

function drawElement(d) {
  if (d.type === "big") {
    const box = el("div", "el");
    box.append(el("div", "ar big", d.ar), el("div", "cap", d.caption));
    return box;
  }
  if (d.type === "letters") {
    const box = el("div", "el letters" + (d.small ? " small" : ""));
    d.items.forEach((t) => box.append(el("span", "", t)));
    return box;
  }
  if (d.type === "pairs") {
    const box = el("div", "pairs");
    for (const p of d.items) {
      const c = el("div", "el pair wait");   // revealed one by one as the narrator reaches each
      c.append(el("div", "ar", p.ar), el("div", "lab", p.label), el("div", "snd", p.sound));
      box.append(c);
    }
    return box;
  }
  if (d.type === "formula") {
    const box = el("div", "el formula");
    for (const p of d.parts) box.append(p === "+" ? el("span", "", "+") : el("span", "box" + (/[؀-ۿ]/.test(p) && !/[a-z]/i.test(p) ? " ar" : ""), p));
    box.append(el("div", "res", d.result));
    return box;
  }
  if (d.type === "word") {
    const box = el("div", "el");
    const w = el("div", "word");
    arabicWord(wordById.get(d.w).text, d.hl, w);
    box.append(w);
    if (d.under) box.append(el("div", "under", d.under));
    return box;
  }
  if (d.type === "compare") {
    const box = el("div", "el compare");
    d.items.forEach((i) => box.append(el("div", i.ok ? "ok" : "no", i.t)));
    return box;
  }
  return el("div", "el note", d.text);
}

// Letters this lesson is about, from the rule engine's data: word id -> [[from, to], ...]
function ruleSpans() {
  const spans = new Map();
  for (const r of data.rules) {
    if (!lesson.rules.includes(r.rule)) continue;
    for (const t of r.targets) {
      if (!spans.has(t.w)) spans.set(t.w, []);
      spans.get(t.w).push([t.from, t.to]);
    }
  }
  return spans;
}

function drawRecite(sc) {
  const spans = ruleSpans();
  const box = el("div", "el ayahs");
  wordEls = new Map();
  for (const key of sc.ayahs) {
    const a = data.ayahs.find((x) => x.key === key);
    for (const w of a.words) {
      const we = el("span", "w");
      let pos = 0;
      for (const cl of w.text.match(CLUSTERS)) {
        const s = el("span", "c", cl);
        const hit = (spans.get(w.id) || []).some(([f, t]) => pos < t && pos + cl.length > f);
        if (hit) s.dataset.rule = "1";
        if (hit && sc.highlight) s.classList.add("hl");
        we.append(s);
        pos += cl.length;
      }
      wordEls.set(w.id, we);
      box.append(we, " ");
    }
    box.append(el("span", "num", `﴿${toArabicDigits(a.number)}﴾`), " ");
  }
  return box;
}

function draw(sc) {
  const board = $("board");
  board.replaceChildren();
  wordEls = new Map();
  board.append(el("div", "el heading", sc.heading));
  if (sc.type === "recite") {
    board.append(drawRecite(sc), el("div", "el note", sc.note));
    if (!sc.highlight) {
      const b = el("button", "chalk-btn", "Show answers");
      b.onclick = () => { board.querySelectorAll("[data-rule]").forEach((s) => s.classList.add("hl")); b.remove(); };
      board.append(b);
    }
  } else {
    for (const d of sc.board) board.append(drawElement(d));
  }
  $("caption").textContent = sc.say.replace(/\{ar:([^}]+)\}/g, "$1").replace(/\{w:[^}]+\}/g, "…");
  $("count").textContent = `${idx + 1} / ${lesson.scenes.length}`;
  $("prev").disabled = idx === 0;
  $("next").disabled = idx === lesson.scenes.length - 1;
}

// ---------------------------------------------------------------- playing a scene
async function play(i) {
  idx = Math.max(0, Math.min(lesson.scenes.length - 1, i));
  const token = ++run;
  stopSound();
  paused = false;
  $("pause").textContent = "⏸";
  const sc = lesson.scenes[idx];
  draw(sc);

  for (const p of sc.speech.en) {
    if (p.say) document.querySelector(".pair.wait")?.classList.remove("wait");
    const ok = p.clip ? await clip(p.clip[0], p.clip[1], token) : await voice(p.audio, token);
    if (!ok) return;
    if (!(await sleep(120, token))) return;
  }
  if (sc.clip) {
    if (!(await sleep(350, token))) return;
    if (!(await clip(sc.clip[0], sc.clip[1], token))) return;
  }
  if (sc.type === "recite") {
    const first = data.ayahs.find((a) => a.key === sc.ayahs[0]).words[0];
    const lastA = data.ayahs.find((a) => a.key === sc.ayahs[sc.ayahs.length - 1]);
    if (!(await sleep(400, token))) return;
    if (!(await clip(first.id, lastA.words[lastA.words.length - 1].id, token, true))) return;
    if (!sc.highlight) return;                       // wait for the learner on "your turn"
  }
  if (!(await sleep(900, token))) return;
  if (idx < lesson.scenes.length - 1) play(idx + 1);
}

$("startBtn").onclick = () => play(0);
$("prev").onclick = () => play(idx - 1);
$("next").onclick = () => play(idx + 1);
$("replay").onclick = () => play(idx);
$("pause").onclick = () => {
  if (idx < 0) return;
  if (paused) { play(idx); return; }
  run++; stopSound(); paused = true;
  $("pause").textContent = "⏵";
};

init().catch((e) => { $("startTitle").textContent = "Failed to load: " + e.message; console.error(e); });
