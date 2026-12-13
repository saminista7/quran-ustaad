"""
Tajweed rule engine (Hafs 'an 'Asim), deterministic and language-neutral.

Input : the words of a surah (Uthmani text, Quran.com encoding), grouped by ayah.
Output: a list of rule *occurrences*. Each occurrence names a rule, the exact letters
        it applies to (may span two words), and parameters for the explanation text.

Assumptions (documented, not hidden):
  - The reader STOPS at the end of every ayah and CONNECTS words inside an ayah.
  - Reading starts at the beginning of an ayah.
  - Ra rules are the standard simplified set (own vowel, else previous vowel).

Glossary used in code:
  unit   = one base letter (or a small standing alif) with its marks
  next_* = the next unit inside the same ayah (we stop at ayah ends)
"""

import unicodedata
from dataclasses import dataclass, field

FATHA, DAMMA, KASRA = "َ", "ُ", "ِ"
FATHATAN, DAMMATAN, KASRATAN = "ً", "ٌ", "ٍ"
OPEN_TANWEEN = {"ࣰ": "an", "ࣱ": "un", "ࣲ": "in"}
SHADDA, SUKUN, SUKUN_UTH = "ّ", "ْ", "ۡ"
MADDAH, DAGGER, TATWEEL, WASLA = "ٓ", "ٰ", "ـ", "ٱ"
SILENT_MARKS = {"۟", "۠"}  # small rounded / rectangular zero: letter not pronounced

HAMZAS = set("ءأإؤئ")
THROAT = set("ءأإؤئهعحغخ")
IDGHAM_GHUNNAH = set("ينمو")
IDGHAM_NO_GHUNNAH = set("لر")
QALQALAH = set("قطبجد")
HEAVY = set("خصضغطقظ")
MAKHRAJ_NOTE = set("حعهذثز") | {"ء", "أ", "إ"}  # commonly confused letters (non-heavy)


@dataclass
class Unit:
    L: str                      # base letter, or "DAGGER" for a small standing alif
    start: int                  # char offset in the word text
    end: int
    word: int = -1              # global word index
    marks: set = field(default_factory=set)

    @property
    def vowel(self):
        if FATHA in self.marks: return "a"
        if KASRA in self.marks: return "i"
        if DAMMA in self.marks: return "u"
        return None

    @property
    def tanween(self):
        if FATHATAN in self.marks: return "an"
        if DAMMATAN in self.marks: return "un"
        if KASRATAN in self.marks: return "in"
        for m, t in OPEN_TANWEEN.items():
            if m in self.marks: return t
        return None

    @property
    def shadda(self): return SHADDA in self.marks
    @property
    def sukun(self): return SUKUN in self.marks or SUKUN_UTH in self.marks
    @property
    def bare(self): return not (self.marks - {MADDAH})
    @property
    def silent(self): return bool(self.marks & SILENT_MARKS)


def split_units(text: str) -> list[Unit]:
    units: list[Unit] = []
    for i, c in enumerate(text):
        if unicodedata.category(c) == "Mn":
            if c == DAGGER:
                if units and units[-1].L == TATWEEL and not units[-1].marks:
                    units[-1].L, units[-1].end = "DAGGER", i + 1      # ـٰ  (tatweel carrier)
                else:
                    units.append(Unit("DAGGER", i, i + 1))            # رَٰ (attached)
            elif units:
                units[-1].marks.add(c)
                units[-1].end = i + 1
        else:
            units.append(Unit(c, i, i + 1))
    return [u for u in units if u.L != TATWEEL]


