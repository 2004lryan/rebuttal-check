"""Checking letters against LaTeX and PDF manuscripts."""

import json

import pytest

from fixtures import REVISED_PAGES, make_pdf, pdf_line_numbers
from rebuttal_check import Settings, check_items, load, parse_letter, read_letter
from rebuttal_check.checks import (MISSING, NO_RESPONSE, NOT_CHECKABLE, OK, OLD_PRESENT, WORDING,
                                   WRONG_PAGE)
from rebuttal_check.manuscript import load_pdf

EXPECTED_MD = {
    "Reviewer 1, Comment 1.1": OK,
    "Reviewer 1, Comment 1.2": WORDING,
    "Reviewer 1, Comment 1.3": MISSING,
    "Reviewer 2, Comment 2.1": OLD_PRESENT,
    "Reviewer 2, Comment 2.2": WRONG_PAGE,
    "Reviewer 2, Comment 2.3": NO_RESPONSE,
    "Reviewer 2, Comment 2.4": NOT_CHECKABLE,
    "Reviewer 2, Comment 2.5": OK,
}
EXPECTED_LATEX = {
    "Reviewer 1, Comment 1": OK,
    "Reviewer 1, Comment 2": WORDING,
    "Reviewer 1, Comment 3": MISSING,
    "Reviewer 2, Comment 2.1": OLD_PRESENT,
    "Reviewer 2, Comment 2.2": WRONG_PAGE,
    "Reviewer 2, Comment 2.3": NO_RESPONSE,
    "Reviewer 2, Comment 2.4": NOT_CHECKABLE,
}


def statuses(results):
    return {r.item.label: r.status for r in results}


@pytest.mark.parametrize("letter,expected", [("md", EXPECTED_MD), ("latex", EXPECTED_LATEX)])
@pytest.mark.parametrize("manuscript", [["pdf"], ["tex", "pdf"]])
def test_every_status(files, letter, expected, manuscript):
    items = read_letter(str(files[letter]))
    revised = load([str(files[k]) for k in manuscript])
    assert statuses(check_items(items, revised)) == expected


def test_tex_only_reports_page_references_as_not_checked(files):
    items = read_letter(str(files["md"]))
    results = {r.item.label: r for r in check_items(items, load([str(files["tex"])]))}
    # Without a PDF the page claim cannot be checked, so the misplaced passage is only "found".
    assert results["Reviewer 2, Comment 2.2"].status == OK
    assert any("no PDF" in n for n in results["Reviewer 2, Comment 2.2"].notes)
    assert results["Reviewer 2, Comment 2.1"].status == OLD_PRESENT


def test_wording_differs_reports_closest_passage_and_differences(files):
    items = read_letter(str(files["md"]))
    res = check_items(items, load([str(files["pdf"])]))[1]
    (f,) = [f for f in res.findings if f.status == WORDING]
    assert f.closest.startswith("The stations were calibrated against a reference thermometer")
    assert f.differences == ['"carefully" not in manuscript']
    assert 0.8 <= f.similarity < 1


def test_similarity_threshold_turns_near_miss_into_missing(files):
    items = read_letter(str(files["md"]))
    res = check_items(items, load([str(files["pdf"])]), settings=Settings(similarity=0.99))[1]
    assert res.status == MISSING


def test_line_references_with_lineno_numbers(files):
    pages = pdf_line_numbers(REVISED_PAGES)
    canopy = [v for k, v in pages.items() if k.startswith("Tree canopy")][0]
    letter = f"""### Comment 1
> C.

Response: It now reads (p. {canopy[0]}, line {canopy[1]}): "Tree canopy cover reduced the night-time
temperature excess by about 0.4 degrees."

### Comment 2
> C.

Response: It now reads (p. {canopy[0]}, lines 40-42): "Tree canopy cover reduced the night-time
temperature excess by about 0.4 degrees."
"""
    items = parse_letter(letter, "markdown")
    ok, wrong = check_items(items, load([str(files["pdf"])]))
    assert ok.status == OK
    assert "line" in ok.findings[0].message
    assert wrong.status == WRONG_PAGE
    assert f"lines 40-42, but the new text is at line {canopy[1]}" in wrong.findings[-1].message


def test_line_references_without_line_numbers_are_not_checked(files):
    letter = """### Comment 1
> C.

Response: It now reads (page 2, lines 400-401): "Tree canopy cover reduced the night-time temperature
excess by about 0.4 degrees."
"""
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(files["pdf_plain"])]))
    assert res.status == OK
    assert any("line reference not checked" in n for n in res.notes)


def test_page_offset(files):
    letter = """### Comment 1
> C.

Response: It now reads (page 1): "Tree canopy cover reduced the night-time temperature excess."
"""
    items = parse_letter(letter, "markdown")
    assert check_items(items, load([str(files["pdf"])]))[0].status == WRONG_PAGE
    assert check_items(items, load([str(files["pdf"])]), settings=Settings(page_offset=1))[0].status == OK


