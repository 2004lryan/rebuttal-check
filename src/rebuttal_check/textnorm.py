"""Normalised word streams and matching of quoted passages against them."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .formulas import NUM_CITE, formulas_agree_with_pdf, formulas_agree_with_words, same_formulas

#: Stands for math, a citation or a cross-reference inside a quoted passage. When matching,
#: it may stand for up to eight words of the manuscript. Like the marks below, it is followed by
#: what it stands for ("math:x=1", "cite:smith2020") and _MARK_END.
PLACEHOLDER = "\ue000"
#: In a LaTeX source: where a citation or cross-reference was. It may stand for a few words of a
#: quote that look like a printed reference ("Smith et al. 2020", "Figure 3", "Section 2.1").
REF_MARK = "\ue001"
#: In a LaTeX source: where math or a macro of unknown meaning was. It may stand for a few short words of a quote.
MATH_MARK = "\ue002"
_MARKS = (PLACEHOLDER, REF_MARK, MATH_MARK)
_MARK_DISPLAY = {PLACEHOLDER: "\u2026", REF_MARK: "[ref]", MATH_MARK: "[math]"}

_MARK_END = "\ue003"
_CARRIED = "[" + "".join(_MARKS) + "][a-z]+:[^" + _MARK_END + "]*" + _MARK_END
_TOKEN = re.compile(_CARRIED + r"|\w+|[" + "".join(_MARKS) + "]")
_CARRIED_OR_NUM_CITE = re.compile(f"({_CARRIED})|{NUM_CITE.pattern}")


def fold(s: str) -> str:
    """Compatibility-decompose, drop accents and case-fold."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.casefold()


def words(text: str) -> list[tuple[str, str]]:
    """Split text into (normalised, as written) words.

    Punctuation and spacing are ignored, numeric citations such as ``[12]`` or ``[3, 5-7]``
    are removed, and ligatures, accents and letter case do not matter. Math is written as
    ``$...$``, citations and cross-references as ``[cite:smith2020]`` and ``[ref:fig:map]``;
    neighbouring PLACEHOLDERs become one, with their sources separated by _MARK_END.
    """
    text = _CARRIED_OR_NUM_CITE.sub(lambda m: m.group(1) or " ", text)
    out: list[tuple[str, str]] = []
    for m in _TOKEN.finditer(text):
        raw = m.group(0)
        if raw[0] in _MARKS and raw.endswith(_MARK_END):
            mark, source = raw[0], _shown(raw[1:-1])
            if mark == PLACEHOLDER and out and out[-1][0] == mark:
                source = out.pop()[1] + _MARK_END + source
            out.append((mark, source))
            continue
        if raw in _MARKS:
            if not out or out[-1][0] != raw:
                out.append((raw, _MARK_DISPLAY[raw]))
            continue
        for part in _TOKEN.findall(fold(raw)):
            out.append((part, raw))
    return out


def _shown(source: str) -> str:
    kind, _, content = source.partition(":")
    return {"math": f"${content}$", "macro": content}.get(kind, f"[{source}]")


def _math(shown: str) -> str:
    """The formulas among the sources of a mark."""
    return " ; ".join(p.strip("$") for p in shown.split(_MARK_END) if p[:1] in ("$", "\\"))


def _cited(shown: str) -> set[str]:
    """The citation keys among the sources of a mark."""
    return {key for p in shown.split(_MARK_END) if p.startswith("[cite:") for key in p[6:-1].split(",") if key}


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
        words_ = [d if len(d) <= 60 or t not in _MARKS else d[:56] + "...$"
                  for t, d in zip(self.tokens[a:b], self.display[a:b])]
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


@dataclass(frozen=True)
class Mismatch:
    """A formula or citation where the quote and the manuscript state something else."""

    quoted: tuple[str, ...]  # words of the quote, as written
    found: tuple[str, ...]  # words of the manuscript, as written

    @property
    def cost(self) -> int:
        """Another value in the same place is a likelier explanation than nothing in its place."""
        return 1 if self.quoted and self.found else 2

    def __str__(self) -> str:
        found = " ".join(self.found)
        return f'"{" ".join(self.quoted)}" -> "{found}"' if found else f'"{" ".join(self.quoted)}" not in manuscript'


@dataclass(frozen=True)
class Hit:
    """The words ``start`` to ``end`` of the manuscript match a quote, except for ``mismatches``.

    A formula or citation that begins or ends the quote is not part of these words; ``shown`` is
    the range that includes what the manuscript has in its place.
    """

    start: int
    end: int
    mismatches: tuple[Mismatch, ...] = ()
    shown: tuple[int, int] = (0, 0)


