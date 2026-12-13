"""
Content pipeline: build one surah's sync data for the app.

What it does (the "ETL" pattern):
  Extract   - download Quran words (text) + a reciter's audio + word timings from the Quran.com public API
  Transform - clean the timings and join each word with its start/end time in the audio
  Validate  - refuse to write output if anything looks wrong (missing word, overlapping time, ...)
  Load      - write web/data/<surah>.json and web/audio/<surah>_<reciter>.mp3

Usage:  python pipeline/build_surah.py            (defaults to Surah 1, Mishary Alafasy)
        python pipeline/build_surah.py --surah 1 --reciter 7
"""

import argparse
import json
import re
import string
import sys
import unicodedata
import urllib.request
from pathlib import Path

from tajweed import Engine, QURANCOM_MAP
from speech import segments

ROOT = Path(__file__).resolve().parent.parent
RULES_DIR = ROOT / "content" / "rules"
LANGS = ["en", "bn"]
TAJWEED_API = "https://api.quran.com/api/v4/quran/verses/uthmani_tajweed?chapter_number={surah}"
OUT_DATA = ROOT / "web" / "data"
OUT_AUDIO = ROOT / "web" / "audio"

TEXT_API = "https://api.quran.com/api/v4/verses/by_chapter/{surah}?words=true&word_fields=text_uthmani&per_page=300"
AUDIO_API = "https://api.qurancdn.com/api/qdc/audio/reciters/{reciter}/audio_files?chapter={surah}&segments=true"

RECITERS = {7: {"slug": "alafasy", "name": "Mishary Rashid Alafasy"}}


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "quran-ustaad-pipeline/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  audio already downloaded: {dest.name}")
        return
    req = urllib.request.Request(url, headers={"User-Agent": "quran-ustaad-pipeline/0.1"})
    with urllib.request.urlopen(req, timeout=300) as r:
        dest.write_bytes(r.read())
    print(f"  downloaded {dest.name} ({dest.stat().st_size // 1024} KB)")


def build(surah: int, reciter: int) -> dict:
    rec = RECITERS[reciter]

    # ---- Extract -----------------------------------------------------------
    print("1/4 Extract: fetching text and timings...")
    verses = get_json(TEXT_API.format(surah=surah))["verses"]
    audio = get_json(AUDIO_API.format(surah=surah, reciter=reciter))["audio_files"][0]
    timings = {t["verse_key"]: t for t in audio["verse_timings"]}

    # ---- Transform ---------------------------------------------------------
    print("2/4 Transform: joining words with their audio timings...")
    ayahs = []
    for v in verses:
        key = v["verse_key"]
        # Only real words (the API also returns an "end" marker glyph for the ayah number).
        words = [w for w in v["words"] if w["char_type_name"] == "word"]
        # Raw segments are [word_position, start_ms, end_ms]; the API sometimes contains
        # malformed leftovers like [1] -> drop anything that isn't a full triple.
        segs = {s[0]: (s[1], s[2]) for s in timings[key]["segments"] if len(s) == 3}

        out_words = []
        for w in words:
            pos = w["position"]
            if pos not in segs:
                raise ValueError(f"{key} word {pos} ({w['text_uthmani']}) has no audio timing")
            start, end = segs[pos]
            out_words.append({
                "id": f"{key}:{pos}",
                "position": pos,
                "text": w["text_uthmani"],
                "translit": (w.get("transliteration") or {}).get("text"),
                "meaning_en": (w.get("translation") or {}).get("text"),
                "start_ms": start,
                "end_ms": end,
            })
        ayahs.append({
            "key": key,
            "number": v["verse_number"],
            "start_ms": timings[key]["timestamp_from"],
            "end_ms": timings[key]["timestamp_to"],
            "words": out_words,
        })

    audio_file = f"{surah:03d}_{rec['slug']}.mp3"
    return {
        "surah": surah,
        "reciter": {"id": reciter, "name": rec["name"]},
        "audio": {"file": f"audio/{audio_file}", "source_url": audio["audio_url"], "duration_ms": audio["duration"]},
        "source": "Text, word timings and audio via the Quran.com API (api.quran.com / qurancdn.com). Prototype use only.",
        "ayahs": ayahs,
    }


