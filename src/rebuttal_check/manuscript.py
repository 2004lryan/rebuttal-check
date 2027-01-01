"""Load a manuscript (LaTeX source or PDF) as a word stream."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .latex import document_body, latex_to_text, read_tex
from .textnorm import MATH_MARK, REF_MARK, Stream, words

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
    def warnings(self) -> list[str]:
        return [w for st in (self.tex, self.pdf) if st is not None for w in st.warnings]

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
        src = read_tex(path, stream.warnings)
        if re.search(r"\\begin\s*\{document\}", src):
            src, _ = document_body(src)
        stream.add(latex_to_text(src, ref_mark=REF_MARK, math_mark=MATH_MARK, footnotes_last=True))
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
    chars = [ch for ch in line if isinstance(ch, LTChar)]
    big = max((ch.size for ch in chars), default=0)
    base = sorted(ch.y0 for ch in chars if ch.size >= 0.95 * big)
    baseline = base[len(base) // 2] if base else 0
    for ch in line:
        if isinstance(ch, LTChar) and ch.size <= 0.8 * big and ch.y0 > baseline + 0.2 * big \
                and ch.get_text().isalnum() and len(chars) > 3:
            continue  # a superscript: footnote mark or citation number
        if isinstance(ch, LTChar):
            size = max(prev.size, ch.size, 1.0) if prev is not None else 0
            # A wide gap, or a jump backwards (a margin number drawn over a line's end).
            if prev is not None and (ch.x0 - prev.x1 > 0.8 * size or ch.x1 < prev.x0 + 0.1 * size):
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


def _rejoin(lines: list[list[_Segment]]) -> list[list[_Segment]]:
    """Join the pieces of a text line that the PDF reader took for lines of their own, and put elsewhere.

    That happens where a superscript stands above a subscript, as in the symbol for partial eta squared."""
    def one_row(a: _Segment, b: _Segment) -> bool:
        return min(a.y1, b.y1) - max(a.y0, b.y0) >= 0.6 * min(a.y1 - a.y0, b.y1 - b.y0)

    def continues(a: _Segment, b: _Segment) -> bool:
        height = max(a.y1 - a.y0, b.y1 - b.y0)
        return b.x1 > a.x1 and b.x0 > a.x0 and -0.6 * height <= b.x0 - a.x1 <= 0.4 * height and one_row(a, b)

    after: dict[int, int] = {}
    for k, line in enumerate(lines):
        before = [n for n, other in enumerate(lines) if n != k and n not in after and continues(other[-1], line[0])]
        if before:
            after[min(before, key=lambda n: (n != k - 1, abs(line[0].x0 - lines[n][-1].x1)))] = k
    joined: dict[int, list[_Segment]] = {}
    for k in set(range(len(lines))) - set(after.values()):
        pieces = [k]
        while pieces[-1] in after:
            pieces.append(after[pieces[-1]])
        # They stand where one of them follows the row they belong to, or else where the first of them was.
        start = lines[k][0]
        place = [n for n in pieces[1:] if n and one_row(lines[n - 1][-1], start) and lines[n - 1][-1].x1 <= start.x0]
        joined[min(place or pieces)] = [seg for n in pieces for seg in lines[n]]
    return [joined[k] for k in sorted(joined)]


_NUMBER = re.compile(r"^\s*(\d{1,5})\s*$")


def _value(seg: _Segment) -> int:
    return int(_NUMBER.match(seg.text).group(1))


@dataclass
class _Column:
    """A column of printed line numbers, as made by the lineno package."""

    members: list[_Segment]  # top to bottom
    values: list[int]
    x0: float
    x1: float
    side: str  # "left": the numbers stand left of their text; "right": right of it
    step: int  # 1, or N for \modulolinenumbers[N]
    pitch: float  # vertical distance of one text line

    def number_at(self, seg: _Segment) -> int | None:
        """The line number of a text segment at this height, or None when unsure."""
        tol = 0.6 * max(seg.y1 - seg.y0, 1.0)
        best = None
        for m, v in zip(self.members, self.values):
            dy = abs(m.ymid - seg.ymid)
            if dy <= tol and (best is None or dy < best[0]):
                best = (dy, v)
        if best:
            return best[1]
        if self.step == 1:
            return None
        # Numbers every N lines: count lines between two printed numbers, but only where
        # their distance is exactly N lines (no heading, float or display in between).
        for (a, va), (b, vb) in zip(zip(self.members, self.values), zip(self.members[1:], self.values[1:])):
            if not (b.ymid < seg.ymid < a.ymid) or vb - va != self.step:
                continue
            if abs((a.ymid - b.ymid) - self.step * self.pitch) > 0.1 * self.pitch:
                return None
            pos = (a.ymid - seg.ymid) / self.pitch
            n = round(pos)
            return va + n if abs(pos - n) <= 0.25 else None
        return None


def _bins(numbers: list[_Segment], key) -> list[list[_Segment]]:
    groups: dict[int, list[_Segment]] = {}
    for seg in numbers:
        groups.setdefault(round(key(seg) / 3), []).append(seg)
    merged: list[list[_Segment]] = []
    last = None
    for k in sorted(groups):
        if last is not None and k - last <= 1:
            merged[-1].extend(groups[k])
        else:
            merged.append(list(groups[k]))
        last = k
    return merged


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[(len(xs) - 1) // 2] if xs else 0.0


def _line_number_columns(numbers: list[_Segment], body: list[_Segment],
                         block: tuple[float, float] | None = None) -> list[_Column]:
    """Find columns of printed line numbers on one page.

    A column is accepted when its numbers count up by a constant step from top to bottom,
    are about one line (or one step of lines) apart and mostly stand beside a text line. A
    column in the margin (outside ``block``, the left and right edges of the document's text)
    must not be crossed by any text of the page. A column inside the text block (a two-column
    gutter) must not be crossed near its numbers, must run along a good part of the page and
    must have text close by on both sides. Section numbers and numbered table columns, also on
    a page that holds only a table, fail these tests.
    """
    if not body:
        return []
    height = _median([b.y1 - b.y0 for b in body]) or 10.0
    columns: list[_Column] = []
    used: set[int] = set()
    for key in (lambda s: s.x1, lambda s: s.x0):  # right-aligned, then left-aligned numbers
        for col in _bins([n for n in numbers if id(n) not in used], key):
            if len(col) < 3:
                continue
            col.sort(key=lambda s: -s.ymid)
            values = [_value(s) for s in col]
            steps = [b - a for a, b in zip(values, values[1:])]
            step = max(set(steps), key=steps.count)
            if step < 1 or step > 20 or steps.count(step) < 0.8 * len(steps):
                continue
            pitches = [(a.ymid - b.ymid) / step for a, b, d in zip(col, col[1:], steps) if d == step]
            pitch = _median(pitches)
            if not 0.8 * height <= pitch <= 2.5 * height:
                continue
            x0 = min(s.x0 for s in col)
            x1 = max(s.x1 for s in col)
            # In a margin (no text of the page on that side), no text may cross the column
            # anywhere. In the text area (a two-column gutter), no text may cross it near its
            # numbers, and it must run along a good part of the page, unlike a numbered table.
            if block is not None:
                in_margin = x1 <= block[0] + 1 or x0 >= block[1] - 1
            else:
                in_margin = all(b.x0 >= x1 - 1 for b in body) or all(b.x1 <= x0 + 1 for b in body)
            if in_margin:
                if any(b.x0 < x0 - 2 and b.x1 > x1 + 2 for b in body):
                    continue
            else:
                top = col[0].ymid + 2 * pitch
                bottom = col[-1].ymid - 2 * pitch
                if any(b.x0 < x0 - 2 and b.x1 > x1 + 2 and bottom <= b.ymid <= top for b in body):
                    continue
                extent = max(b.y1 for b in body) - min(b.y0 for b in body)
                if len(col) * step < 8 or (col[0].ymid - col[-1].ymid) + pitch < 0.4 * extent:
                    continue
                both = 0
                for n in col:
                    tol = 0.6 * max(n.y1 - n.y0, height)
                    same = [b for b in body if abs(b.ymid - n.ymid) <= tol]
                    if any(n.x0 - 30 <= b.x1 <= n.x1 + 2 for b in same) and \
                            any(n.x0 - 2 <= b.x0 <= n.x1 + 30 for b in same):
                        both += 1
                if both < 0.5 * len(col):
                    continue
            near = {"left": 0, "right": 0}
            beside = {"left": 0, "right": 0}
            for n in col:
                tol = 0.6 * max(n.y1 - n.y0, height)
                same = [b for b in body if abs(b.ymid - n.ymid) <= tol]
                if any(b.x0 >= n.x1 - 1 for b in same):
                    beside["left"] += 1
                    near["left"] += any(b.x0 - n.x1 <= 40 for b in same if b.x0 >= n.x1 - 1)
                if any(b.x1 <= n.x0 + 1 for b in same):
                    beside["right"] += 1
                    near["right"] += any(n.x0 - b.x1 <= 40 for b in same if b.x1 <= n.x0 + 1)
            # The side the numbers' text is on: most numbers have text on that side, and many
            # right beside them (short lines such as a title or a paragraph's last line are far).
            side = "left" if (near["left"], beside["left"]) >= (near["right"], beside["right"]) else "right"
            if beside[side] < 0.6 * len(col) or near[side] < 0.4 * len(col):
                continue
            columns.append(_Column(col, values, x0, x1, side, step, pitch))
            used.update(id(s) for s in col)
    return columns


def _line_number(seg: _Segment, columns: list[_Column]) -> int | None:
    """Number of the text line ``seg`` belongs to: from the nearest column on the side its
    numbers are printed (left of the text, or right of it), or None when unsure."""
    lefts = [c for c in columns if c.side == "left" and seg.x0 >= c.x1 - 1]
    rights = [c for c in columns if c.side == "right" and seg.x1 <= c.x0 + 1]
    candidates = []
    if lefts:
        c = max(lefts, key=lambda c: c.x1)
        candidates.append((seg.x0 - c.x1, c))
    if rights:
        c = min(rights, key=lambda c: c.x0)
        candidates.append((c.x0 - seg.x1, c))
    found = [(dist, c.number_at(seg)) for dist, c in candidates]
    found = [(dist, v) for dist, v in found if v is not None]
    return min(found)[1] if found else None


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
    per_page = []
    for layout in pages:
        ordered: list[tuple[_Segment, bool]] = []  # (segment, is a number standing alone in its line)
        for segs in _rejoin([segs for line in _text_lines(layout) if (segs := _segments(line))]):
            for seg in segs:
                ordered.append((seg, bool(_NUMBER.match(seg.text)) and len(segs) == 1))
        per_page.append(ordered)
    # The document's text block: where most lines start and end.
    starts = sorted(sg.x0 for ordered in per_page for sg, _ in ordered if not _NUMBER.match(sg.text))
    ends = sorted(sg.x1 for ordered in per_page for sg, _ in ordered if not _NUMBER.match(sg.text))
    block = (starts[len(starts) // 10], ends[len(ends) * 9 // 10]) if len(starts) >= 20 else None
    for page_no, ordered in enumerate(per_page, 1):
        numbers = [sg for sg, _ in ordered if _NUMBER.match(sg.text)]
        columns = _line_number_columns(numbers, [sg for sg, _ in ordered if not _NUMBER.match(sg.text)], block)
        if columns:
            stream.pages_with_line_numbers.add(page_no)
        in_columns = {id(m) for c in columns for m in c.members}
        # Body text: everything except line numbers and numbers alone on a line (page numbers).
        body = [s for s, alone in ordered if id(s) not in in_columns and not alone]
        numbered = [(seg, _line_number(seg, columns) if columns else None) for seg in body]
        if columns:
            # The printed numbers give the reading order; a piece of a line that the PDF
            # reader put elsewhere moves back to its line. Unnumbered text stays after the
            # numbered line it followed.
            keys = []
            last = -1
            for k, (seg, n) in enumerate(numbered):
                if n is not None:
                    last = n
                    keys.append((n, 0, seg.x0, k))
                else:
                    keys.append((last, 1, 0.0, k))
            numbered = [numbered[k[3]] for k in sorted(keys)]
        for seg, line_no in numbered:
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
