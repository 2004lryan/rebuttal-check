"""Synthetic manuscripts (LaTeX and PDF) and response letters for the tests."""

from __future__ import annotations

import textwrap
from pathlib import Path

# The revised manuscript: pages of paragraphs. The PDF prints them as wrapped lines with
# continuous line numbers in the left margin (like the lineno package).
REVISED_PAGES = [
    [
        "Introduction",
        "Urban heat islands raise night-time temperatures in dense neighbourhoods. We collected "
        "1,204 hourly temperature records from 36 rooftop stations between June and August 2024.",
        "The stations were calibrated against a reference thermometer before deployment, and "
        "readings with a quality flag were removed.",
    ],
    [
        "Results",
        "To test robustness, we repeated the analysis after excluding the five stations closest "
        "to the river, and the estimated effect changed by less than 0.1 degrees.",
        "Tree canopy cover reduced the night-time temperature excess by about 0.4 degrees per "
        "ten percent of cover.",
        "Our results are limited to one summer and one city. We believe the effect is universal "
        "across all climates.",
    ],
    [
        "Discussion",
        "Wind speed modulated the effect: on calm nights the excess was largest, which agrees "
        "with earlier field campaigns in comparable cities.",
    ],
]

ORIGINAL_PAGES = [
    [
        "Introduction",
        "Urban heat islands raise night-time temperatures in dense neighbourhoods. We collected "
        "hourly temperature records from rooftop stations during one summer.",
        "Readings with a quality flag were removed.",
    ],
    [
        "Results",
        "Tree canopy cover reduced the night-time temperature excess by about 0.4 degrees per "
        "ten percent of cover.",
        "We believe the effect is universal across all climates.",
    ],
]

WIDTH = 80


def wrapped_pages(pages: list[list[str]]) -> list[list[str]]:
    out = []
    for paras in pages:
        lines: list[str] = []
        for p in paras:
            lines.extend(textwrap.wrap(p, WIDTH))
            lines.append("")
        out.append(lines)
    return out


def make_pdf(path: Path, pages: list[list[str]], line_numbers: bool = True, header: str | None = None) -> Path:
    """Draw the wrapped paragraphs; number every text line in the margin when asked."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=letter)
    number = 0
    for lines in wrapped_pages(pages):
        y = 720
        if header:
            c.setFont("Helvetica", 8)
            c.drawString(72, 760, header)
        for line in lines:
            if line:
                number += 1
                c.setFont("Helvetica", 10)
                c.drawString(72, y, line)
                if line_numbers:
                    c.setFont("Helvetica", 7)
                    c.drawRightString(60, y + 1, str(number))
            y -= 14
        c.setFont("Helvetica", 9)
        c.drawCentredString(306, 40, str(c.getPageNumber()))
        c.showPage()
    c.save()
    return path


def pdf_line_numbers(pages: list[list[str]]) -> dict[str, tuple[int, int]]:
    """For each wrapped line, its page and line number in the PDF made by make_pdf."""
    out = {}
    number = 0
    for page_no, lines in enumerate(wrapped_pages(pages), 1):
        for line in lines:
            if line:
                number += 1
                out[line] = (page_no, number)
    return out


def make_tex(path: Path, pages: list[list[str]]) -> Path:
    body = []
    for paras in pages:
        for k, p in enumerate(paras):
            if k == 0:
                body.append(f"\\section{{{p}}}\n\\label{{sec:{p.lower()}}}")
            else:
                body.append(p.replace("1,204", "1{,}204").replace("%", "\\%"))
        body.append("\\clearpage")
    path.write_text("\\documentclass{article}\n\\usepackage{lineno}\n\\linenumbers\n"
                    "\\begin{document}\n" + "\n\n".join(body) + "\n\\end{document}\n", encoding="utf-8")
    return path


MARKDOWN_LETTER = """\
# Response to the reviewers

We thank the editor and the reviewers for their careful reading.

## Reviewer 1

### Comment 1.1
> The sample size is not stated.

**Response:** We now state the sample size.

**Revised text (p. 1, lines 2-3):**
> We collected 1,204 hourly temperature records from 36 rooftop stations between June and August 2024.

### Comment 1.2
> How were the stations calibrated?

**Response:** We added the calibration procedure. The sentence now reads: "The stations were
carefully calibrated against a reference thermometer before deployment, and readings with a
quality flag were removed."

### Comment 1.3
> Please add winter data.

**Response:** We added: \u201cWe also report results for the winter months of the same year in the
supplement.\u201d

## Reviewer 2

**Comment 2.1:** The claim of universality is not supported.

**Response:** We agree. We changed "We believe the effect is universal across all climates." to
"Our results are limited to one summer and one city."

**Comment 2.2:** Was the analysis robust to the stations near the river?

**Response:** A robustness check has been added on page 1: "To test robustness, we repeated the
analysis after excluding the five stations closest to the river".

**Comment 2.3:** Please discuss the role of wind.

**Response:** TODO

**Comment 2.4:** The discussion is too long.

**Response:** We agree and have shortened the discussion.

**Comment 2.5:** Please quantify the canopy effect.

**Response:** This is now quantified (page 2, lines 10-11): the text now reads "Tree canopy cover
reduced the night-time temperature excess by about 0.4 degrees per ten percent of cover."
"""

LATEX_LETTER = r"""\documentclass{article}
\newenvironment{comment}{\par\itshape}{\par}
\newenvironment{reply}{\par}{\par}
\newcommand{\revised}[2][]{\begin{quote}#2\end{quote}}
\newenvironment{original}{\begin{quote}}{\end{quote}}
\begin{document}
Dear Editor, % a comment with "now reads" that must be ignored

\section*{Reviewer 1}

\begin{comment}
The sample size is not stated.
\end{comment}
\begin{reply}
We now state the sample size.
\revised[p.~1, lines 2--3]{We collected 1{,}204 hourly temperature records from 36 rooftop
stations between June and August 2024.}
\end{reply}

\begin{comment}
How were the stations calibrated?
\end{comment}
\begin{reply}
The sentence now reads: ``The stations were carefully calibrated against a reference
thermometer before deployment, and readings with a quality flag were removed.''
\end{reply}

\begin{comment}
Please add winter data.
\end{comment}
\begin{reply}
We have added \textit{We also report results for the winter months of the same year in the
supplement.}
\end{reply}

\section*{Reviewer 2}

\begin{comment}[2.1]
The claim of universality is not supported.
\end{comment}
\begin{reply}
We removed the claim:
\begin{original}
We believe the effect is universal across all climates.
\end{original}
\end{reply}

\begin{comment}[2.2]
Was the analysis robust?
\end{comment}
\begin{reply}
A robustness check has been added on p.~1: ``To test robustness, we repeated the analysis
after excluding the five stations closest to the river''.
\end{reply}

\begin{comment}[2.3]
Please discuss wind.
\end{comment}
\begin{reply}
\end{reply}

\begin{comment}[2.4]
The discussion is too long.
\end{comment}
\begin{reply}
We agree and have shortened the discussion (Section~4).
\end{reply}
\end{document}
"""


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path
