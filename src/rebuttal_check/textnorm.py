"""Normalised word streams and matching of quoted passages against them."""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import accumulate
from typing import Iterator, NamedTuple

from .formulas import NUM_CITE, Atom, read_atoms, same_values, split_trailing_symbols, symbols_before
from .latex import _RELATION_COMMANDS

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
_REMOVED = "\ue004"  # around a numeric citation that is removed from the text
_TOKEN = re.compile(f"{_REMOVED}[^{_REMOVED}]*{_REMOVED}|{_CARRIED}" + r"|\w+|[" + "".join(_MARKS) + "]")
_CARRIED_OR_NUM_CITE = re.compile(f"({_CARRIED})|{NUM_CITE.pattern}")
_INTEGER_PAIR = re.compile(r"\[\s*\d+\s*[,;\u2013\u2014-]\s*\d+\s*\]")
# Right before a pair of integers in brackets, these tell that it is an interval and not a citation.
_INTERVAL = re.compile(
    r"(?:\b(?:interval|range|window|domain|between|CI|CrI|HDI|IQR)\b(?:\s*\([^()]{0,12}\))?"
    r"\s*(?:of|is|was|were|from|in|to|=|:|,)?|\b(?:re)?(?:scaled|normali[sz]ed|clipped|mapped|restricted|limited)\s+to"
    r"|[=<>\u2208\u2264\u2265])\s*$", re.I)
# A power written partly as a formula: 2$^{10}$, 10$^{-5}$, 1.2$\times$10$^{-5}$.
_MATH = "[" + PLACEHOLDER + MATH_MARK + "]math:"
_SPLIT_POWER = [
    (re.compile(rf"(?<![\w.,])(10|2)\s*({_MATH})\s*(?=\^)"), r"\2\1"),
    (re.compile(rf"\u00d7\s*({_MATH})(?=10\^)"), r"\1\\times "),
    (re.compile(rf"({_MATH}[^{_MARK_END}]*\\(?:times|cdot))\s*{_MARK_END}\s*{_MATH}(?=10\^)"), r"\1 "),
    (re.compile(rf"(?<![\w.,])(\d+(?:\.\d+)?)\s*({_MATH})\s*(?=\\(?:times|cdot)\s*10\^)"), r"\2\1"),
]
# A pair of integers in brackets that is written partly as a formula: [$3$, $7$], $[3$, 7].
_PART = rf"(?:\s|{_MATH}|{_MARK_END})*"
_SPLIT_PAIR = re.compile(rf"\[{_PART}(\d+){_PART}([,;]){_PART}(\d+){_PART}\]")
_CONTEXT = 80  # characters of the preceding text that decide how a word is read


class Word(NamedTuple):
    norm: str  # normalised
    raw: str  # as written
    gap: str = ""  # the text between the previous word and this one
    relation: str = ""  # a comparison symbol in the gap
    sign: str = ""  # of a number or a formula: "-", "" or, for "5-10" and "COVID-19", "?"
    before: str = ""  # pairs such as [3, 7], citations or intervals, that were removed before this word
    after: str = ""  # those that were removed after the last word