def build_rules(data: dict) -> None:
    """Run the tajweed engine and attach rendered explanations (all languages) to data."""
    print("2b  Tajweed: detecting rules and writing explanations...")
    engine = Engine(data["ayahs"])
    occ = engine.run()
    langs = {l: json.loads((RULES_DIR / f"{l}.json").read_text(encoding="utf-8")) for l in LANGS}

    rules_out = []
    for n, o in enumerate(occ):
        # targets: group units by word -> [{"w": word_id, "from": char, "to": char}]
        by_word = {}
        for ui in o["targets"]:
            u = engine.units[ui]
            wid = engine.words[u.word]["id"]
            lo, hi = by_word.get(wid, (u.start, u.end))
            by_word[wid] = (min(lo, u.start), max(hi, u.end))
        targets = [{"w": w, "from": a, "to": b} for w, (a, b) in by_word.items()]
        text = {l: render(langs[l], o["rule"], o["params"]) for l in LANGS}
        rules_out.append({"id": n, "rule": o["rule"], "ayah": engine.words[engine.units[o["targets"][0]].word]["id"].rsplit(":", 1)[0],
                          "targets": targets, "text": text})
    data["rules"] = rules_out
    data["ui_text"] = {l: langs[l]["ui"] for l in LANGS}
    cross_check(data, rules_out)


class _Strict(dict):
    def __missing__(self, k):
        raise KeyError(k)


def render(lang: dict, rule: str, params: dict) -> dict:
    t = lang["rules"][rule]  # KeyError here = missing template -> build fails (good)
    p = dict(params)
    key = p.get("letter_key") or p.get("letter")
    p["letter_name"] = lang["letters"].get(key, key or "")
    p["next_name"] = lang["letters"].get(p.get("next"), p.get("next") or "")
    p["vowel_name"] = lang["vowels"].get(p.get("vowel"), "")
    p["why_name"] = lang["why"].get(p.get("why"), "")
    p["makhraj"] = lang["makhraj"].get(p.get("letter"), "")
    m = _Strict({k: ("" if v is None else v) for k, v in p.items()})
    fmt = lambda s, mm: string.Formatter().vformat(s, (), mm)
    # Screen text: use "body" if written, else the narration with {{ar:X}} shown as plain X
    body_tpl = t.get("body") or re.sub(r"\{\{ar:([^}]+)\}\}", r"\1", t["speak"])
    out = {"title": fmt(t["title"], m), "body": fmt(body_tpl, m)}
    if "length" in t:
        out["length"] = t["length"]
    if "formula" in t:   # the rule drawn as a formula on the board
        out["formula"] = {"parts": [fmt(x, m) for x in t["formula"]["parts"]],
                          "result": fmt(t["formula"]["result"], m)}
    # Spoken version: say letter NAMES instead of Arabic glyphs (TTS voices can't read them)
    if lang["lang"] == "en":
        # English: keep the Arabic glyph so the ARABIC voice says the letter's name (never the English voice)
        g = lambda k: "ا" if p.get(k) == "DAGGER" else (p.get(k) or "")
        sm = _Strict(dict(m, letter=g("letter"), letter_name=g("letter_key") or g("letter"),
                          next=g("next"), next_name=g("next")))
    else:
        sm = _Strict(dict(m, letter=p["letter_name"], next=p["next_name"]))
    stop = "। " if lang["lang"] == "bn" else ". "
    spoken = fmt(t["speak"], sm) if "speak" in t else fmt(t["title"], sm) + stop + fmt(t["body"], sm)
    out["speech"] = segments(lang, spoken)
    return out