class Engine:
    def __init__(self, ayahs):
        """ayahs: list of {"key", "words": [{"id", "text"}]}"""
        self.words = []        # global list: {"id", "text", "ayah", "pos", "last_in_ayah", "units": [idx]}
        self.units: list[Unit] = []
        for ai, a in enumerate(ayahs):
            for wi, w in enumerate(a["words"]):
                gw = len(self.words)
                idxs = []
                for u in split_units(w["text"]):
                    u.word = gw
                    idxs.append(len(self.units))
                    self.units.append(u)
                self.words.append({"id": w["id"], "text": w["text"], "ayah": ai, "pos": wi,
                                   "last_in_ayah": wi == len(a["words"]) - 1, "units": idxs})
        self.out = []
        self.consumed_shadda = set()
        self.done = set()      # unit indices already explained by a specific sakin rule

    # ---------- navigation helpers ----------
    def W(self, i): return self.words[self.units[i].word]

    def nxt(self, i):
        """Next unit in the same ayah (None at the ayah end = stop)."""
        j = i + 1
        if j >= len(self.units): return None
        return j if self.W(j)["ayah"] == self.W(i)["ayah"] else None

    def prv(self, i):
        j = i - 1
        if j < 0: return None
        return j if self.W(j)["ayah"] == self.W(i)["ayah"] else None

    def is_word_first(self, i): return self.W(i)["units"][0] == i
    def is_word_last(self, i): return self.W(i)["units"][-1] == i
    def is_ayah_last(self, i): return self.nxt(i) is None
    def ayah_first_word(self, i): return self.W(i)["pos"] == 0

    def wasla_silent(self, i):
        u = self.units[i]
        return u.L == WASLA and not self.ayah_first_word(i)

    def is_shamsi_lam(self, i):
        u, p, n = self.units[i], self.prv(i), self.nxt(i)
        return (u.L == "ل" and u.bare and p is not None and self.units[p].L == WASLA
                and self.is_word_first(p) and n is not None and self.units[n].shadda
                and self.W(n) is self.W(i))

    def sound_next(self, i):
        """Next *pronounced* unit (skips silent wasla and silent lam of al-)."""
        j = self.nxt(i)
        while j is not None:
            if self.wasla_silent(j) or self.is_shamsi_lam(j) or self.units[j].silent:
                j = self.nxt(j)
                continue
            return j
        return None

    def sound_prev_vowel(self, i):
        """Vowel of the nearest pronounced unit before i (for heavy/light decisions)."""
        j = self.prv(i)
        while j is not None:
            u = self.units[j]
            if self.wasla_silent(j) or self.is_shamsi_lam(j) or (u.L == "ل" and u.bare):
                j = self.prv(j)
                continue
            return u.vowel or ("a" if u.L in ("ا", "DAGGER") else None)
        return "a"  # starting the ayah: hamzat al-wasl of Allah is read with fatha

    def add(self, rule, targets, **params):
        self.out.append({"rule": rule, "targets": sorted(set(targets)), "params": params})

    # ---------- rules ----------
    def run(self):
        U = self.units
        for i, u in enumerate(U):
            if u.L == WASLA and self.is_word_first(i):
                self.r_wasla(i)
            if u.L == "ل":
                self.r_lam_al(i)
            if u.shadda and u.L == "ل":
                self.r_jalalah(i)
        for i, u in enumerate(U):
            self.r_madd(i)
            self.r_noon_meem(i)
            self.r_qalqalah(i)
            if u.shadda and i not in self.consumed_shadda:
                if u.L in "نم":
                    self.add("GHUNNAH_MUSHADDAD", [i], letter=u.L)
                else:
                    self.add("TASHDEED", [i], letter=u.L, vowel=u.vowel)
            if u.L == "ر":
                self.r_ra(i)
        for i, u in enumerate(U):
            if u.sukun and i not in self.done:
                self.add("SAKIN", [i], letter=u.L)
            if u.L in HEAVY:
                self.add("HEAVY_LETTER", [i], letter=u.L, vowel=u.vowel)
            elif u.L in MAKHRAJ_NOTE:
                self.add("MAKHRAJ", [i], letter=u.L)
            if self.is_ayah_last(i) and u.L != "DAGGER":
                self.add("WAQF", [i], letter=u.L, vowel=u.vowel or (u.tanween or "")[-1:] or None,
                         tanween=u.tanween)
        self.out.sort(key=lambda o: (o["targets"][0], PRIORITY.get(o["rule"], 50)))
        return self.out

    def r_wasla(self, i):
        if self.ayah_first_word(i):
            n = self.nxt(i)
            if n is not None and self.units[n].L == "ل":
                v = "a"
            else:
                third = self.W(i)["units"][2] if len(self.W(i)["units"]) > 2 else None
                v = "u" if third is not None and self.units[third].vowel == "u" else "i"
            self.add("HAMZAT_WASL_START", [i], vowel=v)
        else:
            self.add("HAMZAT_WASL_SILENT", [i])

    def is_jalalah_word(self, w):
        skel = "".join(self.units[k].L for k in w["units"] if self.units[k].L != WASLA)
        return skel.endswith("لله") or skel.endswith("للهم")

    def r_lam_al(self, i):
        p = self.prv(i)
        if p is None or self.units[p].L != WASLA or not self.is_word_first(p):
            return
        if self.is_jalalah_word(self.W(i)):
            return
        n = self.nxt(i)
        if n is None:
            return
        u, nu = self.units[i], self.units[n]
        if u.sukun:
            self.done.add(i)
            self.add("LAM_QAMARIYYAH", [i, n], next=nu.L)
        elif u.bare and nu.shadda:
            self.consumed_shadda.add(n)
            self.add("LAM_SHAMSIYYAH", [i, n], next=nu.L)

    def r_jalalah(self, i):
        w = self.W(i)
        if not self.is_jalalah_word(w):
            return
        n = self.nxt(i)
        if n is None or self.units[n].L != "ه":
            return
        self.consumed_shadda.add(i)
        v = self.sound_prev_vowel(i)
        rule = "LAFZ_JALALAH_LIGHT" if v == "i" else "LAFZ_JALALAH_HEAVY"
        self.add(rule, [i], vowel=v or "a")

    def madd_letter(self, i):
        """Return 'a'/'i'/'u' if unit i is a madd letter, 'leen' if leen, else None."""
        u, p = self.units[i], self.prv(i)
        pv = None
        if p is not None and self.W(p) is self.W(i):
            pv = self.units[p].vowel
        if u.L == "DAGGER" and pv == "a": return "a"
        if u.L == "ا" and u.bare and pv == "a": return "a"
        if u.L == "ي" and u.bare and pv == "i": return "i"
        if u.L == "و" and u.bare and pv == "u": return "u"
        if u.L in "يو" and u.sukun and pv == "a": return "leen"
        return None

    def r_madd(self, i):
        kind = self.madd_letter(i)
        if kind is None:
            return
        u = self.units[i]
        letter = "ا" if u.L == "DAGGER" else u.L
        key = "DAGGER" if u.L == "DAGGER" else u.L
        n = self.nxt(i)
        same_word_next = n is not None and self.W(n) is self.W(i)
        final_next = n is not None and self.is_ayah_last(n)   # the madd is right before the stop letter

        if kind == "leen":
            self.done.add(i)
            if final_next:
                self.add("MADD_LEEN", [i, n], letter=letter, next=self.units[n].L)
            else:
                self.add("LEEN", [i], letter=letter)
            return

        if same_word_next and self.units[n].L in HAMZAS:
            self.add("MADD_MUTTASIL", [i, n], letter=letter, letter_key=key, next=self.units[n].L)
        elif same_word_next and (self.units[n].shadda or self.units[n].sukun) and not final_next:
            self.add("MADD_LAZIM", [i, n], letter=letter, letter_key=key, next=self.units[n].L,
                     why="shadda" if self.units[n].shadda else "sukun")
        elif final_next and same_word_next:
            self.add("MADD_ARID", [i, n], letter=letter, letter_key=key, next=self.units[n].L)
        elif self.is_word_last(i) and n is not None and self.units[n].L == WASLA:
            self.add("MADD_DROPPED", [i, n], letter=letter, letter_key=key)
        elif self.is_word_last(i) and n is not None and self.units[n].L in HAMZAS:
            self.add("MADD_MUNFASIL", [i, n], letter=letter, letter_key=key, next=self.units[n].L)
        else:
            self.add("MADD_TABII", [i], letter=letter, letter_key=key, vowel=kind)

    def r_noon_meem(self, i):
        u = self.units[i]
        if self.is_ayah_last(i):
            return
        noon_sakin = u.L == "ن" and (u.sukun or (u.bare and self.is_word_last(i)))
        tanween = u.tanween
        meem_sakin = u.L == "م" and (u.sukun or (u.bare and self.is_word_last(i)))
        if not (noon_sakin or tanween or meem_sakin):
            return
        n = self.sound_next(i)
        if n is None:
            return
        nl = self.units[n].L
        self.done.add(i)
        if meem_sakin:
            if nl == "م":   rule = "MEEM_IDGHAM"
            elif nl == "ب": rule = "MEEM_IKHFA"
            elif nl in "وف": rule = "MEEM_IZHAR_WF"
            else:           rule = "MEEM_IZHAR"
            self.add(rule, [i, n], next=nl)
            return
        src = "tanween" if tanween else "noon"
        if nl in THROAT:                 rule = "NOON_IZHAR"
        elif nl == "ب":                  rule = "NOON_IQLAB"
        elif nl in IDGHAM_GHUNNAH:
            rule = "NOON_IZHAR" if self.W(n) is self.W(i) else "NOON_IDGHAM_GHUNNAH"
        elif nl in IDGHAM_NO_GHUNNAH:    rule = "NOON_IDGHAM_NO_GHUNNAH"
        else:                            rule = "NOON_IKHFA"
        self.add(rule, [i, n], next=nl, src=src, tanween=tanween)

    def r_qalqalah(self, i):
        u = self.units[i]
        if u.L not in QALQALAH:
            return
        if self.is_ayah_last(i):
            self.add("QALQALAH_KUBRA", [i], letter=u.L)
        elif u.sukun:
            self.done.add(i)
            self.add("QALQALAH_SUGHRA", [i], letter=u.L)

    def r_ra(self, i):
        u = self.units[i]
        v = u.vowel or ((u.tanween or "")[-1:] or None)
        if v and not self.is_ayah_last(i):
            self.add("RA_HEAVY" if v in "au" else "RA_LIGHT", [i], vowel=v)
            return
        # ra sakin (or stopped on): look back
        j = self.prv(i)
        while j is not None and self.units[j].sukun and self.units[j].L != "ي":
            j = self.prv(j)
        if j is not None and (self.units[j].L == "ي" or self.units[j].vowel == "i") \
                and not self.wasla_silent(j):
            self.add("RA_LIGHT_PREV", [i], vowel="i")
        else:
            pv = self.units[j].vowel if j is not None else "a"
            self.add("RA_HEAVY_PREV", [i], vowel=pv or "a")