def test_original_manuscript(files):
    items = read_letter(str(files["md"]))
    results = {r.item.label: r for r in check_items(items, load([str(files["pdf"])]),
                                                     load([str(files["orig_tex"])]))}
    gone = results["Reviewer 2, Comment 2.1"]
    assert any("still in the manuscript" in f.message for f in gone.findings)
    canopy = results["Reviewer 2, Comment 2.5"]
    assert any("already in the original" in n for n in canopy.notes)
    letter = """### Comment 1
> C.

Response: We removed "We collected hourly temperature records from rooftop stations during one summer." and the sentence
"This sentence never existed in any version." was deleted.
"""
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(files["tex"])]),
                         load([str(files["orig_tex"])]))
    assert res.status == OK
    assert "it was in the original manuscript" in res.findings[0].message
    assert any("not in the original manuscript either" in n for n in res.notes)


def test_old_text_inside_the_new_text_is_not_reported(files):
    letter = """### Comment 1
> C.

Response: We changed "Tree canopy cover reduced the night-time temperature excess" to "Tree canopy
cover reduced the night-time temperature excess by about 0.4 degrees".
"""
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(files["tex"])]))
    assert res.status == OK


def test_short_quotes_are_not_checkable(files):
    letter = """### Comment 1
> C.

Response: We changed "significant" to "notable".
"""
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(files["tex"])]))
    assert res.status == NOT_CHECKABLE
    assert "too short" in res.findings[0].message


def test_unsplit_item_is_not_checkable(files):
    letter = "**Comment 1.** Something is wrong. The text now reads \"Tree canopy cover reduced the night\".\n"
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(files["tex"])]))
    assert res.status == NOT_CHECKABLE
    assert "could not tell" in res.findings[0].message


def test_tex_manuscript_with_citations_references_math_and_changes(tmp_path):
    tex = tmp_path / "paper.tex"
    tex.write_text(r"""\documentclass{article}
\begin{document}
As shown in Figure~\ref{fig:map} and by \citet{lee2021}, the excess
grows with $\Delta T > 2$\,K when \added{wind speed is below two metres per second}\deleted{it is calm}.
% The excess vanishes on windy nights.
\end{document}
""", encoding="utf-8")
    letter = r"""\begin{comment}C.\end{comment}
\begin{reply}
It now reads: ``As shown in Figure~\ref{fig:map} and by \citet{lee2021}, the excess grows with
$\Delta T > 2$\,K when wind speed is below two metres per second.''
We removed ``when it is calm''. We also deleted ``The excess vanishes on windy nights.''
\end{reply}
"""
    (res,) = check_items(parse_letter(letter, "latex"), load([str(tex)]))
    assert [f.status for f in res.findings] == [OK, OK, OK]


def test_markdown_quote_with_printed_numbers_matches_tex_source(tmp_path):
    tex = tmp_path / "paper.tex"
    tex.write_text(r"As shown in Figure~\ref{fig:map}, the excess grows on calm nights \cite{a}.", encoding="utf-8")
    letter = '### Comment 1\n> C.\n\nResponse: It now reads "As shown in Figure 3, the excess grows on calm nights [12]."\n'
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(tex)]))
    assert res.status == OK


def test_latex_quote_with_references_matches_pdf(tmp_path):
    pdf = make_pdf(tmp_path / "p.pdf", [["As shown in Figure 3 and Table 2, the excess grows with the "
                                         "density of buildings in the block [4, 7]."]])
    letter = r"""\begin{comment}C.\end{comment}
\begin{reply}
It now reads: ``As shown in Figure~\ref{fig:a} and Table~\ref{tab:b}, the excess grows with the density
of buildings in the block~\cite{x,y}.''
\end{reply}
"""
    (res,) = check_items(parse_letter(letter, "latex"), load([str(pdf)]))
    assert res.status == OK


def test_pdf_hyphenation_and_page_numbers(tmp_path):
    pdf = make_pdf(tmp_path / "h.pdf", [["x" * 70 + " a compar-"], ["ison of both groups of stations shows "
                                                                      "no difference"]])
    stream = load_pdf(str(pdf))
    assert "comparison" in stream.tokens
    letter = '### Comment 1\n> C.\n\nResponse: It now reads (pp. 1-2): "a comparison of both groups of stations".\n'
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(pdf)]))
    assert res.status == OK
    assert res.findings[0].pages == [1, 2]


