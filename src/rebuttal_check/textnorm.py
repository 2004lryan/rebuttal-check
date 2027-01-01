"""Normalised word streams and matching of quoted passages against them."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import NamedTuple

from .formulas import (NUM_CITE, formulas_agree_with_pdf, formulas_agree_with_words, read_values, same_formulas,
                       split_trailing_symbols, symbols_agree, symbols_before)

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
_INTEGER_PAIR = re.compile(r"\[\s*\d+\s*[,;\u2013\u2014-]\s*\d+\s*\]")
# Right before a pair of integers in brackets, these tell that it is an interval and not a citation.
_INTERVAL = re.compile(
    r"(?:\b(?:interval|range|window|domain|between|CI|CrI|HDI|IQR)\b(?:\s*\([^()]{0,12}\))?"
    r"\s*(?:of|is|was|were|from|in|to|=|:|,)?|\b(?:re)?(?:scaled|normali[sz]ed|clipped|mapped|restricted|limited)\s+to"
    r"|[=<>\u2208\u2264\u2265])\s*$", re.I)
# A power of ten written partly as a formula: 10$^{-5}$, 1.2$\times$10$^{-5}$.
_MATH = "[" + PLACEHOLDER + MATH_MARK + "]math:"
_SPLIT_POWER = [
    (re.compile(rf"(?<![\w.,])10\s*({_MATH})\s*(?=\^)"), r"\g<1>10"),
    (re.compile(rf"\u00d7\s*({_MATH})(?=10\^)"), r"\1\\times "),
    (re.compile(rf"({_MATH}[^{_MARK_END}]*\\(?:times|cdot))\s*{_MARK_END}\s*{_MATH}(?=10\^)"), r"\1 "),
    (re.compile(rf"(?<![\w.,])(\d+(?:\.\d+)?)\s*({_MATH})\s*(?=\\(?:times|cdot)\s*10\^)"), r"\2\1"),
]
_CONTEXT = 80  # characters of the preceding text that decide how a word is read


class Word(NamedTuple):
    norm: str  # normalised
    raw: str  # as written
    gap: str = ""  # the text between the previous word and this one
    relation: str = ""  # a comparison symbol in the gap
    sign: str = ""  # of a number: "-", "" or, for "5-10" and "COVID-19", "?"


def fold(s: str) -> str:
    """Compatibility-decompose, drop accents and case-fold."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.casefold()


def words(text: str, context: str = "") -> list[Word]:
    """Split text that follows ``context`` into words.

    Punctuation and spacing only go into ``gap``, numeric citations such as ``[12]`` or ``[3, 5-7]``
    are removed unless they are intervals, and ligatures, accents and letter case do not matter.
    Math is written as ``$...$``, citations and cross-references as ``[cite:smith2020]`` and ``[ref:fig:map]``;
    neighbouring PLACEHOLDERs become one, with their sources separated by _MARK_END.
    """
    def without_citations(m: re.Match) -> str:
        if m.group(1):
            return m.group(1)
        if _INTEGER_PAIR.fullmatch(m.group(0)):
            before = text[max(0, m.start() - _CONTEXT):m.start()]
            if _INTERVAL.search(before if m.start() >= _CONTEXT else context + before):
                return m.group(0)
        return " "

    out: list[Word] = []
    previous, end = "", 0
    for m in _TOKEN.finditer(context):
        previous, end = m.group(0), m.end()
    if previous[:1] in _MARKS and previous.endswith(_MARK_END):
        previous = _shown(previous[1:-1])
    pending = context[end:]
    for split, joined in _SPLIT_POWER:
        text = split.sub(joined, text)
    text = _CARRIED_OR_NUM_CITE.sub(without_citations, text)
    end = 0
    for m in _TOKEN.finditer(text):
        raw, gap = m.group(0), pending + text[end:m.start()]
        pending, end = "", m.end()
        if raw[0] in _MARKS:
            mark = raw[0]
            source = _shown(raw[1:-1]) if raw.endswith(_MARK_END) else _MARK_DISPLAY[mark]
            relation, sign = _symbols_before(previous, gap, "0")
            if out and out[-1].norm == mark and (mark == PLACEHOLDER or not raw.endswith(_MARK_END)):
                last = out.pop()
                if raw.endswith(_MARK_END):
                    between = [relation + ("-" if sign else "")] if relation or sign else []
                    source = _MARK_END.join([last.raw, *between, source])
                out.append(last._replace(raw=source))
            else:
                out.append(Word(mark, source, gap, relation, "?" if sign else ""))
            previous = source
            continue
        for part in _TOKEN.findall(fold(raw)):
            out.append(Word(part, raw, gap, *_symbols_before(previous, gap, part)))
            previous, gap = raw, ""
    return out


