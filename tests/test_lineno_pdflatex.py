"""Line numbers in PDFs compiled by pdflatex with lineno (tests/data, see the .tex files).

The true line numbers come from the ``\\linelabel`` marks in each document's .aux file.
"""

import re
from pathlib import Path

import pytest

from rebuttal_check import check_items, load, parse_letter
from rebuttal_check.checks import OK, WRONG_PAGE
from rebuttal_check.manuscript import load_pdf

DATA = Path(__file__).parent / "data"
DOCS = ["twocolumn-10pt", "twocolumn-11pt", "twocolumn-10pt-modulo5"]


def truth(name: str) -> dict[int, tuple[int, int, int]]:
    """Target number -> (page, first line, last line) from the .aux file."""
    labels = {m.group(1): (int(m.group(2)), int(m.group(3)))
              for m in re.finditer(r"\\newlabel\{(t\d+[ab])\}\{\{(\d+)\}\{(\d+)\}\}",
                                   (DATA / f"{name}.aux").read_text(encoding="utf-8"))}
    out = {}
    for key, (line, page) in labels.items():
        if key.endswith("a"):
            n = int(key[1:-1])
            out[n] = (page, line, labels[f"t{n}b"][0])
    return out


def target(n: int) -> str:
    return (f"Target sentence number {n} begins here and continues with several ordinary words "
            "until it reaches its end.")


@pytest.mark.parametrize("name", DOCS)
def test_lines_of_target_sentences_match_the_aux_file(name):
    stream = load_pdf(str(DATA / f"{name}.pdf"))
    expected = truth(name)
    assert len(expected) == 3
    for n, (page, first, last) in expected.items():
        k = next(i for i in range(len(stream.tokens) - 3)
                 if stream.tokens[i:i + 4] == ["target", "sentence", "number", str(n)])
        end = stream.tokens.index("end", k)
        assert stream.pages[k] == page
        assert (stream.lines[k], stream.lines[end]) == (first, last), (name, n)


@pytest.mark.parametrize("name", DOCS)
def test_cited_lines_in_both_columns(name):
    expected = truth(name)
    parts = []
    for n, (page, first, last) in expected.items():
        parts.append(f"### Comment {n}\n> C.\n\nResponse: It now reads (page {page}, lines {first}-{last}): "
                     f'"{target(n)}"\n')
        parts.append(f"### Comment {n}.9\n> C.\n\nResponse: It now reads (page {page}, lines {first + 30}-"
                     f'{last + 30}): "{target(n)}"\n')
    results = check_items(parse_letter("\n".join(parts), "markdown"), load([str(DATA / f"{name}.pdf")]))
    for (n, (page, first, last)), right, wrong in zip(expected.items(), results[0::2], results[1::2]):
        assert right.status == OK, right.findings
        assert wrong.status == WRONG_PAGE
        assert f"is at lines {first}-{last} (p. {page})" in wrong.findings[-1].message