def test_pdf_line_number_detection(files):
    stream = load_pdf(str(files["pdf"]))
    assert stream.pages_with_line_numbers == {1, 2, 3}
    # Line numbers and page numbers are not part of the text.
    assert "Introduction" == stream.display[0]
    expected = pdf_line_numbers(REVISED_PAGES)
    k = stream.tokens.index("canopy")
    assert stream.lines[k] == [v for key, v in expected.items() if key.startswith("Tree canopy")][0][1]
    plain = load_pdf(str(files["pdf_plain"]))
    assert plain.pages_with_line_numbers == set()
    assert set(plain.lines) == {None}


def test_numbered_table_column_is_not_taken_for_line_numbers(tmp_path):
    from reportlab.pdfgen import canvas

    path = tmp_path / "table.pdf"
    c = canvas.Canvas(str(path))
    c.setFont("Helvetica", 10)
    y = 700
    c.drawString(72, y + 40, "A full width paragraph line that runs across the whole column of the page.")
    for n in range(1, 8):
        c.drawString(150, y, str(n))
        c.drawString(200, y, f"row {n} of the ranking table")
        y -= 14
    c.drawString(72, y - 20, "Another full width paragraph line that runs across the whole column here.")
    c.save()
    assert load_pdf(str(path)).pages_with_line_numbers == set()


def test_compound_broken_at_its_hyphen_still_matches(tmp_path):
    pdf = make_pdf(tmp_path / "c.pdf", [["y" * 72 + " the intra-", "urban temperature differences were small"]])
    letter = '### Comment 1\n> C.\n\nResponse: It now reads "the intra-urban temperature differences were small".\n'
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(pdf)]))
    assert res.status == OK


def test_section_numbers_are_not_line_numbers(tmp_path):
    from reportlab.pdfgen import canvas

    path = tmp_path / "sections.pdf"
    c = canvas.Canvas(str(path))
    y = 720
    for n in range(1, 5):
        c.setFont("Helvetica-Bold", 12)
        c.drawString(72, y, str(n))
        c.drawString(90, y, f"Heading {n}")
        y -= 20
        c.setFont("Helvetica", 10)
        c.drawString(72, y, "Body text of the section runs from the left margin to the right margin.")
        y -= 30
    c.save()
    assert load_pdf(str(path)).pages_with_line_numbers == set()


def test_two_column_line_numbers(tmp_path):
    from reportlab.pdfgen import canvas

    path = tmp_path / "two.pdf"
    c = canvas.Canvas(str(path))
    left = [f"left column line {k} of the text" for k in range(1, 9)]
    right = [f"right column line {k} of the text" for k in range(1, 9)]
    for k, (a, b) in enumerate(zip(left, right)):
        y = 700 - 14 * k
        c.setFont("Helvetica", 9)
        # Justified columns: the left column's lines end at the gutter.
        c.drawString(72, y, a)
        c.drawRightString(302, y, "filler words to the gutter")
        c.drawString(320, y, b)
        c.setFont("Helvetica", 6)
        c.drawRightString(62, y, str(k + 1))
        c.drawRightString(310, y, str(k + 9))
    c.save()
    stream = load_pdf(str(path))
    assert stream.pages_with_line_numbers == {1}
    joined = " ".join(f"{t}@{n}" for t, n in zip(stream.tokens, stream.lines))
    assert "left@1 column@1 line@1 1@1 of@1 the@1 text@1 filler@1" in joined
    assert "right@11 column@11 line@11 3@11" in joined


def test_labelled_letter_with_unanswered_comment_fails(files, tmp_path, capsys):
    from rebuttal_check.cli import main

    letter = tmp_path / "r.md"
    letter.write_text("""**Comment 1:** First.

**Response:** Thanks.

**Comment 2:** Never answered.

**Comment 3:** Last.

**Response:** Thanks again.
""", encoding="utf-8")
    assert main([str(letter), "-r", str(files["tex"])]) == 1
    assert "NO RESPONSE" in capsys.readouterr().out


def test_location_line_after_a_labelled_quote(files):
    letter = """**Comment 1:** C.

**Response:** We removed the claim.
Original text: We believe the effect is universal across all climates.
Location: page 2
Revised text: Our results are limited to one summer and one city.
Location: page 2
"""
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(files["pdf"])]))
    assert [f.status for f in res.findings] == [OK, OLD_PRESENT]


