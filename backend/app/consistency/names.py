"""Name matching across documents (SPEC F4).

The same person's name is often printed differently:
  "PRIYA SUNIL PATIL" / "Priya Sunil Patil"        -> case          (match)
  "Patil Priya Sunil"                              -> word order    (match)
  "P. S. Patil" / "Priya S. Patil"                 -> initials      (minor)
  "प्रिया सुनील पाटील"                               -> Marathi script (match)
  "Priya Sunil Pattil"                             -> spelling      (minor)
  "Priya Sunil Pawar"                              -> different     (major)

Steps: remove titles (Shri, Smt, Kum., श्री, …) -> Devanagari to Latin
(indic-transliteration, then a few rules so "pATIla" ~ "patil") -> phonetic key
(aa->a, ee->i, w->v, sh->s, doubled letters…) -> compare word sets, then fuzzy score
(rapidfuzz token_sort_ratio, 0..100).

Verdict thresholds were chosen on backend/eval/name_pairs.csv (see EVALUATION.md).
"""

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from indic_transliteration import sanscript
from rapidfuzz import fuzz

Verdict = Literal["match", "minor", "major"]

MATCH_SCORE = 95.0  # a full word this close counts as the same word (initials check)
MINOR_SCORE = 85.0  # a left-out middle name: other words must be at least this close
WORD_SCORE = 75.0  # every word at least this close: a spelling/OCR difference -> warn

TITLES = {
    "shri",
    "shree",
    "sri",
    "smt",
    "shrimati",
    "kum",
    "kumari",
    "ku",
    "mr",
    "mrs",
    "ms",
    "miss",
    "km",
    "dr",
    "late",
    "श्री",
    "श्रीमती",
    "कु",
    "कुमारी",
    "सौ",
    "डॉ",
    "स्व",
}
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")

# Phonetic simplification, applied in order to lower-case Latin text.
_PHONETIC = [
    (r"j~n|gy|dny", "gn"),  # ज्ञ: "Dnyaneshwar" / "Gyaneshwar" / "j~nAneshvara"
    (r"ao\b", "av"),  # राव is written "Rao" in English: "Baburao" ~ "baburav"
    (r"aa", "a"),
    (r"ee|ii", "i"),
    (r"oo|uu", "u"),
    (r"w", "v"),
    (r"sh|shh|s", "s"),
    (r"ch|chh|c", "c"),
    (r"([kgtdpb])h", r"\1"),  # aspirates: kh->k, bh->b, th->t, ph->p ...
    (r"z", "j"),
    (r"q", "k"),
    (r"(\w)\1+", r"\1"),  # doubled letters: "pattil" -> "patil"
    (r"[^a-z ]", ""),
]


def strip_titles(name: str) -> str:
    words = re.split(r"[\s.,]+", name.strip())
    return " ".join(w for w in words if w and w.lower() not in TITLES)


def to_latin(text: str) -> str:
    """Devanagari -> plain Latin letters ("पाटील" -> "patil"). Latin passes through."""
    if not _DEVANAGARI.search(text):
        return text
    itrans = sanscript.transliterate(text, sanscript.DEVANAGARI, sanscript.ITRANS)
    # ITRANS writes long vowels in capitals (A, I, U); a small final "a" is the
    # inherent vowel that Marathi/Hindi do not pronounce: "sunIla" -> "sunIl".
    itrans = re.sub(r"(?<=\w{2})a\b", "", itrans)
    itrans = itrans.replace("j~n", "dny")  # ज्ञ is written "dny" in Maharashtra
    itrans = re.sub(r"M(?=[bpm])", "m", itrans).replace("M", "n")  # anusvara
    itrans = itrans.replace("~n", "n").replace(".n", "n").replace(".", "")
    return str(itrans).lower()


def skeleton(word: str) -> str:
    """First letter + consonants: vowels (and the half-vowel y) are the least
    reliable part of a transliteration ("kAMbaLe" -> "kambale" vs "Kamble": both
    "kmbl"; "gAyakavADa" vs "Gaikwad": both "gkvd")."""
    return word[:1] + re.sub(r"[aeiouy]", "", word[1:])


def phonetic(word: str) -> str:
    out = word.lower()
    for pattern, repl in _PHONETIC:
        out = re.sub(pattern, repl, out)
    return out


def normalise_name(name: str) -> list[str]:
    """Words of the name as phonetic keys, titles removed, any script."""
    text = unicodedata.normalize("NFC", name)
    text = strip_titles(to_latin(strip_titles(text)))
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)  # "PriyaSunilPatil" -> words
    return [p for p in (phonetic(w) for w in re.split(r"[\s.,'-]+", text)) if p]


