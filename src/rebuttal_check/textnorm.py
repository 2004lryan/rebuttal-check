"""Normalised word streams and matching of quoted passages against them."""

from __future__ import annotations

import bisect
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

#: Stands for math, a citation or a cross-reference inside a quoted passage. When matching,
#: it may stand for up to eight words of the manuscript.
PLACEHOLDER = ""

_TOKEN = re.compile(r"\w+|" + PLACEHOLDER)
_NUM_CITE = re.compile(r"\[\s*\d+(?:\s*[,;–—-]\s*\d+)*\s*\]")


def fold(s: str) -> str:
    """Compatibility-decompose, drop accents and case-fold."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.casefold()


def words(text: str) -> list[tuple[str, str]]:
    """Split text into (normalised, as written) words.

    Punctuation and spacing are ignored, numeric citations such as ``[12]`` or ``[3, 5-7]``
    are removed, and ligatures, accents and letter case do not matter.
    """
    text = _NUM_CITE.sub(" ", text)
    out: list[tuple[str, str]] = []
    for m in _TOKEN.finditer(text):
        raw = m.group(0)
        if raw == PLACEHOLDER:
            if not out or out[-1][0] != PLACEHOLDER:
                out.append((PLACEHOLDER, "…"))
            continue
        for part in _TOKEN.findall(fold(raw)):
            out.append((part, raw))
    return out


def tokens(text: str) -> list[str]:
    return [w for w, _ in words(text)]


@dataclass
class Stream:
    """A manuscript as one sequence of normalised words, with page and line of each word."""

    name: str
    kind: str  # "tex" or "pdf"
    tokens: list[str] = field(default_factory=list)
    display: list[str] = field(default_factory=list)
    pages: list[int | None] = field(default_factory=list)
    lines: list[int | None] = field(default_factory=list)
    page_count: int = 0
    pages_with_line_numbers: set[int] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    _joined: str | None = None
    _offsets: list[int] | None = None

    def add(self, text: str, page: int | None = None, line: int | None = None) -> None:
        for norm, raw in words(text):
            if norm == PLACEHOLDER:
                continue
            self.tokens.append(norm)
            self.display.append(raw)
            self.pages.append(page)
            self.lines.append(line)
        self._joined = None

    def joined(self) -> str:
        if self._joined is None:
            offsets = []
            pos = 1
            for t in self.tokens:
                offsets.append(pos)
                pos += len(t) + 1
            self._offsets = offsets
            self._joined = " " + " ".join(self.tokens) + " "
        return self._joined

    def span_from_match(self, start: int, end: int) -> tuple[int, int]:
        self.joined()
        assert self._offsets is not None
        a = bisect.bisect_left(self._offsets, start + 1)
        b = bisect.bisect_left(self._offsets, end)
        return a, b

    def snippet(self, a: int, b: int, limit: int = 40) -> str:
        words_ = self.display[a:b]
        if len(words_) > limit:
            half = limit // 2
            words_ = words_[:half] + ["..."] + words_[-half:]
        return " ".join(words_)

    def pages_of(self, a: int, b: int) -> list[int]:
        return sorted({p for p in self.pages[a:b] if p is not None})

    def lines_of(self, a: int, b: int) -> list[int]:
        return sorted({n for n in self.lines[a:b] if n is not None})


def _pattern(qtokens: list[str], optional_digits: bool, loose_joins: bool = False) -> re.Pattern | None:
    q = list(qtokens)
    while q and q[0] == PLACEHOLDER:
        q.pop(0)
    while q and q[-1] == PLACEHOLDER:
        q.pop()
    required = [t for t in q if t != PLACEHOLDER and not (optional_digits and t.isdigit())]
    if not required:
        optional_digits = False
    parts = []
    for k, t in enumerate(q):
        sep = " ?" if loose_joins and k else " "
        if t == PLACEHOLDER:
            parts.append(r"(?: \S+){0,8}")
        elif optional_digits and t.isdigit():
            parts.append("(?:" + sep + re.escape(t) + ")?")
        else:
            parts.append(sep + re.escape(t))
    if not parts:
        return None
    return re.compile("".join(parts) + "(?= )")


def find_exact(stream: Stream, qtokens: list[str]) -> list[tuple[int, int]]:
    """All places where the quote occurs word for word (after normalisation).

    In a LaTeX source, numbers in the quote may be missing from the manuscript, because
    ``\\ref`` and ``\\cite`` are dropped from the source but printed as numbers. In a PDF,
    two words of the quote may be one word of the manuscript, because a compound such as
    "intra-urban" that is broken across lines cannot be told from a hyphenated word.
    """
    pat = _pattern(qtokens, optional_digits=stream.kind == "tex", loose_joins=stream.kind == "pdf")
    if pat is None:
        return []
    hits = []
    for m in pat.finditer(stream.joined()):
        a, b = stream.span_from_match(m.start(), m.end())
        if b > a:
            hits.append((a, b))
    return hits


@dataclass
class Fuzzy:
    score: float
    start: int
    end: int


def find_closest(stream: Stream, qtokens: list[str]) -> Fuzzy | None:
    """The passage of the manuscript most similar to the quote, with a similarity in [0, 1]."""
    q = [t for t in qtokens if t != PLACEHOLDER]
    toks = stream.tokens
    n = len(q)
    if not n or not toks:
        return None
    qc = Counter(q)
    win: Counter = Counter()
    overlap = 0
    scored: list[tuple[int, int]] = []
    for i, t in enumerate(toks):
        win[t] += 1
        if win[t] <= qc.get(t, 0):
            overlap += 1
        if i >= n:
            r = toks[i - n]
            if win[r] <= qc.get(r, 0):
                overlap -= 1
            win[r] -= 1
        if i >= n - 1:
            scored.append((overlap, i - n + 1))
    if not scored:
        scored = [(0, 0)]
    scored.sort(key=lambda x: (-x[0], x[1]))
    starts: list[int] = []
    for _ov, s in scored:
        if all(abs(s - o) > max(1, n // 2) for o in starts):
            starts.append(s)
        if len(starts) >= 6:
            break
    best: Fuzzy | None = None
    pad = max(3, n // 3)
    for s in starts:
        lo = max(0, s - pad)
        hi = min(len(toks), s + n + pad)
        window = toks[lo:hi]
        sm = SequenceMatcher(None, q, window, autojunk=False)
        blocks = [b for b in sm.get_matching_blocks() if b.size]
        if not blocks:
            continue
        # Drop stray one-word matches at either end that sit far from the rest.
        while len(blocks) > 1 and blocks[0].size == 1 and blocks[1].b - blocks[0].b > 3:
            blocks.pop(0)
        while len(blocks) > 1 and blocks[-1].size == 1 and blocks[-1].b - (blocks[-2].b + blocks[-2].size) > 3:
            blocks.pop()
        a = lo + blocks[0].b
        b = lo + blocks[-1].b + blocks[-1].size
        matched = sum(bl.size for bl in blocks)
        score = 2.0 * matched / (n + (b - a))
        if best is None or score > best.score:
            best = Fuzzy(score, a, b)
    return best


def word_diff(qdisplay: list[str], qnorm: list[str], stream: Stream, a: int, b: int, limit: int = 3) -> list[str]:
    """Short description of the differences between a quote and a manuscript passage."""
    mnorm = stream.tokens[a:b]
    mdisp = stream.display[a:b]
    qn = [(t, d) for t, d in zip(qnorm, qdisplay) if t != PLACEHOLDER]
    sm = SequenceMatcher(None, [t for t, _ in qn], mnorm, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        left = " ".join(d for _, d in qn[i1:i2])
        right = " ".join(mdisp[j1:j2])
        if op == "replace":
            out.append(f'"{left}" -> "{right}"')
        elif op == "delete":
            out.append(f'"{left}" not in manuscript')
        else:
            out.append(f'manuscript adds "{right}"')
        if len(out) >= limit:
            break
    return out