class _Number(NamedTuple):
    """A number in running text: ``factor``, times ten to the ``exponent`` if it has one."""

    factor: str
    exponent: str
    words: int  # how many words it takes


_NUMBER_WORDS = 5  # the most words that a number takes: "1", "2", "x", "10" and "5" of 1.2 x 10^5
_RAISED = re.compile("(\\d+?)([\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+)")  # 10\u2075 is one word
_E_SIGN = re.compile("[+\u2212\u2013-]")
_POWER_SIGN = re.compile("\\^?\\{?[+\u2212-]|\\^\\{?\u2013?|\u207b")


def _raised(w: Word) -> tuple[str, str]:
    """The digits of a word and its superscript digits."""
    m = _RAISED.fullmatch(w.raw)
    return (m.group(1), fold(m.group(2))) if m else (w.norm, "")


def _number_at(words_: list[Word], first: bool = False) -> _Number | None:
    """The number that begins at the first of ``words_``, or None. ``first``: nothing stands before it.

    "1e-5", "10^-5" and "1 x 10^-5" are the same number, and so are ".05" and "0.05".
    """
    if not words_[0].norm[:1].isdecimal():
        return None

    def exponent(k: int, sign: re.Pattern) -> _Number | None:
        if k < len(words_) and words_[k].norm.isdecimal() and sign.fullmatch(words_[k].gap):
            return _Number(factor, words_[k].norm.lstrip("0") or "0", k + 1)
        return None

    k, whole, gap = 0, "", words_[0].gap
    if re.search(r"(?<![\w.])\.$", gap) and (first or gap != "."):  # not "v.2" or "1...5"
        whole = "0."
    elif words_[0].norm.isdecimal() and len(words_) > 1 and words_[1].gap == ".":
        k, whole = 1, words_[0].norm + "."
    base, raised = _raised(words_[k])
    m = re.fullmatch(r"(\d+)(x10|e\d*)?", base)
    if not m:
        return None
    factor, suffix = whole + m.group(1), m.group(2) or ""
    if suffix[:1] == "e":
        return _Number(factor, suffix[1:].lstrip("0") or "0", k + 1) if suffix[1:] else exponent(k + 1, _E_SIGN)
    plain = None if suffix or raised else _Number(factor, "", k + 1)
    if factor == "10" and not suffix:
        factor = "1"
    elif not suffix:
        if k + 2 < len(words_) and words_[k + 1].norm == "x":
            k += 2
        elif k + 1 < len(words_) and re.fullmatch("\\s*[\u00d7\u00b7*]\\s*", words_[k + 1].gap):
            k += 1
        else:
            return plain
        base, raised = _raised(words_[k])
        if base != "10":
            return plain
    if raised:
        return _Number(factor, raised, k + 1)
    return exponent(k + 1, _POWER_SIGN) or plain


def _numerals(words_: list[Word]) -> tuple[list[str], list[_Number]]:
    """The normalised words, with the digits of "1e-5" and "1 x 10^-5" as those of 10^{-5}, and these numbers."""
    out = [w.norm for w in words_]
    if not re.search(r"\d", " ".join(out)):
        return out, []
    out = []
    powers: list[_Number] = []
    k = 0
    while k < len(words_):
        number = _number_at(words_[k:k + _NUMBER_WORDS])
        if number and number.exponent:
            out += [number.factor] * (number.factor != "1") + ["10", number.exponent]
            powers.append(number)
            k += number.words
        else:
            out += [part for part in _raised(words_[k]) if part]
            k += 1
    return out, powers