def _initials_match(a: list[str], b: list[str]) -> bool:
    """'p s patil' vs 'priya sunil patil': same surname set, and every single-letter
    word matches the first letter of a full word in the other name, in order."""
    short, full = (a, b) if sum(len(w) == 1 for w in a) >= sum(len(w) == 1 for w in b) else (b, a)
    if len(short) != len(full) or not any(len(w) == 1 for w in short):
        return False
    full_left = list(full)
    for word in sorted(short, key=len, reverse=True):  # full words first, then initials
        if len(word) == 1:
            hit = next((w for w in full_left if w.startswith(word)), None)
        else:
            hit = next((w for w in full_left if fuzz.ratio(w, word) >= MATCH_SCORE), None)
        if hit is None:
            return False
        full_left.remove(hit)
    return True


@dataclass
class NameMatch:
    verdict: Verdict
    score: float  # 0..100 on the phonetic keys
    reason: (
        str  # exact | case_spacing | titles | word_order | script | initials | spelling | different
    )
    diff_a: list[tuple[str, str]] = field(default_factory=list)  # (op, text) segments
    diff_b: list[tuple[str, str]] = field(default_factory=list)


def char_diff(a: str, b: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Character-level difference for the side-by-side view (case-insensitive).
    Returns segments for each side: ("equal" | "changed", text)."""
    left: list[tuple[str, str]] = []
    right: list[tuple[str, str]] = []
    matcher = difflib.SequenceMatcher(None, a.lower(), b.lower(), autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        kind = "equal" if op == "equal" else "changed"
        if i2 > i1:
            left.append((kind, a[i1:i2]))
        if j2 > j1:
            right.append((kind, b[j1:j2]))
    return left, right


def plain_words(name: str) -> list[str]:
    """Lower-case Latin words, titles removed, no phonetic changes."""
    text = strip_titles(to_latin(strip_titles(unicodedata.normalize("NFC", name))))
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return [w for w in re.split(r"[^a-z]+", text.lower()) if w]


def compare_names(a: str, b: str) -> NameMatch:
    """match = same name written differently in an accepted way (case, titles, word
    order, Marathi vs English script). minor (warn) = initials or a spelling
    difference: offices often ask for an affidavit for these. major (fail) = a
    different name."""
    diff_a, diff_b = char_diff(a, b)

    def result(verdict: Verdict, score: float, reason: str) -> NameMatch:
        return NameMatch(verdict, round(score, 1), reason, diff_a, diff_b)

    if a == b:
        return result("match", 100, "exact")
    scripts_differ = bool(_DEVANAGARI.search(a)) != bool(_DEVANAGARI.search(b))
    plain_a, plain_b = plain_words(a), plain_words(b)
    keys_a, keys_b = normalise_name(a), normalise_name(b)
    if not keys_a or not keys_b:
        return result("major", 0, "different")
    if plain_a == plain_b and not scripts_differ:
        same_words = a.lower().split() == b.lower().split()
        return result("match", 100, "case_spacing" if same_words else "titles")
    if sorted(plain_a) == sorted(plain_b) and not scripts_differ:
        return result("match", 100, "word_order")
    if sorted(keys_a) == sorted(keys_b):
        # Same sounds: expected when one name is in Marathi script; a real spelling
        # difference ("Pattil" vs "Patil") when both are in English.
        if scripts_differ:
            return result("match", 100, "script")
        return result("minor", 95, "spelling")
    if scripts_differ and sorted(map(skeleton, keys_a)) == sorted(map(skeleton, keys_b)):
        return result("match", 95, "script")
    if _initials_match(keys_a, keys_b):
        return result("minor", 90, "initials")
    scores = align_words(keys_a, keys_b, scripts_differ)
    score = sum(scores) / len(scores)
    if len(keys_a) != len(keys_b):
        # "Priya Patil" vs "Priya Sunil Patil": every word of the shorter name is in
        # the longer one -> probably the middle (father's) name was left out.
        if min(len(keys_a), len(keys_b)) >= 2 and min(scores) >= MINOR_SCORE:
            return result("minor", score, "missing_middle")
        return result("major", score, "different")
    # Same number of words: one clearly different word means a different person
    # ("Mahesh Sachin Bhosale" vs "Ramesh Sachin Bhosale" = brothers, not a typo).
    if min(scores) >= WORD_SCORE:
        return result("minor", score, "spelling")
    return result("major", score, "different")


def align_words(a: list[str], b: list[str], scripts_differ: bool) -> list[float]:
    """Pair each word of the shorter name with its most similar unused word in the
    longer one (longest words first); returns the similarity (0..100) of each pair.
    Across scripts the consonant skeletons are compared, as vowels are unreliable."""
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    left = list(long_)
    scores: list[float] = []
    for word in sorted(short, key=len, reverse=True):

        def similarity(other: str, word: str = word) -> float:
            if scripts_differ:
                return float(fuzz.ratio(skeleton(word), skeleton(other)))
            return float(fuzz.ratio(word, other))

        best = max(left, key=similarity)
        scores.append(similarity(best))
        left.remove(best)
    return scores
