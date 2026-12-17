"""Load a manuscript (LaTeX source or PDF) as a word stream."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .latex import document_body, latex_to_text, read_tex
from .textnorm import Stream, words

PDF_SUFFIXES = {".pdf"}
TEX_SUFFIXES = {".tex", ".ltx", ".latex"}


class ManuscriptError(Exception):
    pass


@dataclass
class Manuscript:
    """The revised (or original) manuscript: LaTeX source, PDF, or both."""

    tex: Stream | None = None
    pdf: Stream | None = None
    files: tuple[str, ...] = ()

    @property
    def text(self) -> Stream | None:
        """The stream used to decide whether text is present: the source if there is one."""
        return self.tex or self.pdf


def load(paths: list[str]) -> Manuscript:
    tex_paths = [p for p in paths if Path(p).suffix.lower() not in PDF_SUFFIXES]
    pdf_paths = [p for p in paths if Path(p).suffix.lower() in PDF_SUFFIXES]
    if len(pdf_paths) > 1:
        raise ManuscriptError("give at most one PDF of the same manuscript")
    ms = Manuscript(files=tuple(paths))
    if tex_paths:
        ms.tex = load_tex(tex_paths)
    if pdf_paths:
        ms.pdf = load_pdf(pdf_paths[0])
    return ms


def load_tex(paths: list[str]) -> Stream:
    stream = Stream(name=", ".join(paths), kind="tex")
    for p in paths:
        path = Path(p)
        if not path.is_file():
            raise ManuscriptError(f"{p}: no such file")
        src = read_tex(path)
        if re.search(r"\\begin\s*\{document\}", src):
            src, _ = document_body(src)
        stream.add(latex_to_text(src))
    return stream


@dataclass
class _Segment:
    text: str
    x0: float
    x1: float
    y0: float
    y1: float

    @property
    def ymid(self) -> float:
        return (self.y0 + self.y1) / 2


def _segments(line) -> list[_Segment]:
    """Split a pdfminer text line where the horizontal gap is wider than about one em."""
    from pdfminer.layout import LTChar

    segs: list[_Segment] = []
    cur: list[str] = []
    box: list[float] = []
    prev = None
    for ch in line:
        if isinstance(ch, LTChar):
            if prev is not None and ch.x0 - prev.x1 > 0.8 * max(prev.size, ch.size, 1.0):
                segs.append(_Segment("".join(cur), *box))
                cur, box = [], []
            if not box:
                box = [ch.x0, ch.x1, ch.y0, ch.y1]
            else:
                box = [min(box[0], ch.x0), max(box[1], ch.x1), min(box[2], ch.y0), max(box[3], ch.y1)]
            cur.append(ch.get_text())
            prev = ch
        else:
            text = ch.get_text()
            if text == " " and cur:
                cur.append(" ")
    if box:
        segs.append(_Segment("".join(cur), *box))
    return [s for s in segs if s.text.strip()]


def _text_lines(obj):
    from pdfminer.layout import LTContainer, LTFigure, LTTextLine

    if isinstance(obj, LTTextLine):
        yield obj
    elif isinstance(obj, LTFigure):
        return
    elif isinstance(obj, LTContainer):
        for child in obj:
            yield from _text_lines(child)


_NUMBER = re.compile(r"^\s*(\d{1,5})\s*$")


def _line_number_columns(numbers: list[_Segment], body: list[_Segment]) -> list[list[_Segment]]:
    """Find columns of printed line numbers (as made by lineno) on one page."""
    groups: dict[int, list[_Segment]] = {}
    for seg in numbers:
        groups.setdefault(round(seg.x1 / 4), []).append(seg)
    # Merge neighbouring bins (a number can straddle a bin boundary).
    keys = sorted(groups)
    merged: list[list[_Segment]] = []
    last = None
    for k in keys:
        if last is not None and k - last <= 1:
            merged[-1].extend(groups[k])
        else:
            merged.append(list(groups[k]))
        last = k
    columns = []
    for col in merged:
        if len(col) < 3:
            continue
        col.sort(key=lambda s: -s.ymid)
        values = [int(_NUMBER.match(s.text).group(1)) for s in col]
        steps = [b - a for a, b in zip(values, values[1:])]
        if sum(1 for d in steps if d == 1) < 0.8 * len(steps):
            continue
        x0 = min(s.x0 for s in col)
        x1 = max(s.x1 for s in col)
        # A margin or a gutter: no text of the page overlaps the column of numbers
        # (this rules out section numbers and numbered table columns).
        if any(b.x0 < x1 - 0.5 and b.x1 > x0 + 0.5 for b in body):
            continue
        columns.append(col)
    return columns


def load_pdf(path: str) -> Stream:
    try:
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LAParams
    except ImportError as exc:  # pragma: no cover
        raise ManuscriptError("reading PDFs needs pdfminer.six") from exc
    if not Path(path).is_file():
        raise ManuscriptError(f"{path}: no such file")
    stream = Stream(name=path, kind="pdf")
    try:
        pages = list(extract_pages(path, laparams=LAParams()))
    except Exception as exc:  # pdfminer raises many exception types for broken files
        raise ManuscriptError(f"{path}: cannot read the PDF ({exc.__class__.__name__}: {exc})") from exc
    stream.page_count = len(pages)
    pending_hyphen = False
    for page_no, layout in enumerate(pages, 1):
        ordered: list[tuple[_Segment, bool]] = []  # (segment, is a number standing alone in its line)
        numbers: list[_Segment] = []
        for line in _text_lines(layout):
            segs = _segments(line)
            for seg in segs:
                is_number = bool(_NUMBER.match(seg.text))
                if is_number:
                    numbers.append(seg)
                ordered.append((seg, is_number and len(segs) == 1))
        columns = _line_number_columns(numbers, [s for s, _ in ordered if not _NUMBER.match(s.text)])
        if columns:
            stream.pages_with_line_numbers.add(page_no)
        marks = [(s, int(_NUMBER.match(s.text).group(1))) for col in columns for s in col]
        in_columns = {id(s) for s, _ in marks}
        # Body text: everything except line numbers and numbers alone on a line (page numbers).
        body = [s for s, alone in ordered if id(s) not in in_columns and not alone]
        for seg in body:
            line_no = None
            if marks:
                height = max(seg.y1 - seg.y0, 1.0)
                best = None
                for mark, value in marks:
                    dy = abs(mark.ymid - seg.ymid)
                    if dy > 0.6 * height:
                        continue
                    dx = seg.x0 - mark.x1 if mark.x1 <= seg.x0 + 1 else mark.x0 - seg.x1
                    key = (round(dy, 1), abs(dx))
                    if best is None or key < best[0]:
                        best = (key, value)
                if best:
                    line_no = best[1]
            text = seg.text.strip()
            if pending_hyphen and stream.tokens and text[:1].islower():
                # Join a word hyphenated across the line break: "compar-" + "ison".
                first = words(text)
                if first:
                    stream.tokens[-1] += first[0][0]
                    stream.display[-1] += first[0][1]
                    rest = text[len(text) - len(text.lstrip()):]
                    m = re.match(r"\W*\w+", rest)
                    text = rest[m.end():] if m else rest
            pending_hyphen = bool(re.search(r"\w-$", text))
            stream.add(text[:-1] if pending_hyphen else text, page_no, line_no)
    return stream