def _powers_agree(formula: str, printed: list[_Number]) -> bool:
    """Are the powers of ten that a PDF shows, such as "1e-5" or "10-5", those of a formula?"""
    v = read_values(formula)
    if not printed or len(printed) != len(v.exponents) or set(v.powers) != {"10"}:
        return True
    return [p.exponent for p in printed] == v.exponents and all(p.factor in ("1", *v.line) for p in printed)


_MAY_HOLD_SYMBOLS = re.compile(r"[^\s\w.,;:()\[\]\"'/]")


def _symbols_before(previous: str, gap: str, word: str) -> tuple[str, str]:
    """The comparison and the sign before a word, also when the formula before it ends with them."""
    if previous[-1:] in ("$", "\u2026") or "\\" in previous:
        trailing = split_trailing_symbols(_math(previous))[1]
        gap = "".join(read_values(trailing).relations) + ("-" if trailing[-1:] in ("-", "\u2212") else "") + gap
        previous = "x"
    elif not _MAY_HOLD_SYMBOLS.search(gap):
        return "", ""
    return symbols_before(previous, gap, word)


def _shown(source: str) -> str:
    kind, _, content = source.partition(":")
    return {"math": f"${content}$", "macro": content}.get(kind, f"[{source}]")


def _math(shown: str) -> str:
    """The formulas among the sources of a mark, with the symbols between them."""
    out = ""
    for p in shown.split(_MARK_END):
        if p[:1] in ("$", "\\"):
            out += (" ; " if out[-1:].strip() else "") + p.strip("$")
        elif p[:1] != "[" and p != _MARK_DISPLAY[PLACEHOLDER]:
            out += f" {p} "
    return out


def _formula(mark: Word) -> str:
    """The formula of a mark with a minus that stands before it, without the symbols it ends with."""
    return ("x-" if mark.sign else "") + split_trailing_symbols(_math(mark.raw))[0]


def _compares(mark: Word) -> bool:
    """Does the formula of a mark state a comparison, so that it cannot stand for nothing?"""
    return bool(read_values(_formula(mark)).relations)


def _may_print(mark: Word, printed: list[Word]) -> bool:
    """Do a formula of the source and the words of a quote both state a comparison, or neither?

    One before the first word may stand outside the formula, and an unknown macro may print one."""
    if not printed:
        return not _compares(mark)
    return _compares(mark) or bool(read_values(_formula(mark)).unknown) or not any(w.relation for w in printed[1:])


def _symbols(words_: list[Word]) -> tuple[list[str], list[tuple[str, str, str]]]:
    """The comparison symbols and the signed numbers of some words, formulas included."""
    relations: list[str] = []
    signs: list[tuple[str, str, str]] = []
    joined = False  # is the last number in ``signs`` followed directly by this word?
    k = 0
    while k < len(words_):
        w = words_[k]
        number = None if w.norm in _MARKS else _number_at(words_[k:k + _NUMBER_WORDS])
        if number and number.exponent:
            last = words_[k + number.words - 1]
            if number.factor == "1":
                signs.append(("10", w.sign, "line"))
            else:
                signs += [(number.factor, w.sign, "line"), ("10", "", "line")]
            sign = last.sign if number.words > 1 else ""
            if sign == "?" and (number.words > 2 or last.gap == "\u2212"):  # 1x10-5 is no range
                sign = "-"
            signs.append((number.exponent, sign, "exponents"))
            if w.relation:
                relations.append(w.relation)
            k += number.words
            joined = False
            continue
        k += 1
        if w.relation:
            relations.append(w.relation)
        if w.norm in _MARKS:
            v = read_values(_formula(w))
            relations += v.relations
            signs += v.signs
            joined = False
            continue
        digits = re.match(r"\d*", w.norm).group(0)
        if digits and joined and w.gap in (".", ","):
            number, sign, where = signs.pop()
            signs.append((number + w.gap.strip(",") + digits, sign, where))
        elif digits:
            signs.append(("0." + digits if re.search(r"(?<!\w)\.$", w.gap) else digits, w.sign, "line"))
        joined = w.norm == digits != ""
    return relations, signs