def test_import_subimport_and_missing_inputs(tmp_path, capsys):
    from rebuttal_check.cli import main

    (tmp_path / "chapters" / "results").mkdir(parents=True)
    (tmp_path / "chapters" / "results" / "main.tex").write_text(
        "\\subimport{./}{detail}\nResults text.\n", encoding="utf-8")
    (tmp_path / "chapters" / "results" / "detail.tex").write_text(
        "We believe the effect is universal across all climates.\n", encoding="utf-8")
    (tmp_path / "chapters" / "intro.tex").write_text("Intro text.\n", encoding="utf-8")
    main_tex = tmp_path / "paper.tex"
    main_tex.write_text("\\documentclass{article}\n\\input{glyphtounicode}\n\\begin{document}\n"
                        "\\import{chapters/}{intro}\n\\import{chapters/results/}{main.tex}\n"
                        "\\input{tables/missing}\n\\end{document}\n", encoding="utf-8")
    revised = load([str(main_tex)])
    assert revised.tex.tokens[:2] == ["intro", "text"]
    assert len(revised.warnings) == 1 and "tables/missing" in revised.warnings[0]
    letter = tmp_path / "r.md"
    letter.write_text("### Comment 1\n> C.\n\nResponse: We removed \"We believe the effect is universal "
                      "across all climates.\"\n", encoding="utf-8")
    (res,) = check_items(parse_letter(letter.read_text(encoding="utf-8"), "markdown"), revised)
    assert res.status == OLD_PRESENT
    assert main([str(letter), "-r", str(main_tex)]) == 1
    assert "warning:" in capsys.readouterr().out
    assert main([str(letter), "-r", str(main_tex), "-f", "json"]) == 1
    captured = capsys.readouterr()
    assert "tables/missing" in captured.err
    assert "tables/missing" in json.loads(captured.out)["warnings"][0]


def test_cref_and_autoref_in_source_only(tmp_path):
    tex = tmp_path / "paper.tex"
    tex.write_text(r"""\begin{document}
The stations are listed in \cref{tab:a} and \Cref{fig:b}; the model is \autoref{eq:m}, as in
\citet[p.~3]{smith2020} and \citep{lee2019,kim2018}.
\end{document}
""", encoding="utf-8")
    letter = ('### Comment 1\n> C.\n\nResponse: It now reads "The stations are listed in Table 2 and Figure 3; '
              'the model is Equation (1), as in Smith et al. (2020, p. 3) and (Lee, 2019; Kim, 2018)."\n\n'
              '### Comment 2\n> C.\n\nResponse: It now reads "The stations are listed in Table 2 and Figure 3; '
              'the model is Equation (1), as in Brown et al. (2020, p. 3)."\n')
    ok, wrong = check_items(parse_letter(letter, "markdown"), load([str(tex)]))
    assert ok.status == OK
    assert wrong.status in (WORDING, MISSING)


def _float_after_page_break(path, second_page_sentence):
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path))
    c.setFont("Helvetica", 10)
    y = 720
    for k in range(40):
        c.drawString(72, y, f"Filler line {k} with ordinary words about stations and canopy cover in the city.")
        y -= 14
    c.drawString(72, y, "The robustness check excluded the five stations that are closest to")
    c.setFont("Helvetica", 7)
    c.drawString(72, 60, "1 The river stations were moved in 2023 after flooding.")
    c.showPage()
    c.setFont("Helvetica-Bold", 9)
    c.drawString(200, 740, "Table 2: Station ranking by excess temperature.")
    c.setFont("Helvetica", 9)
    for r in range(1, 7):
        c.drawString(200, 725 - 12 * r, f"{r}    station {r}    {r * 0.1:.1f} degrees")
    c.setFont("Helvetica", 10)
    c.drawString(72, 620, second_page_sentence)
    c.save()
    return path


def test_quote_across_a_page_break_with_footnote_and_float(tmp_path):
    pdf = _float_after_page_break(tmp_path / "f.pdf", "the river, and the estimated effect changed by "
                                                      "less than a tenth of a degree.")
    letter = ('### Comment 1\n> C.\n\nResponse: It now reads (pp. 1-2): "The robustness check excluded the five '
              'stations that are closest to the river, and the estimated effect changed by less than a tenth of '
              'a degree."\n')
    (res,) = check_items(parse_letter(letter, "markdown"), load([str(pdf)]))
    assert res.status == OK
    # With a wording difference as well, the float makes the closest passage hard to find.
    pdf2 = _float_after_page_break(tmp_path / "g.pdf", "the river, and the effect changed by less than "
                                                       "a tenth of a degree.")
    (res2,) = check_items(parse_letter(letter, "markdown"), load([str(pdf2)]))
    assert res2.status in (WORDING, MISSING)


def test_repeated_sentence_judged_at_the_cited_occurrence(tmp_path):
    from fixtures import make_pdf

    sentence = "The same sentence about rooftop stations appears twice in this manuscript."
    pdf = make_pdf(tmp_path / "d.pdf", [["Intro", sentence], ["Other", "Some text here.", sentence]])
    for page in (1, 2):
        letter = f'### Comment 1\n> C.\n\nResponse: It now reads (page {page}): "{sentence}"\n'
        (res,) = check_items(parse_letter(letter, "markdown"), load([str(pdf)]))
        assert res.status == OK
        assert res.findings[0].pages == [page]
