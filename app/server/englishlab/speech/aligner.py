"""Word aligner (ARCHITECTURE.md §8.2), from the Phase 0 scorer with the scoring removed.

Compares the words Whisper heard with the sentence the student was asked to say, and
gives every *displayed* word of the sentence one status:

  clear      same word (after aliases) or a near spelling, and Whisper was sure enough
  unclear    matched but Whisper was unsure, or a near miss / sound-alike
  not_heard  missing, or replaced by a different word

No number is calculated or returned. The same alignment also turns Whisper's word
timestamps on a lesson clip into per-word playback timings (§8.3).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import jellyfish
from rapidfuzz.fuzz import ratio

ALIGNER_VERSION = "1.0"

PROB_OK = 0.60          # default; the admin setting `prob_ok` overrides it
NEAR_OK = 85
NEAR_UNCLEAR = 70
NAME_SLOT_MAX = 3
NAME_SLOT = "{name}"

DEFAULT_ALIASES: dict[str, list[str]] = {
    "assalamu_alaikum": [
        "assalamu alaikum", "as salamu alaikum", "as salamu alaykum", "assalamu alaykum",
        "assalam alaikum", "assalamualaikum", "salaam alaikum", "salam alaikum",
        "salamu alaikum", "as salaam alaikum", "asalamu alaikum", "asalam alaikum",
    ],
    "wa_alaikum_assalam": [
        "wa alaikum assalam", "wa alaikum as salam", "wa alaikum salam", "walaikum salam",
        "walaikum assalam", "wa alaykum assalam", "wa alaikumussalam", "walaikumassalam",
        "wa alaikum asalam", "walaikum asalam", "wa alaikum salaam", "walaikum salaam",
    ],
    "quran": ["quran", "koran", "kuran", "quraan", "qur an"],
    "hadith": ["hadith", "hadees", "hadis", "hadeeth", "hadit"],
    "madrasah": ["madrasah", "madrasa", "madarsa", "madrassa", "madrassah", "madrasha"],
    "ustadh": ["ustadh", "ustad", "ustaad", "ustaz", "ustadz", "ostad"],
    "masjid": ["masjid", "masjeed", "masjit"],
    "insha_allah": ["insha allah", "inshallah", "in sha allah", "insha'allah", "inshaallah"],
    "alhamdulillah": ["alhamdulillah", "alhamdu lillah", "al hamdulillah", "alhamdolillah"],
    "ramadan": ["ramadan", "ramzan", "ramadhan"],
    "eid": ["eid", "eed"],
    "salah": ["salah", "salat", "salaah", "namaz"],
}

CONTRACTIONS = {
    "i'm": "i am", "you're": "you are", "he's": "he is", "she's": "she is", "it's": "it is",
    "we're": "we are", "they're": "they are", "that's": "that is", "what's": "what is",
    "where's": "where is", "there's": "there is", "i've": "i have", "we've": "we have",
    "i'll": "i will", "we'll": "we will", "you'll": "you will", "i'd": "i would",
    "don't": "do not", "doesn't": "does not", "didn't": "did not", "can't": "cannot",
    "won't": "will not", "isn't": "is not", "aren't": "are not", "wasn't": "was not",
    "let's": "let us",
}
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
         "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ORD = {"1st": "first", "2nd": "second", "3rd": "third", "4th": "fourth", "5th": "fifth",
        "6th": "sixth", "7th": "seventh", "8th": "eighth", "9th": "ninth", "10th": "tenth"}


def _number_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _TENS[t] + ("" if o == 0 else " " + _ONES[o])
    return str(n)


def tokens(word: str) -> list[str]:
    """Normalise one written word into zero or more tokens."""
    w = word.lower().replace("’", "'").replace("‘", "'")
    if re.fullmatch(r"\W*\{\s*name\s*\}\W*", w):
        return [NAME_SLOT]
    w = w.replace("-", " ")
    out: list[str] = []
    for part in w.split():
        part = re.sub(r"[^a-z0-9']", "", part).strip("'")
        if not part:
            continue
        if part in CONTRACTIONS:
            out.extend(CONTRACTIONS[part].split())
        elif part in _ORD:
            out.append(_ORD[part])
        elif part.isdigit():
            out.extend(_number_words(int(part)).split())
        else:
            out.append(part.replace("'", ""))
    return out


def display_words(text: str) -> list[str]:
    """The sentence as shown on screen, split on spaces ({NAME} shown as written)."""
    text = re.sub(r"\{\s*name\s*\}", "{NAME}", text, flags=re.I)
    return text.split()


@dataclass
class Tok:
    tok: str
    prob: float
    span: tuple[int, int]          # display-word (or heard-word) index range, inclusive
    start: float = 0.0
    end: float = 0.0


class Aliases:
    def __init__(self, extra: dict[str, list[str]] | None = None):
        merged: dict[str, set[str]] = {k: set(v) for k, v in DEFAULT_ALIASES.items()}
        for k, vs in (extra or {}).items():
            merged.setdefault(k, set()).update(vs)
        self.seq = sorted(
            ((tuple(tokens(v)), canon) for canon, vs in merged.items()
             for v in list(vs) + [canon.replace("_", " ")] if tokens(v)),
            key=lambda x: -len(x[0]))

    def apply(self, toks: list[Tok]) -> list[Tok]:
        out: list[Tok] = []
        i = 0
        while i < len(toks):
            for seq, canon in self.seq:
                n = len(seq)
                if tuple(t.tok for t in toks[i:i + n]) == seq:
                    grp = toks[i:i + n]
                    out.append(Tok(canon, min(t.prob for t in grp), (grp[0].span[0], grp[-1].span[1]),
                                   grp[0].start, grp[-1].end))
                    i += n
                    break
            else:
                out.append(toks[i])
                i += 1
        return out


_DEFAULT = Aliases()


def expected_tokens(text: str, aliases: Aliases = _DEFAULT) -> tuple[list[str], list[Tok]]:
    words = display_words(text)
    toks = [Tok(t, 1.0, (i, i)) for i, w in enumerate(words) for t in tokens(w)]
    return words, aliases.apply(toks)


def heard_tokens(heard: list[dict], aliases: Aliases = _DEFAULT) -> list[Tok]:
    """heard: [{'word','prob','start','end'}] from Whisper."""
    toks = [Tok(t, float(h.get("prob", 1.0)), (i, i), float(h.get("start", 0)), float(h.get("end", 0)))
            for i, h in enumerate(heard) for t in tokens(h["word"])]
    return aliases.apply(toks)


def _similarity(a: str, b: str) -> tuple[str, float]:
    if a == b:
        return "same", 0.0
    r = ratio(a, b)
    if r >= NEAR_OK:
        return "near", 0.2
    if r >= NEAR_UNCLEAR or (len(a) > 2 and jellyfish.metaphone(a) == jellyfish.metaphone(b)):
        return "close", 0.5
    return "diff", 1.0


def _align(exp: list[Tok], heard: list[Tok]):
    """Weighted Levenshtein. Returns list of ops: ('pair', i, j, kind) | ('missed', i) |
    ('extra', j) | ('slot', i, j, k)."""
    n, m = len(exp), len(heard)
    INF = float("inf")
    dp = [[INF] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            cur = dp[i][j]
            if cur == INF:
                continue
            if j < m and cur + 1.0 < dp[i][j + 1]:
                dp[i][j + 1], back[i][j + 1] = cur + 1.0, ("extra", i, j)
            if i < n:
                if cur + 1.0 < dp[i + 1][j]:
                    dp[i + 1][j], back[i + 1][j] = cur + 1.0, ("missed", i, j)
                if exp[i].tok == NAME_SLOT:
                    for k in range(1, NAME_SLOT_MAX + 1):
                        if j + k <= m and cur < dp[i + 1][j + k]:
                            dp[i + 1][j + k], back[i + 1][j + k] = cur, ("slot", i, j, k)
                elif j < m:
                    kind, c = _similarity(exp[i].tok, heard[j].tok)
                    if cur + c < dp[i + 1][j + 1]:
                        dp[i + 1][j + 1], back[i + 1][j + 1] = cur + c, ("pair", i, j, kind)
    ops = []
    i, j = n, m
    while i or j:
        op = back[i][j]
        if op is None:
            break
        ops.append(op)
        i, j = op[1], op[2]
    ops.reverse()
    return ops


@dataclass
class WordStatus:
    word: str              # displayed word, with its punctuation
    status: str            # clear | unclear | not_heard
    heard: str | None = None


@dataclass
class CheckResult:
    words: list[WordStatus]
    extra_heard: list[str]
    no_speech: bool
    transcript: str
    aligner_version: str = ALIGNER_VERSION


_RANK = {"clear": 0, "unclear": 1, "not_heard": 2}


def check(expected_text: str, heard: list[dict], aliases: Aliases = _DEFAULT,
          prob_ok: float = PROB_OK) -> CheckResult:
    words, exp = expected_tokens(expected_text, aliases)
    htoks = heard_tokens(heard, aliases)
    transcript = " ".join(h["word"] for h in heard).strip()
    status = ["clear"] * len(words)
    heard_txt: list[list[str]] = [[] for _ in words]
    has_tok = [False] * len(words)
    for e in exp:
        for d in range(e.span[0], e.span[1] + 1):
            has_tok[d] = True

    def mark(span, st, h=None):
        for d in range(span[0], span[1] + 1):
            if _RANK[st] > _RANK[status[d]]:
                status[d] = st
            if h:
                heard_txt[d].append(h)

    if not htoks:
        return CheckResult([WordStatus(w, "not_heard" if has_tok[i] else "clear")
                            for i, w in enumerate(words)], [], True, transcript)
    extras: list[str] = []
    for op in _align(exp, htoks):
        if op[0] == "extra":
            extras.append(htoks[op[2]].tok)
        elif op[0] == "missed":
            mark(exp[op[1]].span, "not_heard")
        elif op[0] == "slot":
            _, i, j, k = op
            mark(exp[i].span, "clear", " ".join(t.tok for t in htoks[j:j + k]))
        else:
            _, i, j, kind = op
            h = htoks[j]
            if kind in ("same", "near"):
                st = "clear" if h.prob >= prob_ok else "unclear"
            elif kind == "close":
                st = "unclear"
            else:
                st = "not_heard"
            mark(exp[i].span, st, h.tok)
    return CheckResult([WordStatus(w, status[i], " ".join(heard_txt[i]) or None)
                        for i, w in enumerate(words)], extras, False, transcript)


def word_timings(text: str, heard: list[dict], total_ms: int, aliases: Aliases = _DEFAULT) -> tuple[list, bool]:
    """Per displayed word [word, start_ms, end_ms] for karaoke highlighting.

    Uses Whisper's timestamps on the lesson clip; words it could not place are filled in
    between their neighbours in proportion to their length. Returns (timings, aligned_ok).
    """
    words, exp = expected_tokens(text, aliases)
    htoks = heard_tokens(heard, aliases)
    start: list[float | None] = [None] * len(words)
    end: list[float | None] = [None] * len(words)
    matched = 0
    if htoks:
        for op in _align(exp, htoks):
            if op[0] == "pair" and op[3] != "diff" or op[0] == "slot":
                i, j = op[1], op[2]
                k = op[3] if op[0] == "slot" else 1
                h0, h1 = htoks[j], htoks[j + k - 1]
                a, b = exp[i].span
                matched += 1
                # several display words behind one token: split the time evenly
                n = b - a + 1
                for x, d in enumerate(range(a, b + 1)):
                    s = h0.start + (h1.end - h0.start) * x / n
                    e = h0.start + (h1.end - h0.start) * (x + 1) / n
                    start[d], end[d] = s * 1000, e * 1000
    aligned_ok = bool(exp) and matched >= 0.6 * len(exp)
    if not aligned_ok:
        start = [None] * len(words)
        end = [None] * len(words)
    _fill_gaps(words, start, end, total_ms)
    return [[w, int(start[i]), int(end[i])] for i, w in enumerate(words)], aligned_ok


def _fill_gaps(words: list[str], start: list, end: list, total_ms: int) -> None:
    n = len(words)
    i = 0
    while i < n:
        if start[i] is not None:
            i += 1
            continue
        j = i
        while j < n and start[j] is None:
            j += 1
        lo = end[i - 1] if i > 0 else 0.0
        hi = start[j] if j < n else float(total_ms)
        if hi < lo:
            hi = lo
        weights = [max(len(re.sub(r"\W", "", w)), 1) for w in words[i:j]]
        tot = sum(weights)
        t = lo
        for k, wgt in enumerate(weights):
            d = (hi - lo) * wgt / tot
            start[i + k], end[i + k] = t, t + d
            t += d
        i = j