def _written(words_: list[Word], relation: bool = False) -> str:
    """Words as they stand in the text, with the sign and the ``relation`` before the first one."""
    if not words_:
        return ""
    first = words_[0]
    out = (f"{first.relation} " if relation and first.relation else "") + ("-" if first.sign == "-" else "") + first.raw
    for before, w in zip(words_, words_[1:]):
        if w.raw is not before.raw or w.gap:  # not the second part of one word as written
            out += w.gap + w.raw
    return " ".join(out.replace(_MARK_END, " ").split())


def _length(math: str) -> int:
    """About how many words a formula prints, at most: ".05" may be printed as "0.05", which is two."""
    return len(re.findall(r"\w+|(?<!\d)\.(?=\d)", re.sub(r"\\[A-Za-z]+", " ", math))) + 2


def _reach(math: str) -> int:
    """How many words of a source a formula may stand for: eight, or more when it is longer than that."""
    return max(8, _length(math))


def _cited(shown: str) -> set[str]:
    """The citation keys among the sources of a mark."""
    return {key for p in shown.split(_MARK_END) if p.startswith("[cite:") for key in p[6:-1].split(",") if key}


def tokens(text: str) -> list[str]:
    return [w.norm for w in words(text)]


@dataclass
class Stream:
    """A manuscript as one sequence of normalised words, with page and line of each word."""

    name: str
    kind: str  # "tex" or "pdf"
    tokens: list[str] = field(default_factory=list)
    display: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    symbols: list[tuple[str, str]] = field(default_factory=list)  # Word.relation and Word.sign
    pages: list[int | None] = field(default_factory=list)
    lines: list[int | None] = field(default_factory=list)
    page_count: int = 0
    pages_with_line_numbers: set[int] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    _index: dict[str, list[int]] | None = None
    _context: str = ""

    def add(self, text: str, page: int | None = None, line: int | None = None) -> None:
        for w in words(text, self._context):
            if w.norm == PLACEHOLDER:
                continue
            self.tokens.append(w.norm)
            self.display.append(w.raw)
            self.gaps.append(w.gap)
            self.symbols.append((w.relation, w.sign))
            self.pages.append(page)
            self.lines.append(line)
        self._context = f"{self._context} {text}"[-_CONTEXT:] + " "
        self._index = None

    def words(self, a: int, b: int) -> list[Word]:
        return [Word(self.tokens[k], self.display[k], self.gaps[k], *self.symbols[k]) for k in range(a, b)]

    def positions(self, token: str) -> list[int]:
        if self._index is None:
            index: dict[str, list[int]] = {}
            for k, t in enumerate(self.tokens):
                index.setdefault(t, []).append(k)
            self._index = index
        return self._index.get(token, [])

    def snippet(self, a: int, b: int, limit: int = 40) -> str:
        words_ = [w._replace(raw=w.raw[:56] + "...$") if w.norm in _MARKS and len(w.raw) > 60 else w
                  for w in self.words(a, b)]
        if len(words_) > limit:
            half = limit // 2
            return f"{_written(words_[:half], True)} ... {_written(words_[-half:])}"
        return _written(words_, True)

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
    """A value or citation where the quote and the manuscript state something else."""

    quoted: str  # as written
    found: str

    @property
    def cost(self) -> int:
        """Another value in the same place is a likelier explanation than nothing in its place."""
        return 1 if self.quoted and self.found else 2

    def __str__(self) -> str:
        return f'"{self.quoted}" -> "{self.found}"' if self.found else f'"{self.quoted}" not in manuscript'


def _mismatch(quoted: list[Word], found: list[Word]) -> Mismatch:
    relation = bool(quoted and found) and quoted[0].relation != found[0].relation
    return Mismatch(_written(quoted, relation), _written(found, relation))


