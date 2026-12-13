"""
TTS stage: record every spoken explanation as an MP3 (free Microsoft Edge neural voices via edge-tts).

Runs AFTER build_surah.py. Reads web/data/<surah>.json, records every unique "speech" text
per language, and writes the audio paths back into the same JSON.

Caching: the file name is a hash of (voice + rate + text). Re-running only records new or changed
sentences, so editing one explanation costs one recording, not 200.

Usage:  .venv/Scripts/python pipeline/build_tts.py [--surah 1]
"""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
VOICES = {
    "en": {"voice": "en-US-AndrewNeural", "rate": "-8%"},
    "bn": {"voice": "bn-BD-PradeepNeural", "rate": "-8%"},
    "ar": {"voice": "ar-SA-HamedNeural", "rate": "-15%"},   # all Arabic sounds inside explanations
}
CONCURRENCY = 4


def path_for(lang: str, text: str) -> str:
    v = VOICES[lang]
    h = hashlib.sha1(f"{v['voice']}|{v['rate']}|{text}".encode("utf-8")).hexdigest()[:16]
    return f"audio/tts/{lang}/{h}.mp3"


async def record(sem, lang, text, rel, stats):
    out = WEB / rel
    if out.exists() and out.stat().st_size > 0:
        stats["cached"] += 1
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    async with sem:
        for attempt in range(3):
            try:
                await edge_tts.Communicate(text, VOICES[lang]["voice"], rate=VOICES[lang]["rate"]).save(str(out))
                stats["new"] += 1
                return
            except Exception as e:  # network hiccups: retry
                if attempt == 2:
                    raise RuntimeError(f"TTS failed for [{lang}] {text[:60]}...: {e}")
                await asyncio.sleep(1.5)


async def main(surah: int):
    data_file = WEB / "data" / f"{surah:03d}.json"
    data = json.loads(data_file.read_text(encoding="utf-8"))
    jobs = {}  # rel path -> (lang, text)

    def want(lang, text):
        rel = path_for(lang, text)
        jobs[rel] = (lang, text)
        return rel

    def want_parts(lang, parts):
        """Spoken parts: local-language text -> local voice, {ar} -> Arabic voice, {clip} -> reciter (no TTS)."""
        for p in parts:
            if "say" in p:
                p["audio"] = want(lang, p["say"])
            elif "ar" in p:
                p["audio"] = want("ar", p["ar"])

    # 1) every rule explanation
    for r in data["rules"]:
        for lang, t in r["text"].items():
            t.pop("audio", None)
            want_parts(lang, t["speech"])

    # 2) the ustaad's linking phrases
    data["ui_audio"] = {}
    max_rep = 12
    for lang, ui in data["ui_text"].items():
        data["ui_audio"][lang] = {
            "repeated": {str(n): want(lang, ui["repeated"].replace("{n}", str(n)) + ("।" if lang == "bn" else "."))
                         for n in range(2, max_rep + 1)},
        }

    # 3) hand-written lessons: every beat (and concept beat) with spoken text
    lesson_files = sorted((WEB / "data").glob(f"lesson_{surah:03d}_*.json"))
    lessons = {}
    for lf in lesson_files:
        les = json.loads(lf.read_text(encoding="utf-8"))
        beats = [b for s in les["sections"] for b in s["beats"] if "speech" in b]
        for c in les["concepts"].values():
            beats += c["intro"] + [c["recap"]]
        for b in beats:
            b.pop("audio", None)
            for l, parts in b["speech"].items():
                want_parts(l, parts)
        lessons[lf] = les

    # 4) chalkboard lessons: every scene's narration
    for bf in sorted((WEB / "data").glob("board_*.json")):
        board = json.loads(bf.read_text(encoding="utf-8"))
        for sc in board["scenes"]:
            for l, parts in sc["speech"].items():
                want_parts(l, parts)
        lessons[bf] = board

    print(f"TTS: {len(jobs)} unique sentences ({', '.join(f'{l}: {v['voice']}' for l, v in VOICES.items())})")
    stats = {"new": 0, "cached": 0}
    sem = asyncio.Semaphore(CONCURRENCY)
    await asyncio.gather(*(record(sem, l, t, rel, stats) for rel, (l, t) in jobs.items()))

    # validate: every referenced file exists and is non-empty
    missing = [rel for rel in jobs if not (WEB / rel).exists() or (WEB / rel).stat().st_size == 0]
    if missing:
        raise SystemExit(f"VALIDATION FAILED: {len(missing)} audio files missing, e.g. {missing[:3]}")

    data["tts"] = {l: v["voice"] for l, v in VOICES.items()}
    data_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for lf, les in lessons.items():
        lf.write_text(json.dumps(les, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  updated {lf.relative_to(ROOT)}")
    size = sum((WEB / rel).stat().st_size for rel in jobs) // 1024
    print(f"  OK: {stats['new']} recorded, {stats['cached']} reused from cache, {size} KB total")
    print(f"  updated {data_file.relative_to(ROOT)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--surah", type=int, default=1)
    asyncio.run(main(p.parse_args().surah))