# lower = explained first when two rules start on the same letter
PRIORITY = {
    "HAMZAT_WASL_START": 1, "HAMZAT_WASL_SILENT": 1, "LAM_SHAMSIYYAH": 2, "LAM_QAMARIYYAH": 2,
    "LAFZ_JALALAH_LIGHT": 3, "LAFZ_JALALAH_HEAVY": 3,
    "MADD_LAZIM": 5, "MADD_MUTTASIL": 5, "MADD_MUNFASIL": 5, "MADD_ARID": 5, "MADD_DROPPED": 5,
    "MADD_TABII": 6, "MADD_LEEN": 6, "LEEN": 7,
    "NOON_IZHAR": 8, "NOON_IKHFA": 8, "NOON_IQLAB": 8, "NOON_IDGHAM_GHUNNAH": 8, "NOON_IDGHAM_NO_GHUNNAH": 8,
    "MEEM_IZHAR": 8, "MEEM_IZHAR_WF": 8, "MEEM_IKHFA": 8, "MEEM_IDGHAM": 8,
    "GHUNNAH_MUSHADDAD": 9, "TASHDEED": 9, "QALQALAH_SUGHRA": 10, "QALQALAH_KUBRA": 10,
    "SAKIN": 12, "RA_HEAVY": 14, "RA_LIGHT": 14, "RA_HEAVY_PREV": 14, "RA_LIGHT_PREV": 14,
    "HEAVY_LETTER": 16, "MAKHRAJ": 17, "WAQF": 20,
}

# Quran.com tajweed classes -> our rules (used only as a second-opinion cross-check)
QURANCOM_MAP = {
    "madda_normal": {"MADD_TABII"},
    "madda_permissible": {"MADD_ARID", "MADD_MUNFASIL", "MADD_LEEN"},
    "madda_obligatory": {"MADD_MUTTASIL"},
    "madda_necessary": {"MADD_LAZIM"},
    "laam_shamsiyah": {"LAM_SHAMSIYYAH"},
    "ham_wasl": {"HAMZAT_WASL_SILENT"},
    "ikhafa": {"NOON_IKHFA"}, "iqlab": {"NOON_IQLAB"},
    "idgham_ghunnah": {"NOON_IDGHAM_GHUNNAH"}, "idgham_wo_ghunnah": {"NOON_IDGHAM_NO_GHUNNAH"},
    "ikhafa_shafawi": {"MEEM_IKHFA"}, "idgham_shafawi": {"MEEM_IDGHAM"},
    "ghunnah": {"GHUNNAH_MUSHADDAD"}, "qalaqah": {"QALQALAH_SUGHRA", "QALQALAH_KUBRA"},
}