def _number(words_: list[Word]) -> list[Word]:
    """The first word, and the rest of the number when it begins one: "0" and "35" of 0.35."""
    n = 1
    while n < len(words_) and words_[n - 1].norm.isdigit() and words_[n].norm[:1].isdigit() and words_[n].gap in (".", ","):
        n += 1
    return words_[:n]


def _splits_number(words_: list[Word], formula: str = "") -> bool:
    """Would a boundary between these two words cut a decimal number, or a power of ten like one in ``formula``?"""
    if len(words_) < 2 or not words_[1].norm[:1].isdigit():
        return False
    before, gap = words_[0].norm, words_[1].gap
    if gap == ".":
        return before.isdigit()
    return before == "10" and bool(_POWER_SIGN.fullmatch(gap)) and "10" in read_values(formula).powers


def _same_symbols(a: tuple[list[str], list[tuple[str, str, str]]], b: tuple[list[str], list[tuple[str, str, str]]],
                  pdf: bool, full: bool) -> bool:
    """Are the symbols of the quote (``a``) and the manuscript (``b``) not in conflict?"""
    relations_a, relations_b = a[0], b[0]
    if full and len(relations_b) < len(relations_a):
        return False
    if pdf and not full and "\u2260" in relations_a + relations_b:  # some PDFs print only the equals sign of it
        relations_a = relations_b = []
    shown = {number for number, _, where in b[1] if where == "exponents"}
    # See formulas_agree_with_pdf.
    signs_a = [s for s in a[1] if not pdf or full or s[2] == "line" or s[0] in shown]
    return symbols_agree(relations_a, signs_a, relations_b, b[1])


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


def _strip_ph(q: list[Word]) -> list[Word]:
    q = list(q)
    while q and q[0][0] == PLACEHOLDER:
        q.pop(0)
    while q and q[-1][0] == PLACEHOLDER:
        q.pop()
    return q


def _span_agrees(stream: Stream, ph: Word, a: int, b: int, full: bool = False) -> bool:
    """May the PLACEHOLDER ``ph`` of a quote stand for the words ``a`` to ``b``?"""
    return _values_agree(stream, ph, a, b, full) and not (a == b and _compares(ph)) and _same_symbols(
        _symbols([ph]), _symbols(stream.words(a, b)), stream.kind == "pdf", full)


def _values_agree(stream: Stream, ph: Word, a: int, b: int, full: bool) -> bool:
    toks, disp, shown = stream.tokens, stream.display, ph.raw
    plain, powers = _numerals([w for w in stream.words(a, b) if w.norm not in _MARKS])
    math = _math(shown)
    if b < len(toks) and toks[b].isdigit() and stream.gaps[b].endswith("[") and NUM_CITE.search(math) \
            and not any(t.isdigit() for t in plain):
        return False  # an interval stands right after these words
    if stream.kind == "pdf":
        return formulas_agree_with_pdf(math, plain, full) and _powers_agree(math, powers)
    keys = _cited(shown)
    if keys:
        cited = set().union(*(_cited(disp[k]) for k in range(a, b) if toks[k] == REF_MARK))
        if cited and cited != keys:
            return False
        if not cited and b < len(toks) and toks[b] == REF_MARK and _cited(disp[b]):
            return False  # the citation stands right after these words
    if not any(ch.isdigit() for t in plain for ch in t):
        return same_formulas(_formula(ph), " ; ".join(_formula(w) for w in stream.words(a, b) if w.norm == MATH_MARK))
    others = " ; ".join(_math(disp[k]) for k in range(a, b) if toks[k] == MATH_MARK)
    return formulas_agree_with_words(math, plain, others=others, refs="[" in {p[:1] for p in shown.split(_MARK_END)})


