# Quran Ustaad

I grew up learning to recite the Quran from a hujur who sat next to me and stopped me every time I got a word wrong. He would say the word, tell me why it is read that way, and make me repeat it. Most Quran apps play the recitation and colour the text, but none of them do that part.

This project is my attempt at it. You open a surah, tap the word you are stuck on, and the app recites that exact word and explains the tajweed rules sitting on it.

It is an early prototype. Right now it covers Surah Al-Fatiha only, and the teaching still needs a lot of work before I would put it in front of a real learner.

![Explaining a word](docs/screenshots/explain-wide.png)

## What works today

- **Tap a word, hear that word.** The recitation is cut at the exact start and end of each word, so you hear only what you tapped.
- **Drag across words** to hear a longer part read the way the reciter joins it.
- **Stuck mode.** Tap a word and a chalkboard opens with each rule in that word: the letters in colour, the rule written as a small formula, and a spoken explanation.
- **Play the whole surah** with each word lighting up as it is recited.
- English and Bangla text. The newer explanation style is written in English first.

## How it is built

There are two parts, and most of the interesting work is in the first one.

**1. The content pipeline (Python, in `pipeline/`)**

Nothing is looked up while you use the app. Everything is prepared ahead of time and saved as plain files.

- `build_surah.py` downloads the Uthmani text, the recitation and the per-word timestamps from the public Quran.com API, joins them, and refuses to write anything if a word is missing a timestamp or the timings overlap.
- `tajweed.py` is a small rule engine I wrote for Hafs. It reads the letters and marks of each word and works out which rules apply: the different kinds of madd, noon and meem sakin rules, qalqalah, lam shamsiyyah and qamariyyah, heavy and light ra, the lam in the name of Allah, and so on. Rules are attached to letters, not words, because many of them depend on the next word.
- The build compares my engine's output with the tajweed tags Quran.com publishes and reports any disagreement.
- `speech.py` and `build_tts.py` turn each explanation into audio. One thing I cared about here: an English voice should never try to pronounce Arabic. So every sentence is split into pieces. The explanation goes to an English or Bangla voice, Arabic letter names and syllables go to an Arabic voice, and actual words from the ayah are played from the reciter. The audio is cached by a hash of the text, so changing one sentence re-records one file.

**2. The app (plain HTML, CSS and JavaScript, in `web/`)**

No framework and no build step. It loads the surah audio once with the Web Audio API and plays slices of it, which is what makes single-word playback accurate.

## Running it

You need Python 3.10 or newer.

```
python -m venv .venv
.venv/Scripts/python -m pip install edge-tts      # on Mac/Linux: .venv/bin/python

python pipeline/build_surah.py                    # text, timings, rules
python pipeline/build_lesson.py 001_001
python pipeline/build_board.py 01_natural_madd
.venv/Scripts/python pipeline/build_tts.py        # records the explanations

python -m http.server 8765 --bind 127.0.0.1 -d web
```

Then open http://127.0.0.1:8765

The audio files are not in this repository. The first build downloads the recitation and records the explanation audio, which takes a few minutes.

## Project layout

```
pipeline/   Python scripts that build all content
content/    Explanation text and lesson scripts, written by hand
web/        The app
web/data/   Output of the pipeline (JSON)
```

## What is not good yet

- The explanations are correct as far as I have checked, but they do not yet feel like a teacher talking to you. This is the main thing I am working on.
- The explanation voices are text to speech. A real teacher's voice would be much better.
- Only Al-Fatiha is built. The pipeline can build other surahs, but the rule engine has only been checked against this one.
- The rule engine assumes you stop at the end of every ayah. It has not been reviewed by a qualified qari, and it needs to be before anyone relies on it.
- The app cannot listen to you recite. That is the hardest part of what a hujur does and I have not started on it.

## Credits

- Quran text, word timings and recitation audio come from the [Quran.com API](https://api-docs.quran.com/). The reciter is Mishary Rashid Alafasy.
- Explanation audio is generated with [edge-tts](https://github.com/rany2/edge-tts).
- The chalkboard style of explaining a rule is inspired by the Arabic101 YouTube channel.

The recitation audio is used here for a personal prototype. It belongs to its owners and is not redistributed in this repository.
