"""
Turn a spoken sentence into PARTS so that no Arabic is ever said by the English/Bangla voice.

Markup inside spoken text:
  {ar:بِسْ}          -> said by a native Arabic voice (syllables, letter names, examples)
  {w:1:1:2}          -> the real reciter's clip of that word
  {w:1:1:1-1:1:2}    -> the reciter's clip from word A to word B (connected)
Any other Arabic left in English text: a lone letter is said as its Arabic NAME by the
Arabic voice (ب -> «بَاء»); an Arabic word is said by the Arabic voice.

Output: [{"say": "..."} | {"ar": "..."} | {"clip": ["1:1:1", "1:1:2"]}, ...]
"""

import re
import unicodedata

AR = r"؀-ۿݐ-ݿࢠ-ࣿ"
MARKUP = re.compile(r"\{(ar|w):([^}]+)\}")
ARABIC_RUN = re.compile(f"[{AR}]+")
ARABIC_IN_BRACKETS = re.compile(rf"\s*\(\s*[{AR}\s]+\)")

# Letter names as an Arabic speaker says them (fully vowelled for the TTS).
AR_LETTER_NAMES = {
    "ا": "أَلِف", "ب": "بَاء", "ت": "تَاء", "ث": "ثَاء", "ج": "جِيم", "ح": "حَاء", "خ": "خَاء",
    "د": "دَال", "ذ": "ذَال", "ر": "رَاء", "ز": "زَاي", "س": "سِين", "ش": "شِين", "ص": "صَاد",
    "ض": "ضَاد", "ط": "طَاء", "ظ": "ظَاء", "ع": "عَيْن", "غ": "غَيْن", "ف": "فَاء", "ق": "قَاف",
    "ك": "كَاف", "ل": "لَام", "م": "مِيم", "ن": "نُون", "ه": "هَاء", "و": "وَاو", "ي": "يَاء",
    "ء": "هَمْزَة", "أ": "هَمْزَة", "إ": "هَمْزَة", "ؤ": "هَمْزَة", "ئ": "هَمْزَة", "ٱ": "هَمْزَةُ الْوَصْل",
}


def clean_text(lang: dict, text: str) -> str:
    """Tidy a non-Arabic piece for the local voice."""
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"(\S[^()]{0,30}?) \(\1\)", r"\1", text)      # "rā (rā)" -> "rā"
    for a, b in lang.get("speak_replace", {}).items():
        text = text.replace(a, b)
    if lang["lang"] == "en":
        text = unicodedata.normalize("NFKD", text)
        text = "".join(c for c in text if not unicodedata.combining(c)).replace("ʿ", "").replace("ʾ", "")
    return re.sub(r"\s+", " ", text).strip()


def _plain(lang: dict, text: str, parts: list):
    """Text without markup: split out any remaining Arabic."""
    text = ARABIC_IN_BRACKETS.sub("", text)
    pos = 0
    for m in ARABIC_RUN.finditer(text):
        if m.start() < pos:
            continue
        _say(lang, text[pos:m.start()], parts)
        run = m.group(0)
        after = re.match(r"\s*\([^)]*\)", text[m.end():])
        skip = after.end() if (after and len(run) == 1) else 0   # "ب (ba)": the name is said already
        if not re.search(r"[ء-ؿف-يٱ]", run):   # real letters (U+0640 tatweel excluded)
            pass                                                  # only marks / tatweel: nothing to say
        elif len(run) == 1 and lang["lang"] != "en" and run in lang["letters"]:
            _say(lang, lang["letters"][run], parts)          # Bangla: local letter name is fine
        elif len(run) == 1:
            if run in AR_LETTER_NAMES:
                parts.append({"ar": AR_LETTER_NAMES[run]})
        else:
            parts.append({"ar": run})
        pos = m.end() + skip
    _say(lang, text[pos:], parts)


def _say(lang, text, parts):
    t = clean_text(lang, text)
    if not re.search(r"\w", t):                                 # punctuation only -> drop
        return
    if not (parts and "say" in parts[-1]):
        t = t.lstrip(" .,;:!?।")                                # don't start a new part with punctuation
    if parts and "say" in parts[-1]:
        parts[-1]["say"] += " " + t
    else:
        parts.append({"say": t})


def segments(lang: dict, text: str) -> list:
    parts = []
    pos = 0
    for m in MARKUP.finditer(text):
        _plain(lang, text[pos:m.start()], parts)
        kind, val = m.groups()
        if kind == "ar":
            parts.append({"ar": val.strip()})
        else:
            a, _, b = val.strip().partition("-")
            parts.append({"clip": [a, b or a]})
        pos = m.end()
    _plain(lang, text[pos:], parts)
    return parts