def _edge_mismatch(stream: Stream, ph: Word, pos: int, step: int, full: bool) -> tuple[Mismatch, int] | None:
    """Compare the PLACEHOLDER ``ph`` at the end (``step`` 1) or start (-1) of a quote with the words there.

    Returns the mismatch and the number of manuscript words it covers, or None."""
    toks, n, shown = stream.tokens, len(stream.tokens), ph.raw
    if stream.kind == "pdf":
        # No further than the formula is long; not across a page break, where other text intervenes.
        reach = _length(_math(shown))
        edge = pos if step > 0 else pos - 1
        ahead = min(max(edge + step * reach, 0), n - 1)
        if not 0 <= edge < n or stream.pages[ahead] != stream.pages[edge]:
            return None
    else:
        reach = _reach(_math(shown))
    span = (pos, pos)
    for t in range(reach + 1):
        a, b = (pos, pos + t) if step > 0 else (pos - t, pos)
        if a < 0 or b > n:
            break
        if step > 0 and t and b < n and _splits_number(stream.words(b - 1, b + 1), _math(shown)):
            continue
        if step < 0 and t == 0 and _cited(shown) and a and _cited(stream.display[a - 1]) and toks[a - 1] == REF_MARK:
            continue
        if _span_agrees(stream, ph, a, b, full):
            return None
        if span == (pos, pos) and t and (toks[b - 1 if step > 0 else a] in _MARKS or (
                t > 1 and any(c.isdigit() for w in toks[a:b] for c in w))):
            span = (a, b)
    return _mismatch([ph], stream.words(*span)), span[1] - span[0]


def _same_number(quoted: list[Word], found: list[Word], first: bool) -> tuple[list[Word], list[Word]]:
    """The words at the start of a quote and of the manuscript that are the same number, or none."""
    a, b = _number_at(quoted, first), _number_at(found)
    return (quoted[:a.words], found[:b.words]) if a and b and a[:2] == b[:2] else ([], [])


def _joint_formulas(quoted: list[Word], mark: Word) -> list[int]:
    """How many of the ``quoted`` words, formulas among them, one formula ``mark`` of the source may stand for.

    A letter may have "$R^2$ = 0.91" or "10 m$^2$" where the source has one formula."""
    if not any(w.norm == PLACEHOLDER for w in quoted):
        return []
    source, out = fold(mark.raw), []
    for t, w in enumerate(quoted, 1):
        if w.norm == PLACEHOLDER:
            if not _math(w.raw).strip() or _cited(w.raw):
                break
        elif not (w.norm.isdecimal() or w.norm in source or not w.norm.isascii()):
            break
        part = quoted[:t]
        formulas = [x for x in part if x.norm == PLACEHOLDER]
        plain = [x for x in part if x.norm != PLACEHOLDER]
        if not formulas or not plain:
            continue
        others = " ; ".join(_formula(x) for x in formulas)
        if any(x.relation for x in part[1:]) or any(_compares(x) for x in formulas):
            if not _compares(mark) and not read_values(_formula(mark)).unknown:
                continue
        if any(c.isdigit() for x in plain for c in x.norm):
            same = formulas_agree_with_words(_math(mark.raw), _numerals(plain)[0], others=others)
        else:
            same = same_formulas(others, _formula(mark))
        if same and _same_symbols(_symbols(part), _symbols([mark]), False, False):
            out.append(t)
    return out


#: From a manuscript word and a quote word to the next ones, over words that differ by the mismatch, if any.
_Step = tuple[int, int, "Mismatch | None"]


@dataclass
class _Known:
    """What the searches for one quote from different starts have in common."""

    failed: set[tuple[int, int, bool]] = field(default_factory=set)  # from here, no exact match
    steps: dict[tuple[int, int], list[_Step]] = field(default_factory=dict)


