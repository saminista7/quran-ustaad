"""
Board-lesson stage: validate a chalkboard lesson and prepare it for the app.

Reads  content/board/<name>.json + web/data/<surah>.json
Writes web/data/board_<id>.json   (then run build_tts.py to record the narration)

Checks: every word id exists, every highlighted letter index exists, every ayah exists.

Usage:  python pipeline/build_board.py 01_natural_madd
"""

import json
import sys
import unicodedata
from pathlib import Path

from speech import segments, MARKUP

ROOT = Path(__file__).resolve().parent.parent


def clusters(text):
    out = []
    for ch in text:
        if unicodedata.category(ch).startswith("M") and out:
            out[-1] += ch
        else:
            out.append(ch)
    return out


def main(name: str):
    src = json.loads((ROOT / "content" / "board" / f"{name}.json").read_text(encoding="utf-8"))
    data = json.loads((ROOT / "web" / "data" / f"{src['surah']:03d}.json").read_text(encoding="utf-8"))
    words = {w["id"]: w["text"] for a in data["ayahs"] for w in a["words"]}
    ayahs = {a["key"] for a in data["ayahs"]}
    en = json.loads((ROOT / "content" / "rules" / "en.json").read_text(encoding="utf-8"))
    errors = []

    for n, sc in enumerate(src["scenes"], start=1):
        where = f"scene {n}"
        sc["speech"] = {"en": segments(en, sc["say"])}
        for kind, val in MARKUP.findall(sc["say"]):
            if kind == "w":
                errors += [f"{where}: unknown word {w}" for w in val.split("-") if w.strip() not in words]
        errors += [f"{where}: clip refers to unknown word {w}" for w in sc.get("clip", []) if w not in words]
        errors += [f"{where}: unknown ayah {a}" for a in sc.get("ayahs", []) if a not in ayahs]
        for el in sc.get("board", []):
            if el["type"] != "word":
                continue
            if el["w"] not in words:
                errors.append(f"{where}: unknown word {el['w']}")
                continue
            cl = clusters(words[el["w"]])
            bad = [i for i in el.get("hl", []) if i >= len(cl)]
            if bad:
                errors.append(f"{where}: word {el['w']} has {len(cl)} letters, bad index {bad}")
            elif el.get("hl"):
                print(f"  {where:<9} {el['w']}: highlights " + " ".join(cl[i] for i in el["hl"]))

    if errors:
        print("VALIDATION FAILED:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    out = ROOT / "web" / "data" / f"board_{src['id']}.json"
    out.write_text(json.dumps(src, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  OK: {len(src['scenes'])} scenes -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1] if len(sys.argv) > 1 else "01_natural_madd")