def _strip_ph(q: list[tuple[str, str]]) -> list[tuple[str, str]]:
    q = list(q)
    while q and q[0][0] == PLACEHOLDER:
        q.pop(0)
    while q and q[-1][0] == PLACEHOLDER:
        q.pop()
    return q


def _span_agrees(stream: Stream, shown: str, a: int, b: int) -> bool:
    """May the quote's PLACEHOLDER with the sources ``shown`` stand for the words ``a`` to ``b``?"""
    toks, disp = stream.tokens, stream.display
    plain = [t for t in toks[a:b] if t not in _MARKS]
    math = _math(shown)
    if stream.kind == "pdf":
        return formulas_agree_with_pdf(math, plain)
    keys = _cited(shown)
    if keys:
        cited = set().union(*(_cited(disp[k]) for k in range(a, b) if toks[k] == REF_MARK))
        if cited and cited != keys:
            return False
        if not cited and b < len(toks) and toks[b] == REF_MARK and _cited(disp[b]):
            return False  # the citation stands right after these words
    others = " ; ".join(_math(disp[k]) for k in range(a, b) if toks[k] == MATH_MARK)
    if not any(ch.isdigit() for t in plain for ch in t):
        return same_formulas(math, others)
    return formulas_agree_with_words(math, plain, others=others, refs="[" in {p[:1] for p in shown.split(_MARK_END)})


def _edge_mismatch(stream: Stream, shown: str, pos: int, step: int) -> tuple[Mismatch, int] | None:
    """Compare a PLACEHOLDER at the end (``step`` 1) or start (-1) of a quote with the words there.

    Returns the mismatch and the number of manuscript words it covers, or None."""
    toks, n = stream.tokens, len(stream.tokens)
    if stream.kind == "pdf":
        # No further than the formula is long; not across a page break, where other text intervenes.
        reach = min(8, len(re.findall(r"\w+", re.sub(r"\\[A-Za-z]+", " ", _math(shown)))) + 2)
        edge = pos if step > 0 else pos - 1
        ahead = min(max(edge + step * reach, 0), n - 1)
        if not 0 <= edge < n or stream.pages[ahead] != stream.pages[edge]:
            return None
    else:
        reach = 8
    span = (pos, pos)
    for t in range(reach + 1):
        a, b = (pos, pos + t) if step > 0 else (pos - t, pos)
        if a < 0 or b > n:
            break
        if step < 0 and t == 0 and _cited(shown) and a and _cited(stream.display[a - 1]) and toks[a - 1] == REF_MARK:
            continue
        if _span_agrees(stream, shown, a, b):
            return None
        if span == (pos, pos) and t and (toks[b - 1 if step > 0 else a] in _MARKS or (
                t > 1 and any(c.isdigit() for w in toks[a:b] for c in w))):
            span = (a, b)
    return Mismatch(tuple(shown.split(_MARK_END)), tuple(stream.display[span[0]:span[1]])), span[1] - span[0]