def _steps(stream: Stream, q: list[Word], i: int, j: int, full: bool) -> list[_Step]:
    """The ways in which a formula, a citation or a number may match at manuscript word ``i``, quote word ``j``.

    The last one should be tried first."""
    toks, n_m = stream.tokens, len(stream.tokens)
    out: list[_Step] = []
    word = q[j]
    mark = stream.words(i, i + 1)[0] if i < n_m and toks[i] in _MARKS else None
    if word.norm == PLACEHOLDER:
        formula = _math(word.raw)
        for t in range(min(_reach(formula), n_m - i), -1, -1):
            if t and i + t < n_m and _splits_number(stream.words(i + t - 1, i + t + 1), formula):
                continue
            agrees = word.raw == _MARK_DISPLAY[PLACEHOLDER] or _span_agrees(stream, word, i, i + t, full)
            out.append((i + t, j + 1, None if agrees else _mismatch([word], stream.words(i, i + t))))
    elif mark:
        shown = mark.raw
        most, reach = 0, _reach(_math(shown))
        while most < reach and j + most < len(q) and q[j + most].norm != PLACEHOLDER and (
                _ref_like(*q[j + most][:2], shown) if mark.norm == REF_MARK else _math_like(*q[j + most][:2])):
            most += 1
        least = 0 if j else 1  # a match does not begin with a mark that stands for nothing
        for t in range(most, least - 1, -1):
            if t and _splits_number(q[j + t - 1:j + t + 1]):
                continue
            agrees = mark.norm == REF_MARK or shown == _MARK_DISPLAY[MATH_MARK] or (
                formulas_agree_with_words(_math(shown), _numerals(q[j:j + t])[0])
                and _may_print(mark, q[j:j + t])
                and _same_symbols(_symbols(q[j:j + t]), _symbols([mark]), False, full))
            out.append((i + 1, j + t, None if agrees else _mismatch(q[j:j + t], [mark])))
    elif word.norm[0].isdecimal() and toks[i][0].isdecimal():
        quoted, found = _same_number(q[j:j + _NUMBER_WORDS], stream.words(i, min(i + _NUMBER_WORDS, n_m)), j == 0)
        if [w.norm for w in quoted] != [w.norm for w in found]:
            agrees = _same_symbols(_symbols(quoted), _symbols(found), stream.kind == "pdf", full)
            out.append((i + len(found), j + len(quoted), None if agrees else _mismatch(quoted, found)))
    if mark and mark.norm == MATH_MARK:
        out += [(i + 1, j + t, None) for t in _joint_formulas(q[j:j + 8], mark)]
    return out


def _match_from(stream: Stream, q: list[Word], start: int, exact: bool = True, full: bool = False,
                known: _Known | None = None) -> Hit | None:
    """The match of ``q`` that begins at manuscript word ``start``, or None.

    The quote's PLACEHOLDER may stand for up to eight manuscript words; a source's REF_MARK and
    MATH_MARK for up to eight reference-like or short quote words. In a PDF, a quote may skip up
    to 150 words where a page break falls (footnotes, running header, a float at the top of the
    next page), and two quote words may be one PDF word ("intra-" "urban").

    The numbers in formulas, the citation keys, and the signs and comparisons must agree. Without
    ``exact`` they may differ; the match with the fewest differences is returned. ``known`` is
    shared by the calls for the same quote.
    """
    known = known or _Known()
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
        if (i, j, skipped) in seen or exact and (i, j, skipped) in known.failed:
            continue
        seen.add((i, j, skipped))
        if j == n_q:
            return Hit(start, i, bad)
        qn = q[j].norm
        if i >= n_m and qn != PLACEHOLDER:
            continue
        m = toks[i] if i < n_m else ""
        if qn == PLACEHOLDER or m in _MARKS or qn[0].isdecimal() and m[0].isdecimal():
            if (i, j) not in known.steps:
                known.steps[i, j] = _steps(stream, q, i, j, full)
            for to_i, to_j, more in known.steps[i, j]:
                push(to_i, to_j, skipped, bad, more)
            if qn == PLACEHOLDER or m in _MARKS:
                continue
        if pdf and j + 1 < n_q and m.startswith(qn) and m != qn:
            joined, k = qn, j
            while k + 1 < n_q and len(joined) < len(m) and m.startswith(joined + q[k + 1].norm):
                k += 1
                joined += q[k].norm
            if joined == m:
                push(i + 1, k + 1, skipped, bad)
        if m == qn:
            more = None
            if (q[j].relation, q[j].sign) != stream.symbols[i]:
                quoted, found = _number(q[j:j + 4]), _number(stream.words(i, min(i + 4, n_m)))
                if not _same_symbols(_symbols(quoted), _symbols(found), pdf, full):
                    more = _mismatch(quoted, found)
            push(i + 1, j + 1, skipped, bad, more)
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
    if exact:
        known.failed |= seen
    return None