AR = r"؀-ۿݐ-ݿࢠ-ࣿ"
ARABIC_RUN = re.compile(f"[{AR}]+")
ARABIC_IN_BRACKETS = re.compile(rf"\s*\(\s*[{AR}\s]+\)")


def speakable(lang: dict, text: str) -> str:
    """Turn display text into text a TTS voice can read naturally."""
    names = lang["letters"]
    text = ARABIC_IN_BRACKETS.sub("", text)                              # "(ٱ)", "(و)" -> gone
    text = ARABIC_RUN.sub(lambda mt: names.get(mt.group(0), ""), text)  # lone letters -> names, rest dropped
    text = re.sub(r"\(\s*\)", "", text)                                   # empty brackets left behind
    text = re.sub(r"(\S[^()]{0,30}?) \(\1\)", r"\1", text)                # "rā (rā)" -> "rā"
    for a, b in lang.get("speak_replace", {}).items():
        text = text.replace(a, b)
    if lang["lang"] == "en":
        text = unicodedata.normalize("NFKD", text)
        text = "".join(c for c in text if not unicodedata.combining(c)).replace("ʿ", "").replace("ʾ", "")
    return re.sub(r"\s+", " ", text).strip()


def cross_check(data: dict, rules_out: list) -> None:
    """Second opinion: every rule Quran.com tags in a word should also be found by our engine."""
    verses = get_json(TAJWEED_API.format(surah=data["surah"]))["verses"]
    ours = {}
    for r in rules_out:
        for t in r["targets"]:
            ours.setdefault(t["w"], set()).add(r["rule"])
    missing = []
    for v in verses:
        html = re.sub(r"<span class=end>.*?</span>", "", v["text_uthmani_tajweed"]).strip()
        for pos, wtxt in enumerate(html.split(" "), start=1):
            wid = f"{v['verse_key']}:{pos}"
            for cls in re.findall(r"<tajweed class=(\w+)>", wtxt):
                expected = QURANCOM_MAP.get(cls)
                if expected and not (expected & ours.get(wid, set())):
                    missing.append(f"{wid}: Quran.com says '{cls}', engine has {sorted(ours.get(wid, []))}")
    if missing:
        print("  CROSS-CHECK DISAGREEMENTS (review these):")
        for m in missing:
            print("   -", m)
    else:
        print(f"  cross-check OK: every Quran.com tajweed tag is covered ({len(rules_out)} rule occurrences found)")


def validate(data: dict) -> None:
    """Quality gate. In CI this is what stops a broken build from reaching users."""
    print("3/4 Validate: checking every word...")
    errors = []
    prev_end = 0
    count = 0
    for a in data["ayahs"]:
        if not a["words"]:
            errors.append(f"{a['key']}: no words")
        for w in a["words"]:
            count += 1
            if not w["text"]:
                errors.append(f"{w['id']}: empty text")
            if w["end_ms"] <= w["start_ms"]:
                errors.append(f"{w['id']}: end <= start ({w['start_ms']}..{w['end_ms']})")
            if w["start_ms"] < prev_end - 5:  # 5 ms tolerance for rounding
                errors.append(f"{w['id']}: overlaps previous word ({w['start_ms']} < {prev_end})")
            if w["end_ms"] > data["audio"]["duration_ms"] + 1000:
                errors.append(f"{w['id']}: ends after the audio file")
            prev_end = w["end_ms"]
    if errors:
        print("VALIDATION FAILED:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print(f"  OK: {len(data['ayahs'])} ayahs, {count} words, all timed and in order")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--surah", type=int, default=1)
    p.add_argument("--reciter", type=int, default=7)
    args = p.parse_args()

    data = build(args.surah, args.reciter)
    build_rules(data)
    validate(data)

    print("4/4 Load: writing output...")
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUT_AUDIO.mkdir(parents=True, exist_ok=True)
    download(data["audio"]["source_url"], ROOT / "web" / data["audio"]["file"])
    out = OUT_DATA / f"{args.surah:03d}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