def _match_from(stream: Stream, q: list[tuple[str, str]], start: int, exact: bool = True) -> Hit | None:
    """The match of ``q`` that begins at manuscript word ``start``, or None.

    The quote's PLACEHOLDER may stand for up to eight manuscript words; a source's REF_MARK and
    MATH_MARK for up to eight reference-like or short quote words. In a PDF, a quote may skip up
    to 150 words where a page break falls (footnotes, running header, a float at the top of the
    next page), and two quote words may be one PDF word ("intra-" "urban").

    The numbers in formulas and the citation keys must agree. Without ``exact`` they may differ;
    the match with the fewest differences is returned.
    """
    toks = stream.tokens
    n_m, n_q = len(toks), len(q)
    pdf = stream.kind == "pdf"
    # One stack per total cost of the mismatches; the lowest is emptied first.
    stacks: list[list[tuple[int, int, bool, tuple[Mismatch, ...]]]] = [[(start, 0, False, ())]]

    def push(i: int, j: int, skipped: bool, bad: tuple[Mismatch, ...], more: Mismatch | None = None) -> None:
        if more is not None:
            if exact:
                return
            bad += (more,)
        cost = sum(x.cost for x in bad)
        while len(stacks) <= cost:
            stacks.append([])
        stacks[cost].append((i, j, skipped, bad))

    seen: set[tuple[int, int, bool]] = set()
    while any(stacks):
        i, j, skipped, bad = next(s for s in stacks if s).pop()
        if (i, j, skipped) in seen:
            continue
        seen.add((i, j, skipped))
        if j == n_q:
            return Hit(start, i, bad)
        qn, qr = q[j]
        if qn == PLACEHOLDER:
            for t in range(min(8, n_m - i), -1, -1):
                agrees = qr == _MARK_DISPLAY[PLACEHOLDER] or _span_agrees(stream, qr, i, i + t)
                push(i + t, j + 1, skipped, bad, None if agrees else Mismatch(
                    tuple(qr.split(_MARK_END)), tuple(stream.display[i:i + t])))
            continue
        if i >= n_m:
            continue
        m = toks[i]
        if m == REF_MARK or m == MATH_MARK:
            disp = stream.display[i]
            most = 0
            while most < 8 and j + most < n_q and q[j + most][0] != PLACEHOLDER and (
                    _ref_like(*q[j + most], disp) if m == REF_MARK else _math_like(*q[j + most])):
                most += 1
            least = 0 if j else 1  # a match does not begin with a mark that stands for nothing
            for t in range(most, least - 1, -1):  # the last one pushed, the shortest, is tried first
                agrees = m == REF_MARK or disp == _MARK_DISPLAY[MATH_MARK] or formulas_agree_with_words(
                    _math(disp), [w for w, _ in q[j:j + t]])
                push(i + 1, j + t, skipped, bad, None if agrees else Mismatch(
                    tuple(r for _, r in q[j:j + t]), (disp,)))
            continue
        if pdf and j + 1 < n_q and m.startswith(qn) and m != qn:
            joined, k = qn, j
            while k + 1 < n_q and len(joined) < len(m) and m.startswith(joined + q[k + 1][0]):
                k += 1
                joined += q[k][0]
            if joined == m:
                push(i + 1, k + 1, skipped, bad)
        if m == qn:
            push(i + 1, j + 1, skipped, bad)
        elif pdf and j >= 3 and not skipped and i > 0:
            # At the foot of a page (after at least three matching words), skip a block of words
            # across the page break -- footnotes, running header, a float at the top of the next
            # page -- and resume where the quote continues.
            page = stream.pages[i - 1]
            near_end = i + 60 >= n_m or stream.pages[min(i + 60, n_m - 1)] != page
            if near_end:
                for k in stream.positions(qn):
                    if i < k <= i + _PAGE_SKIP and stream.pages[k] != page:
                        push(k, j, True, bad)
    return None


def _find(stream: Stream, qwords: list[tuple[str, str]] | list[str], exact: bool) -> list[Hit]:
    q = [w if isinstance(w, tuple) else (w, _MARK_DISPLAY.get(w, w)) for w in qwords]
    q = [w for w in q if w[0] not in (REF_MARK, MATH_MARK)]
    core = _strip_ph(q)
    if not core:
        return []
    lead = q[0][1] if q[0][0] == PLACEHOLDER else ""
    trail = q[-1][1] if q[-1][0] == PLACEHOLDER else ""
    first = core[0][0]
    starts = set(stream.positions(first)) | set(stream.positions(REF_MARK)) | set(stream.positions(MATH_MARK))
    if stream.kind == "pdf":
        starts |= {k for k, t in enumerate(stream.tokens) if len(t) > len(first) and t.startswith(first)}
    hits: list[Hit] = []
    for a in sorted(starts):
        if hits and a < hits[-1].end:
            continue
        hit = _match_from(stream, core, a, exact)
        if hit is None or hit.end <= a:
            continue
        before = _edge_mismatch(stream, lead, a, -1) if lead else None
        after = _edge_mismatch(stream, trail, hit.end, 1) if trail else None
        if exact and (before or after):
            continue
        hits.append(Hit(a, hit.end,
                        (before[:1] if before else ()) + hit.mismatches + (after[:1] if after else ()),
                        (a - (before[1] if before else 0), hit.end + (after[1] if after else 0))))
    return hits


def find_exact(stream: Stream, qwords: list[tuple[str, str]] | list[str]) -> list[tuple[int, int]]:
    """All places where the quote occurs word for word (after normalisation).

    ``qwords`` are (normalised, as written) pairs from :func:`words`, or normalised words only.
    Non-overlapping matches are returned as (first word, end) index pairs. The numbers in
    formulas and the keys of citations must agree too.
    """
    return [(h.start, h.end) for h in _find(stream, qwords, exact=True)]


def find_other_values(stream: Stream, qwords: list[tuple[str, str]] | list[str]) -> list[Hit]:
    """Places where the words of the quote occur, but with other numbers in a formula or other
    citations. Those with the fewest differences are returned."""
    hits = _find(stream, qwords, exact=False)
    costs = [sum(m.cost for m in h.mismatches) for h in hits]
    return [h for h, cost in zip(hits, costs) if cost == min(costs)]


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
