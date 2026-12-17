"""Normalised word streams and matching of quoted passages against them."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

#: Stands for math, a citation or a cross-reference inside a quoted passage. When matching,
#: it may stand for up to eight words of the manuscript.
PLACEHOLDER = "\ue000"
#: In a LaTeX source: where a citation or cross-reference was. It may stand for a few words of a
#: quote that look like a printed reference ("Smith et al. 2020", "Figure 3", "Section 2.1").
REF_MARK = "\ue001"
#: In a LaTeX source: where inline math was. It may stand for a few short words of a quote.
MATH_MARK = "\ue002"
_MARKS = (PLACEHOLDER, REF_MARK, MATH_MARK)
_MARK_DISPLAY = {PLACEHOLDER: "\u2026", REF_MARK: "[ref]", MATH_MARK: "[math]"}

_MARK_END = "\ue003"
_TOKEN = re.compile(REF_MARK + "[^" + _MARK_END + "]*" + _MARK_END + r"|\w+|[" + "".join(_MARKS) + "]")
_NUM_CITE = re.compile(r"\[\s*\d+(?:\s*[,;\u2013\u2014-]\s*\d+)*\s*\]")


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
        if raw.startswith(REF_MARK) and raw.endswith(_MARK_END):
            out.append((REF_MARK, "[" + raw[1:-1] + "]"))  # "[cite:smith2020]" or "[ref:fig:map]"
            continue
        if raw in _MARKS:
            if not out or out[-1][0] != raw:
                out.append((raw, _MARK_DISPLAY[raw]))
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
    _index: dict[str, list[int]] | None = None

    def add(self, text: str, page: int | None = None, line: int | None = None) -> None:
        for norm, raw in words(text):
            if norm == PLACEHOLDER:
                continue
            self.tokens.append(norm)
            self.display.append(raw)
            self.pages.append(page)
            self.lines.append(line)
        self._index = None

    def positions(self, token: str) -> list[int]:
        if self._index is None:
            index: dict[str, list[int]] = {}
            for k, t in enumerate(self.tokens):
                index.setdefault(t, []).append(k)
            self._index = index
        return self._index.get(token, [])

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


_REF_WORDS = {"et", "al", "and", "figure", "figures", "fig", "figs", "table", "tables", "tab", "section",
              "sections", "sec", "secs", "eq", "eqs", "equation", "equations", "appendix", "chapter", "ch",
              "algorithm", "alg", "lemma", "theorem", "thm", "proposition", "corollary", "definition",
              "line", "lines", "page", "pages", "pp", "p", "see", "also", "e", "g", "cf", "supplementary",
              "suppl", "panel", "box", "listing", "footnote", "part", "step", "s"}
_PAGE_SKIP = 150  # words a quote may skip at a page break (footnotes, header, floats)


_YEAR = re.compile(r"\d{4}[a-z]?")
_REF_NUMBER = re.compile(r"[a-z]?\d+[a-z]?")
_GENERIC_KEY_WORDS = {"ref", "refs", "cite", "bib", "key", "paper", "article", "fig", "tab", "sec", "eq"}


def _ref_like(norm: str, raw: str, mark: str = "[ref:]") -> bool:
    """A quote word that a citation or cross-reference ``mark`` may have printed.

    Cross-references print words such as "Figure", "Section" and numbers. Citations print
    author names, "et al." and years; a name or year must appear in the citation key when the
    keys contain names and years, so "Jones et al. (2021)" does not pass for ``\\citet{smith2020}``.
    """
    if norm in _REF_WORDS or len(norm) == 1 or _REF_NUMBER.fullmatch(norm):
        if not mark.startswith("[cite:") or not _YEAR.fullmatch(norm):
            return True
    if not mark.startswith("[cite:"):
        return False
    keys = mark[6:-1].lower()
    if _YEAR.fullmatch(norm):
        return not re.search(r"\d{4}", keys) or norm[:4] in keys
    if raw[:1].isupper() and len(norm) > 1:
        informative = any(w not in _GENERIC_KEY_WORDS for w in re.findall(r"[a-z]{3,}", keys))
        return not informative or norm in keys
    return False


def _math_like(norm: str, raw: str) -> bool:
    return len(norm) <= 4 or norm.isdigit() or not norm.isascii()


def _strip_ph(q: list[tuple[str, str]]) -> list[tuple[str, str]]:
    q = list(q)
    while q and q[0][0] == PLACEHOLDER:
        q.pop(0)
    while q and q[-1][0] == PLACEHOLDER:
        q.pop()
    return q


def _match_from(stream: Stream, q: list[tuple[str, str]], start: int) -> int | None:
    """End of a match of ``q`` that begins at manuscript word ``start``, or None.

    The quote's PLACEHOLDER may stand for up to eight manuscript words; a source's REF_MARK and
    MATH_MARK for up to eight reference-like or short quote words. In a PDF, a quote may skip up
    to 150 words where a page break falls (footnotes, running header, a float at the top of the
    next page), and two quote words may be one PDF word ("intra-" "urban").
    """
    toks = stream.tokens
    n_m, n_q = len(toks), len(q)
    pdf = stream.kind == "pdf"
    stack = [(start, 0, False)]
    seen: set[tuple[int, int, bool]] = set()
    while stack:
        state = stack.pop()
        if state in seen:
            continue
        seen.add(state)
        i, j, skipped = state
        if j == n_q:
            return i
        qn, qr = q[j]
        if qn == PLACEHOLDER:
            for t in range(min(8, n_m - i), -1, -1):
                stack.append((i + t, j + 1, skipped))
            continue
        if i >= n_m:
            continue
        m = toks[i]
        if m == REF_MARK or m == MATH_MARK:
            disp = stream.display[i]
            stack.append((i + 1, j, skipped))
            t = 0
            while t < 8 and j + t < n_q and q[j + t][0] != PLACEHOLDER and (
                    _ref_like(*q[j + t], disp) if m == REF_MARK else _math_like(*q[j + t])):
                t += 1
                stack.append((i + 1, j + t, skipped))
            continue
        if pdf and j + 1 < n_q and m.startswith(qn) and m != qn:
            joined, k = qn, j
            while k + 1 < n_q and len(joined) < len(m) and m.startswith(joined + q[k + 1][0]):
                k += 1
                joined += q[k][0]
            if joined == m:
                stack.append((i + 1, k + 1, skipped))
        if m == qn:
            stack.append((i + 1, j + 1, skipped))
        elif pdf and j >= 3 and not skipped and i > 0:
            # At the foot of a page (after at least three matching words), skip a block of words
            # across the page break -- footnotes, running header, a float at the top of the next
            # page -- and resume where the quote continues.
            page = stream.pages[i - 1]
            near_end = i + 60 >= n_m or stream.pages[min(i + 60, n_m - 1)] != page
            if near_end:
                for k in stream.positions(qn):
                    if i < k <= i + _PAGE_SKIP and stream.pages[k] != page:
                        stack.append((k, j, True))
    return None


def find_exact(stream: Stream, qwords: list[tuple[str, str]] | list[str]) -> list[tuple[int, int]]:
    """All places where the quote occurs word for word (after normalisation).

    ``qwords`` are (normalised, as written) pairs from :func:`words`, or normalised words only.
    Non-overlapping matches are returned as (first word, end) index pairs.
    """
    q = _strip_ph([w if isinstance(w, tuple) else (w, w) for w in qwords])
    q = [w for w in q if w[0] not in (REF_MARK, MATH_MARK)]
    if not q:
        return []
    first = q[0][0]
    if first == PLACEHOLDER:
        return []
    starts = set(stream.positions(first)) | set(stream.positions(REF_MARK)) | set(stream.positions(MATH_MARK))
    if stream.kind == "pdf":
        starts |= {k for k, t in enumerate(stream.tokens) if len(t) > len(first) and t.startswith(first)}
    hits: list[tuple[int, int]] = []
    for a in sorted(starts):
        if hits and a < hits[-1][1]:
            continue
        b = _match_from(stream, q, a)
        if b is not None and b > a:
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