def fold(s: str) -> str:
    """Compatibility-decompose, drop accents and case-fold."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.casefold()


def _join_pair(m: re.Match) -> str:
    """Make a formula of its own of a _SPLIT_PAIR, and close and reopen the one in which it begins or ends."""
    marks = [x for x in m.string if x in (PLACEHOLDER, MATH_MARK)]
    if not marks or _MARK_END not in m.group(0) and not re.search(_MATH, m.group(0)):
        return m.group(0)
    start = f"{marks[0]}math:"
    before, after = (re.findall(f"{_MATH}|{_MARK_END}", x)[-1:] for x in (m.string[:m.start()], m.string[:m.end()]))
    return ((_MARK_END if before and before != [_MARK_END] else "")
            + f"{start}[{m.group(1)}{m.group(2)} {m.group(3)}]{_MARK_END}"
            + (start if after != [_MARK_END] else ""))


def words(text: str, context: str = "") -> list[Word]:
    """Split text that follows ``context`` into words.

    Punctuation and spacing only go into ``gap``, numeric citations such as ``[12]`` or ``[3, 5-7]``
    are removed unless they are intervals, and ligatures, accents and letter case do not matter.
    Math is written as ``$...$``, citations and cross-references as ``[cite:smith2020]`` and ``[ref:fig:map]``;
    the PLACEHOLDERs of neighbouring citations become one, see _joined.
    """
    def without_citations(m: re.Match) -> str:
        if m.group(1):
            return m.group(1)
        if _INTEGER_PAIR.fullmatch(m.group(0)):
            before = text[max(0, m.start() - _CONTEXT):m.start()]
            if _INTERVAL.search(before if m.start() >= _CONTEXT else context + before):
                return m.group(0)
        return f"{_REMOVED}{m.group(0)}{_REMOVED}"

    out: list[Word] = []
    previous, end = "", 0
    for m in _TOKEN.finditer(context):
        previous, end = m.group(0), m.end()
    if previous[:1] in _MARKS and previous.endswith(_MARK_END):
        previous = _shown(previous[1:-1])
    pending = context[end:]
    text = text.replace("\u00ba", "\u00b0")  # a degree sign typed as an ordinal one
    for split, joined in _SPLIT_POWER:
        text = split.sub(joined, text)
    text = re.sub(rf"{_MATH}\s*{_MARK_END}", " ", _SPLIT_PAIR.sub(_join_pair, text))
    text = _CARRIED_OR_NUM_CITE.sub(without_citations, text)
    end, removed = 0, ""
    for m in _TOKEN.finditer(text):
        raw, gap = m.group(0), pending + text[end:m.start()]
        pending, end = "", m.end()
        if raw[0] == _REMOVED:
            pending = gap + " "
            if _INTEGER_PAIR.fullmatch(raw[1:-1]):
                removed += raw[1:-1]
            continue
        start = len(out)
        if raw[0] in _MARKS:
            mark = raw[0]
            source = _shown(raw[1:-1]) if raw.endswith(_MARK_END) else _MARK_DISPLAY[mark]
            word = Word(mark, source, gap, *_symbols_before(previous, gap, "0"))
            if out and out[-1].norm == mark and not raw.endswith(_MARK_END):
                out[-1] = out[-1]._replace(raw=source)
            elif out and out[-1].norm == mark == PLACEHOLDER and out[-1].raw[:1] == source[:1] == "[":
                out[-1] = _joined([out[-1], word])
            else:
                out.append(word)
            previous = source
        else:
            for part in _TOKEN.findall(fold(raw)):
                out.append(Word(part, raw, gap, *_symbols_before(previous, gap, part)))
                previous, gap = raw, ""
        if removed and len(out) > start:
            out[start] = out[start]._replace(before=removed)
            removed = ""
    if removed and out:
        out[-1] = out[-1]._replace(after=removed)
    return out


class _Number(NamedTuple):
    """A number in running text: ``factor``, times ten to the ``exponent`` if it has one."""

    factor: str
    exponent: str
    words: int  # how many words it takes


_NUMBER_WORDS = 5  # the most words that a number takes: "1", "2", "x", "10" and "5" of 1.2 x 10^5
_RAISED = re.compile("(\\d+?)([\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+)")  # 10\u2075 is one word
# The subscript or superscript of a unit or symbol, as a formula of its own: $^{-2}$, $_2$
_SCRIPT = re.compile("[_^]\\s*\\{?\\s*([+\u2212\u2013-]?)\\s*(\\d+(?:\\.\\d+)?)\\s*[+\u2212-]?\\s*\\}?")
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
    if re.search(r"(?<![\w.])\.\Z", gap) and (first or gap != "."):  # not "v.2" or "1...5"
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
        if k + 2 < len(words_) and words_[k + 1].norm == "x" and not words_[k + 2].gap.strip():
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


_MAY_HOLD_SYMBOLS = re.compile(r"[^\s\w.,;:()\[\]\"'/]")


def _symbols_before(previous: str, gap: str, word: str) -> tuple[str, str]:
    """The comparison and the sign before a word, also when the formula before it ends with them."""
    if previous[-1:] in ("$", "\u2026") or "\\" in previous:
        trailing = split_trailing_symbols(_math(previous))[1]
        relation = trailing.rstrip("-\u2212")
        gap = "".join(x.text for x in read_atoms(relation)) + ("-" if relation != trailing else "") + gap
        previous = "x"
    elif not _MAY_HOLD_SYMBOLS.search(gap):
        return "", ""
    return symbols_before(previous, gap, word)


def _shown(source: str) -> str:
    kind, _, content = source.partition(":")
    return {"math": f"${content}$", "macro": content}.get(kind, f"[{source}]")


def _joined(marks: list[Word]) -> Word:
    """One mark for neighbouring ones, with their sources separated by _MARK_END."""
    sources = [marks[0].raw]
    for w in marks[1:]:
        sources += [w.relation + ("-" if w.sign else "")] * bool(w.relation or w.sign) + [w.raw]
    return marks[0]._replace(raw=_MARK_END.join(sources))


@lru_cache(maxsize=None)
def _math(shown: str) -> str:
    """The formulas among the sources of a mark, with the symbols between them."""
    out = ""
    for p in shown.split(_MARK_END):
        if p[:1] in ("$", "\\"):
            out += (" ; " if out[-1:].strip() else "") + p.strip("$")
        elif p[:1] != "[" and p != _MARK_DISPLAY[PLACEHOLDER]:
            out += f" {p} "
    return out


@lru_cache(maxsize=None)
def _formula_atoms(shown: str, sign: str) -> tuple[Atom, ...]:
    """The Atoms of a mark with a minus that stands before it, without the symbols it ends with."""
    return read_atoms({"-": "-", "?": "x-"}.get(sign, "") + split_trailing_symbols(_math(shown))[0])


def _holds(mark: Word, kind: str) -> bool:
    """Does the formula of a mark hold an Atom of this kind?"""
    return any(x.kind == kind for x in _formula_atoms(mark.raw, mark.sign))


_GROUP_GAP = re.compile(r",|'|\s+")
_LOWERED = re.compile("\\^.*|\u207b")


def _atoms(words_: list[Word], first: bool = False, pdf: bool = False) -> tuple[Atom, ...]:
    """The numbers, comparisons and unknown commands of some words, formulas included, in reading order.

    ``first``: nothing stands before the words."""
    out: list[Atom] = []
    k = 0
    while k < len(words_):
        w = words_[k]
        if w.relation:
            out.append(Atom("relation", w.relation))
        if w.norm in _MARKS:
            out += _formula_atoms(w.raw, w.sign)
            k += 1
            continue
        number = _number_at(words_[k:k + _NUMBER_WORDS], first and k == 0)
        if number and number.exponent:
            last = words_[k + number.words - 1]
            if number.factor != "1":
                out.append(Atom("number", number.factor, w.sign, "factor"))
            out.append(Atom("number", "10", w.sign if number.factor == "1" else ""))
            sign = last.sign if number.words > 1 else ""
            if sign == "?" and (number.words > 2 or last.gap == "\u2212"):  # 1x10-5 is no range
                sign = "-"
            out.append(Atom("number", number.exponent, sign, "power"))
            k += number.words
            continue
        after_number = k > 0 and words_[k - 1].norm[-1:].isdecimal()
        if number:
            role = joins = ""
            if _LOWERED.fullmatch(w.gap):  # 2^3, m^2
                role = "power" if k and words_[k - 1].norm.isdecimal() else "script"
            elif after_number and _GROUP_GAP.fullmatch(w.gap) and re.fullmatch(r"\d{3}(\.\d+)?", number.factor):
                joins = "group"
            elif after_number and pdf and w.gap != "." and w.gap.strip() == ".":
                joins = "decimals"
            out.append(Atom("number", number.factor, w.sign, role, joins))
            k += number.words
            continue
        base, raised = _raised(w)
        digits = re.match(r"\d*", base).group(0)
        if digits and k + 1 < len(words_) and base == digits and not raised and words_[k + 1].gap == "." \
                and (decimals := re.match(r"\d+", words_[k + 1].norm)):  # 1.2M
            digits += "." + decimals.group(0)
            k += 1
            base, raised = _raised(words_[k])
        if digits:
            out.append(Atom("number", digits, w.sign))
        if raised:
            out.append(Atom("number", raised, "", "power"))
        rest = re.sub(r"^\d+", "", base) if digits else base
        for run in re.findall(r"\d+", rest):  # 3x3, m2
            out.append(Atom("number", run, "", "" if digits and re.fullmatch(r"(?:x\d+)+", rest) else "script"))
        if not digits and re.search(r"\d\Z", rest) and k + 1 < len(words_) and words_[k + 1].gap == "." \
                and words_[k + 1].norm.isdecimal():  # PM2.5
            out[-1] = out[-1]._replace(text=f"{out[-1].text}.{words_[k + 1].norm}")
            k += 1
        k += 1
    return tuple(out)


def _states_same(quoted: list[Word], found: list[Word], *, first: bool = False, strict: bool = False, more: bool = False,
                 pdf: bool = False, full: bool = False) -> bool:
    """Do some words of a quote and of the manuscript, formulas included, state the same values? See same_values."""
    if pdf and any(w.norm == "cid" for w in found):  # a font without a character map: the digits are unreadable
        return True
    marks = [w for w in (*quoted, *found) if w.norm in _MARKS]
    alone = len(marks) == len(quoted) + len(found) and not any(" ; " in _math(w.raw) for w in marks)
    return same_values(_atoms(quoted, first), _atoms(found, pdf=pdf), strict=strict, minus_is_sign=strict and alone,
                       more=more, pdf=pdf, full=full)


def _with_removed(words_: list[Word], a: int, b: int) -> list[list[Word]]:
    """The words ``a`` to ``b`` as they are, and with the pairs of integers that were removed among or next to them."""
    def removed(k: int) -> list[list[Word]]:
        text = (words_[k].before if k < len(words_) else "") or (words_[k - 1].after if k else "")
        pairs = [[Word(x, x, " ") for x in re.findall(r"\d+", pair)] for pair in text.split("]")[:-1]]
        return [sum(pairs[m:n], []) for m in range(len(pairs)) for n in range(len(pairs), m, -1)]

    gaps = [removed(k) for k in range(a, b + 1)]
    if not any(gaps):
        return [words_[a:b]]
    inside = [x for k in range(a, b) for x in (gaps[k - a][0] if k > a and gaps[k - a] else []) + [words_[k]]]
    return [words_[a:b]] + [x + inside + y for x in ([], *gaps[0]) for y in ([], *(gaps[-1] if b > a else []))]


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


@lru_cache(maxsize=None)
def _length(math: str) -> int:
    """About how many words a formula prints, at most: ".05" may be printed as "0.05", which is two."""
    return len(re.findall(r"\w+|(?<!\d)\.(?=\d)", re.sub(r"\\[A-Za-z]+", " ", math))) + 2


@lru_cache(maxsize=None)
def _reach(math: str) -> int:
    """How many words of a source a formula may stand for: eight, or more when it is longer than that."""
    return max(8, _length(math) + len(re.findall(r"[=<>^_\\]", math)))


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
    removed: list[tuple[str, str]] = field(default_factory=list)  # Word.before and Word.after
    pages: list[int | None] = field(default_factory=list)
    lines: list[int | None] = field(default_factory=list)
    page_count: int = 0
    pages_with_line_numbers: set[int] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    _index: dict[str, list[int]] | None = None
    _words: list[Word] = field(default_factory=list)
    _plain_before: list[int] = field(default_factory=list)  # how many words before each one are no marks
    _letters: set[str] = field(default_factory=set)  # the runs of letters in all formulas
    _context: str = ""

    def add(self, text: str, page: int | None = None, line: int | None = None) -> None:
        for w in words(text, self._context):
            if w.norm == PLACEHOLDER:
                continue
            self.tokens.append(w.norm)
            self.display.append(w.raw)
            self.gaps.append(w.gap)
            self.symbols.append((w.relation, w.sign))
            self.removed.append((w.before, w.after))
            self.pages.append(page)
            self.lines.append(line)
        self._context = f"{self._context} {text}"[-_CONTEXT:] + " "
        self._index = None

    def words(self, a: int, b: int) -> list[Word]:
        if len(self._words) != len(self.tokens):
            self._words = [Word(self.tokens[k], self.display[k], self.gaps[k], *self.symbols[k], *self.removed[k])
                           for k in range(len(self.tokens))]
        return self._words[a:b]

    def positions(self, token: str) -> list[int]:
        if self._index is None:
            index: dict[str, list[int]] = {}
            for k, t in enumerate(self.tokens):
                index.setdefault(t, []).append(k)
            self._index = index
            self._plain_before = [0, *accumulate(t not in _MARKS for t in self.tokens)]
            self._letters = {x for k in index.get(MATH_MARK, []) for x in _letters(self.display[k])}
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


# Commands that print a symbol, or only space.
_NO_LETTERS = re.compile(r"\\(?:[^A-Za-z]|(?:times|cdot|pm|mp|div|circ|degree|left|right|quad|qquad|numrange|SIrange|qtyrange"
                         r"|[dt]?frac|nicefrac|sfrac|" + "|".join(_RELATION_COMMANDS) + r")(?![A-Za-z]))")


def _math_like(norm: str, mark: str) -> bool:
    """A quote word that the formula or macro ``mark`` may have printed."""
    if mark[:1] == "$" and norm.isascii() and norm[0].isalpha():
        letters = _letters(_NO_LETTERS.sub(" ", mark))
        if not letters:  # $12$ or $5-10$
            return norm in ("to", "and", "or", "x")
        if (m := re.match(r"([a-z]+)\d", norm)) and not any(m.group(1) in x for x in letters):
            return False  # m2 for $12\alpha$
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


def _after_point(words_: list[Word], k: int) -> bool:
    """Are the digits of this word decimals, as in 0.35 and .35?"""
    gap = words_[k].gap
    if gap == ".":
        return k == 0 or words_[k - 1].norm[-1:].isdecimal()
    return bool(re.search(r"(?<![\w.])\.\Z", gap))


def _cuts_number(words_: list[Word], formula: str = "", comma: bool = False) -> bool:
    """Would a boundary between these two words cut a decimal number, or a power of ten like one in ``formula``?

    With ``comma``, also a number such as 1,204."""
    if len(words_) < 2 or not words_[1].norm[:1].isdigit() or not words_[0].norm[-1:].isdigit():
        return False
    before, after, gap = words_[0].norm, words_[1].norm, words_[1].gap
    if gap == ".":
        return before.isdigit()
    if gap == ",":
        return comma and before.isdigit() and len(before) <= 3 and bool(re.match(r"\d{3}(?!\d)", after))
    return before == "10" and bool(_POWER_SIGN.fullmatch(gap)) and any(
        x.text == "10" and y.role == "power" for x, y in zip(read_atoms(formula), read_atoms(formula)[1:]))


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


def _split_edges(q: list[Word]) -> tuple[list[Word], list[Word], list[Word]]:
    """The PLACEHOLDERs that begin the quote ``q``, the words between, and the PLACEHOLDERs that end it."""
    plain = [k for k, w in enumerate(q) if w.norm != PLACEHOLDER]
    return (q[:plain[0]], q[plain[0]:plain[-1] + 1], q[plain[-1] + 1:]) if plain else (q, [], [])


def _cites_others(stream: Stream, a: int, b: int, keys: set[str]) -> bool:
    """Do other ``keys`` stand right after the words ``a`` to ``b`` or, if there are none, before them, formulas aside?"""
    for k, step in ((b, 1), (a - 1, -1)) if a == b else ((b, 1),):
        while 0 <= k < len(stream.tokens) and stream.tokens[k] in _MARKS:
            if _cited(stream.display[k]) not in (set(), keys):
                return True
            k += step
    return False


def _count_numbers(words_: list[Word]) -> int:
    return sum(x.kind == "number" and x.role != "script" for x in _atoms(words_))


def _shape(words_: list[Word], least: int = 3) -> list[str]:
    """The words of at ``least`` so many letters, and "0" for one or more numbers."""
    out: list[str] = []
    for w in words_:
        states_number = w.norm[0].isdecimal() or w.norm in (PLACEHOLDER, MATH_MARK) and _holds(w, "number")
        if (w.before or states_number) and out[-1:] != ["0"]:
            out.append("0")
        if states_number:
            continue
        if w.norm not in _MARKS and len(w.norm) >= least:
            out.append(w.norm)
    return out


def _hides_number(stream: Stream, quoted: list[Word], k: int, step: int = 1) -> bool:
    """Would a macro or citation that prints all the ``quoted`` words hide a number next to it?

    It stands before the word ``k`` of the source, or after it if ``step`` is -1. In "CNN 12 models"
    for "\\cnn{} 15 models", the macro does not print the 12."""
    reach = 4 * len(quoted)
    source = _shape(stream.words(*((k, min(k + reach, len(stream.tokens))) if step > 0 else (max(k - reach, 0), k))))
    for n in range(len(quoted)):
        rest = _shape(quoted[n:] if step > 0 else quoted[:len(quoted) - n])[::step]
        while rest and rest[-1] != "0":
            rest.pop()
        if rest and rest == source[::step][:len(rest)]:
            return True
    return False


def _pair_beside(stream: Stream, pairs: str, k: int) -> bool:
    """Is the word ``k`` of the source a formula with another interval than the ``pairs`` taken out of the quote there?"""
    if stream.kind == "pdf" or not pairs or not 0 <= k < len(stream.tokens) or stream.tokens[k] != MATH_MARK:
        return False
    shown = _math(stream.display[k]).strip()
    return bool(_INTEGER_PAIR.fullmatch(shown)) and re.findall(r"\d+", shown) not in [
        re.findall(r"\d+", x) for x in pairs.split("]")]


def _begins_before(stream: Stream, q: list[Word], k: int) -> bool:
    """Does a passage that differs from the quote ``q`` in numbers begin before the macro, symbol or citation ``k``?

    In "12 CNN models" for "15 \\cnn{} models", the macro does not print the 12."""
    mark = stream.words(k, k + 1)[0]
    if mark.norm not in (REF_MARK, MATH_MARK) or _count_numbers([mark]):
        return False
    source = _shape(stream.words(max(k - 40, 0), k), 2)
    starts = (_shape(q[:n], 2) for n in range(1, min(len(q), 20) + 1))
    return any("0" in x and x == source[-len(x):] for x in starts)


def _span_agrees(stream: Stream, ph: Word, a: int, b: int, full: bool = False, step: int = 1) -> bool:
    """May the PLACEHOLDER ``ph`` of a quote stand for the words ``a`` to ``b``?

    ``step`` is -1 if the quote begins with it."""
    toks, disp, pdf = stream.tokens, stream.display, stream.kind == "pdf"
    if a == b and _holds(ph, "relation"):
        return False
    span = stream.words(a, b)
    digits = any(c.isdigit() for w in span if w.norm not in _MARKS for c in w.norm)
    intervals = bool(NUM_CITE.search(ph.raw))
    if intervals and not digits and b < len(toks) and toks[b].isdigit() and stream.gaps[b].endswith("[") \
            and not stream.removed[b][0]:
        return False  # an interval stands right after these words
    if not pdf and (keys := _cited(ph.raw)):
        cited = set().union(*(_cited(w.raw) for w in span if w.norm == REF_MARK))
        if cited and cited != keys:
            return False
        if not cited and _cites_others(stream, a, b, keys):
            return False
        if not cited and not _math(ph.raw).strip() and not all(
                _ref_like(w.norm, w.raw, f"[cite:{','.join(keys)}]") for w in span if w.norm not in _MARKS):
            return False
    spans = [span]
    if intervals:
        near = max(a - 1, 0)
        spans = _with_removed(stream.words(near, min(b + 1, len(toks))), a - near, b - near)
    if not pdf and not _holds(ph, "unknown"):
        # A macro of unknown meaning only prints numbers that the words next to it lack.
        known, *others = ([w for w in x if w.norm != MATH_MARK or not _holds(w, "unknown")] for x in spans)
        if len(known) < len(span) and (others or _count_numbers(known) >= _count_numbers([ph])
                                       or _hides_number(stream, [ph], b if step > 0 else a, step)):
            spans = [known, *others]
    more = digits and not pdf and REF_MARK not in toks[a:b] and "[" in {p[:1] for p in ph.raw.split(_MARK_END)}
    if pdf:
        return any(_states_same([ph], x, pdf=True, full=full) for x in spans)
    if any(_states_same([ph], x, strict=True, more=more) for x in spans):
        return True
    # The words may lack the scripts of the formula, if no others stand next to them: $5\,m^3$ for 5 m$^2$.
    letters = _letters(ph.raw)
    for k, way in ((a - 1, -1), (b, 1)):
        while 0 <= k < len(toks) and (toks[k] in letters or toks[k] == MATH_MARK and not _holds(
                stream.words(k, k + 1)[0], "number")):
            k += way
        if 0 <= k < len(toks) and any(x.role == "script" for x in _atoms(stream.words(k, k + 1))):
            return False
    return digits and any(_states_same([ph], x, more=more) for x in spans)


def _printed_nearby(stream: Stream, ph: Word, k: int) -> bool:
    """Has the PDF reader put the formula ``ph``, which belongs before the word ``k``, a line or two away?

    It does so with formulas whose symbols come from a font with other measures."""
    numbers = [x.text.split(".")[0] for x in _formula_atoms(ph.raw, ph.sign) if x.kind == "number"]
    if not numbers or _cited(ph.raw):
        return False
    for i in range(max(k - 40, 0), min(k + 40, len(stream.tokens))):
        if stream.pages[i] == stream.pages[k] and numbers[0] in re.findall(r"\d+", stream.tokens[i]):
            for b in range(i + 1, min(i + _length(_math(ph.raw)), len(stream.tokens)) + 1):
                if _states_same([ph], stream.words(i, b), pdf=True):
                    return True
    return False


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
        cut = b if step > 0 else a
        if t and 0 < cut < n and _cuts_number(stream.words(cut - 1, cut + 1), _math(shown), comma=True):
            continue
        if _span_agrees(stream, ph, a, b, full, step):
            return None
        if span == (pos, pos) and t and (toks[b - 1 if step > 0 else a] in _MARKS or (
                t > 1 and any(c.isdigit() for w in toks[a:b] for c in w))):
            span = (a, b)
    if stream.kind == "pdf" and not any(c.isdigit() for w in toks[min(pos, pos + step * reach):max(pos, pos + step * reach)]
                                        for c in w) and _printed_nearby(stream, ph, min(pos, n - 1)):
        return None
    return _mismatch([ph], stream.words(*span)), span[1] - span[0]


def _part_of_number(stream: Stream, quoted: list[Word], pos: int) -> tuple[Mismatch, int] | None:
    """The mismatch when a quote without a formula begins or ends at ``pos``, inside a number of the source."""
    if stream.kind == "pdf" or not 0 < pos < len(stream.tokens):
        return None
    cut = stream.words(pos - 1, pos + 1)
    return (_mismatch(quoted, cut), 1) if _cuts_number(cut, comma=True) else None


def _same_number(quoted: list[Word], found: list[Word], first: bool) -> tuple[list[Word], list[Word]]:
    """The words at the start of a quote and of the manuscript that are the same number, or none."""
    a, b = _number_at(quoted, first), _number_at(found)
    return (quoted[:a.words], found[:b.words]) if a and b and a[:2] == b[:2] else ([], [])


def _compounds(words_: list[Word]) -> dict[str, int]:
    """Words such as "m2" and "h2o" that begin here, and how many of ``words_`` each takes.

    They may be written m\u00b2, m^2, m$^2$ or H$_2$O."""
    out: dict[str, int] = {}
    if not words_ or words_[0].norm in _MARKS or not words_[0].norm[0].isalpha():
        return out
    text = words_[0].norm
    for n, w in enumerate(words_[1:_NUMBER_WORDS], 2):
        before = words_[n - 2].norm
        if w.norm in _MARKS:
            script = _SCRIPT.fullmatch(_math(w.raw).strip()) if w.norm != REF_MARK else None
            if not script or w.gap.strip():
                break
            text += re.sub("[\u2212\u2013]", "-", "".join(script.groups()))
        elif w.norm.isdecimal() and _POWER_SIGN.fullmatch(w.gap):
            text += ("-" if re.search("[\u2212\u2013\u207b-]", w.gap) else "") + w.norm
        elif w.norm.isdecimal() and w.gap == "." and before[-1:].isdecimal():  # PM2.5
            text += "." + w.norm
        elif before in _MARKS and w.norm.isalnum() and not w.gap.strip():
            text += w.norm
        else:
            break
        out[text] = n
    if re.search(r"\d", words_[0].norm):
        out[words_[0].norm] = 1
    return out


def _spaced_unit(quoted: list[Word], found: list[Word]) -> list[tuple[int, int]]:
    """How many words are the same number with its unit, when one side is "5mg" and the other "5 mg"."""
    a, b = quoted[0].norm, found[0].norm
    if len(found) > 1 and re.fullmatch(r"\d+[a-z]+", a) and a == b + found[1].norm and not found[1].gap.strip():
        return [(1, 2)]
    if len(quoted) > 1 and re.fullmatch(r"\d+[a-z]+", b) and b == a + quoted[1].norm and not quoted[1].gap.strip():
        return [(2, 1)]
    return []


def _may_print(mark: Word, q: list[Word], a: int, b: int) -> bool:
    """May a formula of the source stand for the words ``a`` to ``b`` of the quote ``q``?

    Both state a comparison, or neither. One before the first word may stand outside the formula,
    and an unknown macro may print one."""
    printed, compares = q[a:b], _holds(mark, "relation")
    between = ("to", "and", "or")
    if printed and mark.raw[:1] == "$" and (
            printed[-1].norm in between or printed[0].norm in between and not mark.sign):  # "to 7" for "$5$--$7$"
        return False
    if not printed and compares:
        return False
    if any(w.relation for w in printed[1:]) and not compares and not _holds(mark, "unknown"):
        return False
    return any(_states_same(x, [mark], first=a == 0) for x in _with_removed(q, a, b))


def _joint_formulas(quoted: list[Word], found: list[Word], exact: bool) -> list[tuple[int, int, bool]]:
    """How many of the ``found`` and the ``quoted`` words, formulas among both, may state the same values.

    They may be divided into formulas and text in other places: "$R^2$ = 0.91" for "$R^2 = 0.91$".
    Without ``exact``, also how many state as many numbers, but not the same; for these the last item is False."""
    def parts(words_: list[Word], mark: str, others: list[Word]) -> list[int]:
        letters: set[str] = set().union(*(_letters(w.raw) for w in others if w.norm in _MARKS))
        out, formulas = [], 0
        for n, w in enumerate(words_, 1):
            if w.norm == mark:
                if not _math(w.raw).strip() or _cited(w.raw) or n > 1 and mark == MATH_MARK and _holds(w, "unknown"):
                    break
                if mark == MATH_MARK and _holds(w, "unknown"):
                    return [1]
                formulas += 1
            elif w.norm in _MARKS or not (w.norm.isdecimal() or w.norm in letters or not w.norm.isascii()):
                break
            if formulas and not _cuts_number(words_[n - 1:n + 1], comma=True):
                out.append(n)
        return out

    def holds(part: list[Word], kind: str) -> bool:
        return any(_holds(w, kind) for w in part if w.norm in _MARKS)

    out = []
    for t in parts(quoted, PLACEHOLDER, found):
        a = quoted[:t]
        alone = t == 1 and not any(w.before for w in quoted[:2])
        for n in parts(found, MATH_MARK, quoted) if not alone else []:
            b = found[:n]
            if (any(w.relation for w in a[1:]) or holds(a, "relation")) and not (
                    any(w.relation for w in b) or holds(b, "relation") or holds(b, "unknown")):
                continue
            strict = not any(w.norm.isdecimal() for w in a + b)
            if any(_states_same(x, y, strict=strict) for x in _with_removed(quoted, 0, t) for y in _with_removed(found, 0, n)):
                out.append((n, t, True))
            elif not exact and _count_numbers(a) == _count_numbers(b) > 0:
                out.append((n, t, False))
    return out


@lru_cache(maxsize=None)
def _letters(formula: str) -> set[str]:
    """The runs of letters in a formula."""
    return set(re.findall(r"[a-z]+", fold(formula)))


#: From a manuscript word and a quote word to the next ones, over words that differ by the mismatch, if any.
_Step = tuple[int, int, "Mismatch | None"]


def _literal_words(stream: Stream, q: list[Word]) -> Iterator[tuple[int, list[int]]]:
    """The words of ``q`` that a LaTeX source must have literally: of five letters or more, and printed by no formula.

    Each as its place in ``q`` and the places where the source has it."""
    for j, (w, after) in enumerate(zip(q, [*q[1:], None])):
        if w.norm.isascii() and w.norm.isalpha() and len(w.norm) > 4 and w.raw[0].islower() and w.norm not in _REF_WORDS \
                and (after is None or after.norm != PLACEHOLDER and after.gap[:1].isspace()):
            places = stream.positions(w.norm)
            if w.norm not in stream._letters:
                yield j, places


def _reaches(q: list[Word]) -> list[int]:
    """How many words of the source the words of ``q`` before each one may take together."""
    return [0, *accumulate(_reach(_math(w.raw)) if w.norm == PLACEHOLDER else _NUMBER_WORDS for w in q)]


@dataclass
class _Known:
    """What the searches for one quote from different starts have in common."""

    # For each word of the quote, the next literal word: how far it is at most, and where the source has it.
    ahead: list[tuple[int, list[int]] | None] = field(default_factory=list)

    failed: set[tuple[int, int, bool]] = field(default_factory=set)  # from here, no match
    steps: dict[tuple[int, int], list[_Step]] = field(default_factory=dict)


def _enough_digits(ph: Word, words_: list[Word]) -> int:
    """The number of ``words_`` after which they have more digits than the formula ``ph`` may be written with."""
    atoms = _formula_atoms(ph.raw, ph.sign)
    if "[" in {p[:1] for p in ph.raw.split(_MARK_END)} or any(x.kind == "unknown" for x in atoms):
        return len(words_)
    # ".05" may be written "0.05", and "1e-4" as a power of 10.
    most = sum(c.isdigit() for c in ph.raw) + 3 * len(atoms) + 2
    for n, w in enumerate(words_):
        most -= sum(c.isdigit() for c in w.raw)
        if most < 0:
            return n
    return len(words_)


def _lacks_numbers(ph: Word, words_: list[Word]) -> list[bool]:
    """For each count of ``words_``: do they lack the digits of a number in ``ph`` that they cannot write otherwise?

    This is quick to tell, and true of most places where a formula is tried."""
    atoms = _formula_atoms(ph.raw, ph.sign)
    if any(x.kind == "unknown" for x in atoms):
        return [False] * (len(words_) + 1)
    needed = {x.text.replace(".", "").lstrip("0") for x in atoms
              if x.kind == "number" and x.role in ("", "part") and x.text != "10"}
    out, digits = [], ""
    for w in words_:
        digits += re.sub(r"\D", "", w.before)
        out.append(not all(x in digits for x in needed))
        if w.norm == MATH_MARK and _holds(w, "unknown"):
            needed = set()
        digits += re.sub(r"\D", "", w.raw if w.norm in _MARKS else w.norm)
    digits += re.sub(r"\D", "", words_[-1].after) if words_ else ""
    return [*out, not all(x in digits for x in needed)]


def _steps(stream: Stream, q: list[Word], i: int, j: int, full: bool, exact: bool) -> list[_Step]:
    """The ways in which a formula, a citation or a number may match at manuscript word ``i``, quote word ``j``.

    The last one should be tried first. With ``exact``, those that are no match are left out."""
    toks, n_m = stream.tokens, len(stream.tokens)
    out: list[_Step] = []
    word = q[j]
    mark = stream.words(i, i + 1)[0] if i < n_m and toks[i] in _MARKS else None
    if word.norm == PLACEHOLDER:
        formula = _math(word.raw)
        longest = min(_reach(formula), n_m - i)
        if stream.kind == "tex":
            longest = _enough_digits(word, stream.words(i, i + longest))
            lacks = _lacks_numbers(word, stream.words(i, min(i + longest + 1, n_m)))
        else:
            lacks = [False] * (longest + 1)
        for t in range(longest, -1, -1):
            if lacks[t] and exact:
                continue
            if t and i + t < n_m and _cuts_number(stream.words(i + t - 1, i + t + 1), formula):
                continue
            agrees = word.raw == _MARK_DISPLAY[PLACEHOLDER] or not lacks[t] and _span_agrees(stream, word, i, i + t, full)
            if not agrees and not t and stream.kind == "pdf" and 0 < j < len(q) - 1 and q[j - 1].norm != PLACEHOLDER \
                    and i < n_m and q[j + 1].norm == toks[i]:
                agrees = _printed_nearby(stream, word, i)
            if agrees or not exact:
                out.append((i + t, j + 1, None if agrees else _mismatch([word], stream.words(i, i + t))))
        if mark and mark.norm == MATH_MARK and _may_print(mark, q, j, j):
            out.append((i + 1, j, None))
    elif mark:
        shown = mark.raw
        most, reach = 0, _reach(_math(shown))
        while most < reach and j + most < len(q) and q[j + most].norm != PLACEHOLDER:
            norm, raw, _, relation = q[j + most][:4]
            if not (_math_like(norm, shown) if mark.norm == MATH_MARK else not relation and _ref_like(norm, raw, shown)):
                break
            most += 1
        # A match does not begin with a mark that stands for nothing, and a symbol with a number does not.
        least = 0 if j and (_math(shown).lstrip()[:1] in ("^", "_")
                            or word.before or not _holds(mark, "number")) else 1
        compared = mark.norm == MATH_MARK and not _holds(mark, "unknown")
        for t in range(most, least - 1, -1):
            if t and _cuts_number(q[j + t - 1:j + t + 1]):
                continue
            if not compared and _hides_number(stream, q[j:j + t], i + 1):
                continue
            agrees = mark.norm == REF_MARK or shown == _MARK_DISPLAY[MATH_MARK] or _may_print(mark, q, j, j + t)
            if agrees or not exact:
                out.append((i + 1, j + t, None if agrees else _mismatch(q[j:j + t], [mark])))
    elif word.norm[0].isdecimal() and toks[i][0].isdecimal():
        quoted, found = _same_number(q[j:j + _NUMBER_WORDS], stream.words(i, min(i + _NUMBER_WORDS, n_m)), j == 0)
        if [w.norm for w in quoted] != [w.norm for w in found]:
            agrees = _states_same(quoted, found, first=j == 0, pdf=stream.kind == "pdf", full=full)
            out.append((i + len(found), j + len(quoted), None if agrees else _mismatch(quoted, found)))
        out += [(i + b, j + a, None) for a, b in _spaced_unit(q[j:j + 2], stream.words(i, min(i + 2, n_m)))]
    elif word.norm[0].isalpha():
        quoted, found = _compounds(q[j:j + _NUMBER_WORDS]), _compounds(stream.words(i, min(i + _NUMBER_WORDS, n_m)))
        out += [(i + found[text], j + quoted[text], None) for text in quoted.keys() & found.keys()
                if quoted[text] > 1 or found[text] > 1]
    if stream.kind == "tex" and i < n_m:
        quoted, found = q[j:j + 8], stream.words(i, min(i + 8, n_m))
        most_quoted, most_found = (_reach(" ".join(_math(w.raw) for w in x if w.norm in _MARKS)) for x in (found, quoted))
        quoted, found = q[j:j + most_quoted], stream.words(i, min(i + most_found, n_m))
        out += [(i + b, j + a, None if same else _mismatch(quoted[:a], found[:b]))
                for b, a, same in _joint_formulas(quoted, found, exact)
                if not (mark and _holds(mark, "unknown") and _hides_number(stream, q[j:j + a], i + b))]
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
    if stream.kind == "tex" and not known.ahead:
        reaches = _reaches(q)
        for k, places in _literal_words(stream, q):
            known.ahead += [(reaches[k] - reaches[j], places) for j in range(len(known.ahead), k + 1)]
        known.ahead += [None] * (len(q) - len(known.ahead))
    plain_before = stream._plain_before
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
        if (i, j, skipped) in seen or (i, j, skipped) in known.failed:
            continue
        seen.add((i, j, skipped))
        if j == n_q:
            return Hit(start, i, bad)
        if known.ahead and (ahead := known.ahead[j]):
            reach, places = ahead
            k = bisect_left(places, i)
            if k == len(places) or plain_before[places[k]] - plain_before[i] > reach:
                continue
        qn = q[j].norm
        if i >= n_m and qn != PLACEHOLDER:
            continue
        m = toks[i] if i < n_m else ""
        if qn == PLACEHOLDER or m in _MARKS or qn[0] == m[0] or qn[0].isdecimal() and m[0].isdecimal():
            if (i, j) not in known.steps:
                known.steps[i, j] = _steps(stream, q, i, j, full, exact)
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
            around = stream.words(max(i - 1, 0), i + 1)
            if not pdf and qn.isdecimal() and _after_point(q, j) != _after_point(around, len(around) - 1):
                more = _mismatch(q[max(j - 1, 0):j + 1], around)
            elif (q[j].relation, q[j].sign) != stream.symbols[i]:
                quoted, found = _number(q[j:j + 4]), _number(stream.words(i, min(i + 4, n_m)))
                # The decimals decide whether it is zero, which has no sign.
                size = 2 if len(quoted) > 1 and len(found) > 1 and quoted[1].gap == found[1].gap == "." else 1
                if not _states_same(quoted[:size], found[:size], pdf=pdf, full=full):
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
    known.failed |= seen
    return None


def _match_with_edges(stream: Stream, lead: list[Word], core: list[Word], trail: list[Word], start: int,
                      full: bool, known: tuple[_Known, ...]) -> Hit | None:
    """A match in which a formula of the source covers both a formula at an edge of the quote and the words by it."""
    at_mark = stream.tokens[start] == MATH_MARK
    for (before, after), shared in zip((([], trail), (lead, []), (lead, trail)), known):
        if not before and not after or at_mark != bool(before):
            continue
        # The formulas at the start of the quote may begin with words in the source: "$5\,m^2$, $n$" for "5 m$^2, n$".
        first = max(start - sum(_length(_math(w.raw)) for w in before), 0)
        inside = {x for w in before for x in re.findall(r"\d+|[^\W\d_]+", fold(w.raw))}
        hits = (_match_from(stream, before + core + after, k, True, full, shared) for k in range(start, first - 1, -1)
                if k == start or stream.tokens[k] in inside)
        hit = next((h for h in hits if h and h.end > start), None)
        if hit is None:
            continue
        if not before and lead and _edge_mismatch(stream, _joined(lead), start, -1, full):
            continue
        if not after and trail and _edge_mismatch(stream, _joined(trail), hit.end, 1, full):
            continue
        return hit
    return None


def _near_rare_words(stream: Stream, q: list[Word], starts: set[int]) -> set[int]:
    """The ``starts`` from which the quote ``q`` can reach the rarest of its literal words."""
    before, reaches = stream._plain_before, _reaches(q)
    literal = [(reaches[j], places) for j, places in _literal_words(stream, q)]
    for reach, places in sorted(literal, key=lambda x: len(x[1]) * (x[0] + 1))[:3]:
        near: set[int] = set()
        for p in places:
            near.update(range(bisect_left(before, before[p] - reach), p + 1))
        starts = starts & near
    return starts


def _find(stream: Stream, qwords: list[Word] | list[str], exact: bool, full: bool = False) -> list[Hit]:
    q = [w if isinstance(w, Word) else Word(w, _MARK_DISPLAY.get(w, w)) for w in qwords]
    q = [w for w in q if w.norm not in (REF_MARK, MATH_MARK)]
    lead, core, trail = _split_edges(q)
    if not core:
        return []
    first = core[0][0]
    starts = set(stream.positions(first)) | set(stream.positions(REF_MARK)) | set(stream.positions(MATH_MARK))
    if stream.kind == "pdf":
        starts |= {k for k, t in enumerate(stream.tokens) if len(t) > len(first) and t.startswith(first)}
    # The manuscript may write a number or "m2" differently.
    if _number_at(core[:_NUMBER_WORDS], first=True) or first[0].isdecimal():
        starts |= {k for k, t in enumerate(stream.tokens) if t[0].isdecimal()}
    elif _compounds(core[:_NUMBER_WORDS]) or trail:
        letters = re.match(r"[^\W\d_]*", first).group(0)
        starts |= {k for k, t in enumerate(stream.tokens) if re.fullmatch(re.escape(letters) + r"(\d\w*)?", t)}
    if stream.kind == "tex":
        starts = _near_rare_words(stream, core, starts)
    hits: list[Hit] = []
    known, with_edges = _Known(), (_Known(), _Known(), _Known())
    joint = exact and bool(lead or trail)
    for a in sorted(starts):
        if hits and a < hits[-1].end:
            continue
        hit = _match_from(stream, core, a, exact, full, known)
        if hit is None or hit.end <= a:
            if joint and (hit := _match_with_edges(stream, lead, core, trail, a, full, with_edges)) \
                    and not _begins_before(stream, q, hit.start):
                hits.append(hit)
            continue
        before = _edge_mismatch(stream, _joined(lead), a, -1, full) if lead else _part_of_number(stream, core[:1], a)
        after = _edge_mismatch(stream, _joined(trail), hit.end, 1, full) if trail else _part_of_number(stream, core[-1:], hit.end)
        if exact and (before or after):
            if joint and (hit := _match_with_edges(stream, lead, core, trail, a, full, with_edges)) \
                    and not _begins_before(stream, q, hit.start):
                hits.append(hit)
            continue
        if _pair_beside(stream, core[0].before, a - 1) or _pair_beside(stream, core[-1].after, hit.end):
            continue
        # A number in the formulas that begin the quote is the one before the match.
        before_it = core[0].before or any(_holds(w, "number") for w in lead)
        if not before_it and _begins_before(stream, core, hit.start):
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
