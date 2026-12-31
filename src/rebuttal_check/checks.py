"""Check each item of a response letter against the revised manuscript."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .letter import Item, Quote, Ref
from .manuscript import Manuscript
from .textnorm import (PLACEHOLDER, Fuzzy, Hit, Mismatch, Stream, find_closest, find_exact, find_other_values,
                       word_diff, words)

OK = "ok"
MISSING = "missing"
WORDING = "wording differs"
OLD_PRESENT = "old text still present"
WRONG_PAGE = "wrong page"
NO_RESPONSE = "no response"
NOT_CHECKABLE = "not checkable"

#: Worst first. Everything before NOT_CHECKABLE makes the run fail.
STATUSES = [NO_RESPONSE, MISSING, OLD_PRESENT, WRONG_PAGE, WORDING, NOT_CHECKABLE, OK]
FAILING = {NO_RESPONSE, MISSING, OLD_PRESENT, WRONG_PAGE, WORDING}
CODES = {OK: "ok", MISSING: "missing", WORDING: "wording_differs", OLD_PRESENT: "old_text_present",
         WRONG_PAGE: "wrong_page", NO_RESPONSE: "no_response", NOT_CHECKABLE: "not_checkable"}

_EMPTY_RESPONSES = {"todo", "tbd", "tba", "xxx", "to do", "to be done", "to be added", "response",
                    "reply", "answer", "pending", "n a", "na", "none"}


@dataclass
class Settings:
    #: A passage at least this similar (0-1) counts as "wording differs" rather than "missing".
    similarity: float = 0.8
    #: Quotes with fewer words are too short to locate reliably and are not checked.
    min_words: int = 4
    #: PDF page = page cited in the letter + page_offset.
    page_offset: int = 0
    #: A line reference may be off by this many lines.
    line_tolerance: int = 1


@dataclass
class Finding:
    status: str
    message: str
    quote: int | None = None  # index into item.quotes
    closest: str | None = None
    similarity: float | None = None
    differences: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)
    lines: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = {"status": CODES[self.status], "message": self.message}
        if self.quote is not None:
            d["quote"] = self.quote
        if self.closest is not None:
            d["closest"] = self.closest
        if self.similarity is not None:
            d["similarity"] = round(self.similarity, 3)
        if self.differences:
            d["differences"] = self.differences
        if self.pages:
            d["pages"] = self.pages
        if self.lines:
            d["lines"] = self.lines
        return d


@dataclass
class ItemResult:
    item: Item
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    checked: bool = False  # True when at least one quoted passage was checked

    @property
    def status(self) -> str:
        failing = [f.status for f in self.findings if f.status in FAILING]
        if failing:
            return min(failing, key=STATUSES.index)
        return OK if self.checked else NOT_CHECKABLE

    def to_dict(self) -> dict:
        d = self.item.to_dict()
        d["status"] = CODES[self.status]
        d["findings"] = [f.to_dict() for f in self.findings]
        d["notes"] = self.notes
        return d


def _preview(text: str, n: int = 12) -> str:
    w = text.split()
    return " ".join(w[:n]) + (" ..." if len(w) > n else "")


def _fmt_pages(pages: list[int]) -> str:
    if not pages:
        return "?"
    if len(pages) == 1:
        return f"p. {pages[0]}"
    return f"pp. {pages[0]}-{pages[-1]}"


def _fmt_lines(lines: list[int]) -> str:
    if len(lines) == 1:
        return f"line {lines[0]}"
    return f"lines {lines[0]}-{lines[-1]}"


def _ranges(refs: list[Ref], kind: str, offset: int = 0) -> list[tuple[int, int]]:
    out = []
    for r in refs:
        if r.kind == kind:
            rng = r.as_range()
            if rng:
                out.append((rng[0] + offset, rng[1] + offset))
    return out


def _overlaps(found: list[int], ranges: list[tuple[int, int]], tol: int = 0) -> bool:
    if not found:
        return False
    lo, hi = min(found), max(found)
    return any(a - tol <= hi and lo <= b + tol for a, b in ranges)


def _qwords(q: Quote) -> list[tuple[str, str]]:
    return words(q.match_text)


def _qtokens(q: Quote) -> list[str]:
    return [t for t, _ in words(q.match_text)]


def _qdisplay(q: Quote) -> list[str]:
    return [d for _, d in words(q.match_text)]


def _as_written(mismatch: Mismatch, text: str) -> str:
    """The mismatch with the quoted words as they stand in ``text``: "0.91", not "0 91"."""
    if len(mismatch.quoted) > 1:
        m = re.search(r"[^\w\s]?\s?".join(re.escape(w) for w in mismatch.quoted), text)
        if m:
            return str(Mismatch((m.group(0),), mismatch.found))
    return str(mismatch)


def _pick(stream: Stream, hits: list[tuple[int, int]], pages: list[tuple[int, int]],
          lines: list[tuple[int, int]], tol: int) -> tuple[int, int]:
    """Of several occurrences, the one that agrees with the cited page and lines, else the nearest."""
    def key(hit: tuple[int, int]):
        a, b = hit
        pg, ln = stream.pages_of(a, b), stream.lines_of(a, b)
        page_ok = not pages or _overlaps(pg, pages)
        line_ok = not lines or _overlaps(ln, lines, tol)
        dist = 0
        if pages and pg:
            dist += 10000 * min(abs(p - x) for p in pg for r in pages for x in r)
        if lines and ln:
            dist += min(abs(n - x) for n in ln for r in lines for x in r)
        return (not (page_ok and line_ok), not page_ok, dist, a)

    return min(hits, key=key)


def _locate(stream: Stream, qw: list[tuple[str, str]], settings: Settings,
            pages: list[tuple[int, int]], lines: list[tuple[int, int]] | None = None):
    """Where the quote is in ``stream``: (start, end, similarity) or None."""
    hits = find_exact(stream, qw)
    if hits:
        a, b = _pick(stream, hits, pages, lines or [], settings.line_tolerance)
        return a, b, 1.0
    others = [(h.start, h.end) for h in find_other_values(stream, qw)]
    if others:
        a, b = _pick(stream, others, pages, lines or [], settings.line_tolerance)
        return a, b, 1.0
    qt = [t for t, _ in qw]
    fz = find_closest(stream, qt)
    if fz and fz.score >= settings.similarity:
        return fz.start, fz.end, fz.score
    return None


def check_items(items: list[Item], revised: Manuscript, original: Manuscript | None = None,
                settings: Settings | None = None) -> list[ItemResult]:
    settings = settings or Settings()
    return [_check_item(it, revised, original, settings) for it in items]


def _check_item(item: Item, revised: Manuscript, original: Manuscript | None, settings: Settings) -> ItemResult:
    res = ItemResult(item)
    # Every comment needs an answer.
    if item.response is None:
        res.findings.append(Finding(NOT_CHECKABLE, "could not tell the comment from the response; "
                                    "start the response with \"Response:\" or use a reply environment"))
    else:
        text = " ".join(t for t, _ in words(item.response) if t != PLACEHOLDER)
        if item.no_response_label:
            res.findings.append(Finding(NO_RESPONSE, "the comment has no response (no \"Response:\" label "
                                        "or reply environment before the next comment)"))
        elif not text or text in _EMPTY_RESPONSES:
            res.findings.append(Finding(NO_RESPONSE, "the comment has no response"))
    if not item.quotes and not any(f.status == NO_RESPONSE for f in res.findings):
        if item.response:
            res.notes.append("no quoted text in the response, so no change could be checked")
    if any(r.kind == "section" for r in item.refs):
        secs = ", ".join(r.text for r in item.refs if r.kind == "section")
        res.notes.append(f"section references are not checked ({secs})")

    new_spans: dict[str, list[tuple[int, int]]] = {"tex": [], "pdf": []}
    for i, q in enumerate(item.quotes):
        if q.role != "new":
            continue
        _check_new(i, q, item, res, revised, original, settings, new_spans)
    for i, q in enumerate(item.quotes):
        if q.role != "old":
            continue
        _check_old(i, q, res, revised, original, settings, new_spans)
    return res


def _check_new(i: int, q: Quote, item: Item, res: ItemResult, revised: Manuscript,
               original: Manuscript | None, settings: Settings, new_spans: dict[str, list[tuple[int, int]]]) -> None:
    qw = _qwords(q)
    qt = [t for t, _ in qw]
    nwords = sum(1 for t in qt if t != PLACEHOLDER)
    pv = _preview(q.text)
    if nwords < settings.min_words:
        res.findings.append(Finding(NOT_CHECKABLE, f'new text "{pv}" is too short to locate reliably '
                                    f"({nwords} word(s); minimum {settings.min_words})", i))
        return
    stream = revised.text
    if stream is None:
        return
    res.checked = True
    refs = q.refs or item.refs
    pages = _ranges(refs, "page", settings.page_offset)
    lines = _ranges(refs, "line")
    hits = find_exact(stream, qw)
    pdf = revised.pdf
    pdf_hits = find_exact(pdf, qw) if pdf is not None and pdf is not stream else []
    if hits:
        new_spans[stream.kind].extend(hits)
        new_spans["pdf"].extend(pdf_hits)
        finding = Finding(OK, f'new text found: "{pv}"', i)
    elif pdf_hits:
        # Not word for word in the source (e.g. a reference printed differently), but in the PDF.
        new_spans["pdf"].extend(pdf_hits)
        finding = Finding(OK, f'new text found in the PDF: "{pv}"', i)
    elif others := find_other_values(stream, qw):
        spans = [(h.start, h.end) for h in others]
        new_spans[stream.kind].extend(spans)
        hits = spans
        a, b = _pick(stream, spans, pages, lines, settings.line_tolerance)
        hit: Hit = others[spans.index((a, b))]
        finding = Finding(WORDING, f'new text "{pv}" is in the manuscript with a different number or citation', i,
                          closest=stream.snippet(*hit.shown),
                          differences=[_as_written(m, q.text) for m in hit.mismatches])
    else:
        fz: Fuzzy | None = find_closest(stream, qt)
        if fz and fz.score >= settings.similarity:
            new_spans[stream.kind].append((fz.start, fz.end))
            finding = Finding(WORDING, f'new text "{pv}" is not in the manuscript word for word '
                              f"(similarity {fz.score:.2f})", i, closest=stream.snippet(fz.start, fz.end),
                              similarity=fz.score,
                              differences=word_diff(_qdisplay(q), qt, stream, fz.start, fz.end))
        else:
            finding = Finding(MISSING, f'new text not found: "{pv}"', i)
            if fz and fz.score >= 0.5:
                finding.closest = stream.snippet(fz.start, fz.end)
                finding.similarity = fz.score
            res.findings.append(finding)
            return
    if stream.kind == "pdf":
        a, b = _pick(stream, hits, pages, lines, settings.line_tolerance) if hits else new_spans["pdf"][-1]
        finding.pages = stream.pages_of(a, b)
        finding.lines = stream.lines_of(a, b)
    res.findings.append(finding)

    if original is not None and original.text is not None and find_exact(original.text, qw):
        res.notes.append(f'new text "{_preview(q.text, 6)}" was already in the original manuscript')

    # Page and line references.
    if not pages and not lines:
        return
    if pdf is None:
        res.notes.append("page and line references not checked: no PDF of the revised manuscript given")
        return
    located = _locate(pdf, qw, settings, pages, lines)
    if located is None:
        res.notes.append(f'new text "{_preview(q.text, 6)}" was not found in the PDF, so its page was not '
                         "checked (is the PDF up to date?)")
        return
    a, b, _score = located
    found_pages = pdf.pages_of(a, b)
    found_lines = pdf.lines_of(a, b)
    finding.pages, finding.lines = found_pages, found_lines
    cited = ", ".join(r.text for r in refs if r.kind in ("page", "line"))
    if pages and not _overlaps(found_pages, pages):
        res.findings.append(Finding(WRONG_PAGE, f"cited {cited}, but the new text is on "
                                    f"{_fmt_pages(found_pages)}", i, pages=found_pages, lines=found_lines))
        return
    if lines:
        numbered = [p for p in found_pages if p in pdf.pages_with_line_numbers]
        if not numbered:
            res.notes.append(f"line reference not checked: no line numbers found in the PDF on "
                             f"{_fmt_pages(found_pages)}")
        elif not found_lines:
            res.notes.append(f"line reference not checked: {_fmt_pages(found_pages)} has line numbers, "
                             "but none could be matched to this text")
        elif not _overlaps(found_lines, lines, settings.line_tolerance):
            res.findings.append(Finding(WRONG_PAGE, f"cited {cited}, but the new text is at "
                                        f"{_fmt_lines(found_lines)} ({_fmt_pages(found_pages)})", i,
                                        pages=found_pages, lines=found_lines))
            return
    where = _fmt_pages(found_pages) + (f", {_fmt_lines(found_lines)}" if found_lines and lines else "")
    finding.message += f" ({where}, as cited)"


def _check_old(i: int, q: Quote, res: ItemResult, revised: Manuscript, original: Manuscript | None,
               settings: Settings, new_spans: dict[str, list[tuple[int, int]]]) -> None:
    qw = _qwords(q)
    qt = [t for t, _ in qw]
    nwords = sum(1 for t in qt if t != PLACEHOLDER)
    pv = _preview(q.text)
    if nwords < settings.min_words:
        res.findings.append(Finding(NOT_CHECKABLE, f'old text "{pv}" is too short to locate reliably '
                                    f"({nwords} word(s); minimum {settings.min_words})", i))
        return
    if revised.text is None:
        return
    res.checked = True

    def remaining(stream: Stream) -> list[tuple[int, int]]:
        spans = new_spans[stream.kind]
        return [(a, b) for a, b in find_exact(stream, qw) if not any(na <= a and b <= nb for na, nb in spans)]

    tex_hits = remaining(revised.tex) if revised.tex is not None else []
    pdf_hits = remaining(revised.pdf) if revised.pdf is not None else []
    if tex_hits or pdf_hits:
        where = ""
        pages: list[int] = []
        if pdf_hits:
            pages = revised.pdf.pages_of(*pdf_hits[0])
            where = f" on {_fmt_pages(pages)}"
        if revised.tex is not None and not tex_hits:
            where += " of the PDF (not in the LaTeX source; is the PDF up to date?)"
        res.findings.append(Finding(OLD_PRESENT, f'old text is still in the manuscript{where}: "{pv}"', i,
                                    pages=pages))
        return
    msg = f'old text is gone: "{pv}"'
    if original is not None and original.text is not None:
        if find_exact(original.text, qw):
            msg += " (it was in the original manuscript)"
        else:
            fz = find_closest(original.text, qt)
            if fz and fz.score >= settings.similarity:
                msg += f" (a similar passage was in the original manuscript, similarity {fz.score:.2f})"
            else:
                res.notes.append(f'old text "{_preview(q.text, 6)}" is not in the original manuscript either; '
                                 "check that the letter quotes the original correctly")
    res.findings.append(Finding(OK, msg, i))