def _match_with_edges(stream: Stream, core: list[Word], lead: Word | None, trail: Word | None, start: int,
                      full: bool, known: tuple[_Known, ...]) -> Hit | None:
    """A match in which a formula of the source covers both a formula at an edge of the quote and the words by it."""
    at_mark = stream.tokens[start] == MATH_MARK
    if at_mark and not (lead and _joint_formulas([lead, *core[:7]], stream.words(start, start + 1)[0])):
        return None
    for (before, after), shared in zip(((None, trail), (lead, None), (lead, trail)), known):
        if before is None and after is None or at_mark != bool(before):
            continue
        hit = _match_from(stream, [before] * bool(before) + core + [after] * bool(after), start, True, full, shared)
        if hit is None or hit.end <= start:
            continue
        if before is None and lead and _edge_mismatch(stream, lead, start, -1, full):
            continue
        if after is None and trail and _edge_mismatch(stream, trail, hit.end, 1, full):
            continue
        return hit
    return None


def _find(stream: Stream, qwords: list[Word] | list[str], exact: bool, full: bool = False) -> list[Hit]:
    q = [w if isinstance(w, Word) else Word(w, _MARK_DISPLAY.get(w, w)) for w in qwords]
    q = [w for w in q if w.norm not in (REF_MARK, MATH_MARK)]
    core = _strip_ph(q)
    if not core:
        return []
    lead = q[0] if q[0].norm == PLACEHOLDER else None
    trail = q[-1] if q[-1].norm == PLACEHOLDER else None
    first = core[0][0]
    starts = set(stream.positions(first)) | set(stream.positions(REF_MARK)) | set(stream.positions(MATH_MARK))
    if stream.kind == "pdf":
        starts |= {k for k, t in enumerate(stream.tokens) if len(t) > len(first) and t.startswith(first)}
    if _number_at(core[:_NUMBER_WORDS], first=True):  # the manuscript may write it differently
        starts |= {k for k, t in enumerate(stream.tokens) if t[0].isdecimal()}
    hits: list[Hit] = []
    known, with_edges = _Known(), (_Known(), _Known(), _Known())
    joint = exact and stream.kind == "tex" and bool(lead or trail)
    for a in sorted(starts):
        if hits and a < hits[-1].end:
            continue
        hit = _match_from(stream, core, a, exact, full, known)
        if hit is None or hit.end <= a:
            if joint and (hit := _match_with_edges(stream, core, lead, trail, a, full, with_edges)):
                hits.append(hit)
            continue
        before = _edge_mismatch(stream, lead, a, -1, full) if lead else None
        after = _edge_mismatch(stream, trail, hit.end, 1, full) if trail else None
        if exact and (before or after):
            if joint and (hit := _match_with_edges(stream, core, lead, trail, a, full, with_edges)):
                hits.append(hit)
            continue
        hits.append(Hit(a, hit.end,
                        (before[:1] if before else ()) + hit.mismatches + (after[:1] if after else ()),
                        (a - (before[1] if before else 0), hit.end + (after[1] if after else 0))))
    return hits


def find_exact(stream: Stream, qwords: list[Word] | list[str], full: bool = False) -> list[tuple[int, int]]:
    """All places where the quote occurs word for word (after normalisation).

    ``qwords`` come from :func:`words`, or are normalised words only. Non-overlapping matches are
    returned as (first word, end) index pairs. The numbers in formulas, signs, comparisons and the
    keys of citations must agree too; with ``full``, also those that a PDF may not show reliably.
    """
    return [(h.start, h.end) for h in _find(stream, qwords, exact=True, full=full)]


def find_other_values(stream: Stream, qwords: list[Word] | list[str]) -> list[Hit]:
    """Places where the words of the quote occur, but with another sign or comparison, other numbers
    in a formula or other citations. Those with the fewest differences are returned."""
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
