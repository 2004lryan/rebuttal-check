"""Manuscripts compiled by pdflatex (tests/data): one column with left or right line numbers, two
columns; natbib author-year citations, \\autoref and \\cref, a footnote inside a sentence, a
numbered table, and one sentence that occurs twice. The true line numbers of the ``\\linelabel``
marks come from each .aux file.
"""

import re
from pathlib import Path

import pytest

from rebuttal_check import check_items, load, parse_letter
from rebuttal_check.checks import OK, WORDING, WRONG_PAGE
from rebuttal_check.manuscript import load_pdf
from rebuttal_check.textnorm import find_exact, words

DATA = Path(__file__).parent / "data"
DOCS = ["onecolumn-10pt", "onecolumn-10pt-right", "twocolumn-10pt-features"]
SENTENCES = {
    "c1": "As shown by Smith et al. (2020), the night-time excess grows with building density "
          "(Lee, 2019; see also Lee, 2019) in every district we studied.",
    "r1": "The stations are mapped in Figure 1 and summarised in Table 1, and the method follows "
          "Section 1 closely.",
    "f1": "Readings were corrected for sensor drift before any further processing of the hourly records.",
    "d1": "The same sentence about rooftop stations appears twice in this manuscript.",
    "d2": "The same sentence about rooftop stations appears twice in this manuscript.",
}
WRONG_CITATION = "As shown by Jones et al. (2021), the night-time excess grows with building density."


def truth(name: str) -> dict[str, tuple[int, int, int]]:
    """Label -> (page, first line, last line) from the .aux file."""
    labels = {m.group(1): (int(m.group(2)), int(m.group(3)))
              for m in re.finditer(r"\\newlabel\{([a-z]\d[ab])\}\{\{(\d+)\}\{(\d+)\}",
                                   (DATA / f"{name}.aux").read_text(encoding="utf-8"))}
    return {key[:-1]: (page, line, labels[key[:-1] + "b"][0])
            for key, (line, page) in labels.items() if key.endswith("a")}


@pytest.mark.parametrize("name", DOCS)
def test_line_numbers_match_the_aux_file(name):
    stream = load_pdf(str(DATA / f"{name}.pdf"))
    expected = truth(name)
    assert set(expected) == set(SENTENCES)
    for key, (page, first, last) in expected.items():
        hits = find_exact(stream, words(SENTENCES[key]))
        (hit,) = [h for h in hits if stream.pages_of(*h) == [page]]
        lines = stream.lines_of(*hit)
        assert (lines[0], lines[-1]) == (first, last), (name, key)


@pytest.mark.parametrize("name", DOCS)
def test_numbered_table_column_is_not_line_numbers(name):
    stream = load_pdf(str(DATA / f"{name}.pdf"))
    assert stream.pages_with_line_numbers == set(range(1, stream.page_count + 1))
    rows = [k for k, t in enumerate(stream.tokens) if t == "rowcell"]
    assert len(rows) == 6
    assert all(stream.lines[k] is None for k in rows)


def letter_for(name: str) -> str:
    parts = []
    for n, (key, (page, first, last)) in enumerate(truth(name).items(), 1):
        parts.append(f"### Comment {n}\n> C.\n\nResponse: It now reads (page {page}, lines {first}-{last}): "
                     f'"{SENTENCES[key]}"\n')
    parts.append(f'### Comment 9\n> C.\n\nResponse: It now reads: "{WRONG_CITATION}"\n')
    return "\n".join(parts)


@pytest.mark.parametrize("name", DOCS)
@pytest.mark.parametrize("given", [["tex"], ["pdf"], ["tex", "pdf"]])
def test_citations_references_footnotes_and_repeated_sentences(name, given):
    files = [str(DATA / f"{name}.{ext}") for ext in given]
    results = check_items(parse_letter(letter_for(name), "markdown"), load(files))
    assert [r.status for r in results] == [OK] * 5 + [WORDING]
    if "pdf" in given:
        # The repeated sentence is judged at the occurrence the letter cites.
        assert all("as cited" in r.findings[0].message for r in results[:5])


def test_latex_letter_with_citation_commands():
    letter = r"""\begin{comment}C.\end{comment}
\begin{reply}
It now reads: ``As shown by \citet{smith2020}, the night-time excess grows with building density
(\citealp{lee2019}; see also \citep{lee2019}) in every district we studied.''
\end{reply}
\begin{comment}C.\end{comment}
\begin{reply}
It now reads: ``The stations are mapped in \autoref{fig:map} and summarised in \cref{tab:rank},
and the method follows \autoref{sec:intro} closely.''
\end{reply}
"""
    for given in (["tex"], ["pdf"], ["tex", "pdf"]):
        files = [str(DATA / f"onecolumn-10pt.{ext}") for ext in given]
        results = check_items(parse_letter(letter, "latex"), load(files))
        assert [r.status for r in results] == [OK, OK], given


def test_repeated_sentence_with_a_wrong_citation():
    page, first, _last = truth("onecolumn-10pt")["d2"]
    letter = (f'### Comment 1\n> C.\n\nResponse: It now reads (page {page}, lines {first + 20}-{first + 21}): '
              f'"{SENTENCES["d2"]}"\n')
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(DATA / "onecolumn-10pt.pdf")]))
    assert res.status == WRONG_PAGE
    assert f"line {first}" in res.findings[-1].message or f"lines {first}-" in res.findings[-1].message
