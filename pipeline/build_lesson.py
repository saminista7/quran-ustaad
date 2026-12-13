"""
Lesson stage: validate a hand-written ayah lesson and prepare it for the app.

Reads  content/lessons/<surah>_<ayah>.json + content/concepts.json + web/data/<surah>.json
Writes web/data/lesson_<surah>_<ayah>.json

Checks (build fails if any is wrong):
  - every highlighted word exists and every letter index exists in that word
  - every referenced concept exists, and every audio step points at real words
Prints every highlight as actual Arabic letters so a human can eyeball it.

Usage:  python pipeline/build_lesson.py 001_001
"""

import json
import sys
import unicodedata
from pathlib import Path

from speech import segments, MARKUP

ROOT = Path(__file__).resolve().parent.parent
LANGS = ["en", "bn"]


def clusters(text):
    """Same split as the app: a base character followed by its combining marks."""
    out = []
    for ch in text:
        if unicodedata.category(ch).startswith("M") and out:
            out[-1] += ch
        else:
            out.append(ch)
    return out


def main(lesson_id: str):
    surah = lesson_id.split("_")[0]
    lesson = json.loads((ROOT / "content" / "lessons" / f"{lesson_id}.json").read_text(encoding="utf-8"))
    concepts = json.loads((ROOT / "content" / "concepts.json").read_text(encoding="utf-8"))
    concepts.pop("_about", None)
    data = json.loads((ROOT / "web" / "data" / f"{surah}.json").read_text(encoding="utf-8"))
    words = {w["id"]: w["text"] for a in data["ayahs"] for w in a["words"]}
    langs = {l: json.loads((ROOT / "content" / "rules" / f"{l}.json").read_text(encoding="utf-8")) for l in LANGS}
    errors, review = [], []

    def check_hl(hl, where):
        for wid, idxs in (hl or {}).items():
            if wid not in words:
                errors.append(f"{where}: unknown word {wid}")
                continue
            cl = clusters(words[wid])
            bad = [i for i in idxs if i < 0 or i >= len(cl)]
            if bad:
                errors.append(f"{where}: word {wid} has {len(cl)} letters, bad index {bad}")
            else:
                review.append(f"{where:<34} {wid}: " + " ".join(cl[i] for i in idxs))

    def check_steps(steps, where):
        for s in steps or []:
            if s == "say" or "pause" in s:
                continue
            ids = [s["word"]] if "word" in s else s.get("range", [])
            for wid in ids:
                if wid not in words:
                    errors.append(f"{where}: step refers to unknown word {wid}")
            if "ayah" in s and not any(w.startswith(s["ayah"] + ":") for w in words):
                errors.append(f"{where}: unknown ayah {s['ayah']}")

    def prep(beat, where):
        """Fill in the spoken text for each language, validate."""
        for l in LANGS:
            if l not in beat["title"] or l not in beat["show"]:
                errors.append(f"{where}: missing '{l}' text")
                return
        stop = {"en": ". ", "bn": "। "}
        beat["speech"] = {}
        for l in LANGS:
            raw = beat.get("say", {}).get(l) or (beat["title"][l] + stop[l] + beat["show"][l])
            beat["speech"][l] = segments(langs[l], raw.replace("\n", " "))
            for kind, val in MARKUP.findall(raw):          # {w:...} must point at real words
                if kind == "w":
                    for wid in val.split("-"):
                        if wid.strip() not in words:
                            errors.append(f"{where}: {{w:{val}}} refers to unknown word {wid}")
        check_steps(beat.get("steps"), where)
        check_hl(beat.get("hl"), where)

    used = set()
    sections = [{"id": "intro", "beats": lesson["intro"]}]
    sections += [{"id": wid, "word": wid, "beats": bs} for wid, bs in lesson["words"].items()]
    sections += [{"id": "outro", "beats": lesson["outro"]}]
    for sec in sections:
        if sec.get("word") and sec["word"] not in words:
            errors.append(f"section for unknown word {sec['word']}")
        for n, b in enumerate(sec["beats"]):
            where = f"{sec['id']}#{n + 1}"
            if "concept" in b:
                if b["concept"] not in concepts:
                    errors.append(f"{where}: unknown concept '{b['concept']}'")
                used.add(b["concept"])
                check_hl(b.get("hl"), where + f" ({b['concept']})")
            else:
                prep(b, where)

    for cid in used:
        c = concepts[cid]
        for n, b in enumerate(c["intro"]):
            prep(b, f"concept {cid} intro#{n + 1}")
        prep(c["recap"], f"concept {cid} recap")

    print(f"Lesson {lesson_id}: {sum(len(s['beats']) for s in sections)} beats, {len(used)} concepts")
    print("  Highlights (check these are the right letters):")
    for r in review:
        print("   ", r)
    if errors:
        print("VALIDATION FAILED:")
        for e in errors:
            print("  -", e)
        sys.exit(1)

    out = {"ayah": lesson["ayah"], "title": lesson["title"], "sections": sections,
           "concepts": {cid: concepts[cid] for cid in sorted(used)}}
    path = ROOT / "web" / "data" / f"lesson_{lesson_id}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  OK: wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1] if len(sys.argv) > 1 else "001_001")
