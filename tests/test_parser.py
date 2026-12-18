"""How response letters are split into items, quotes and references."""

from rebuttal_check.latex import latex_to_text, read_tex
from rebuttal_check.letter import parse_letter, parse_refs, read_letter
from rebuttal_check.textnorm import REF_MARK, tokens


def by_label(items):
    return {it.label: it for it in items}


def roles(item):
    return [(q.role, q.text) for q in item.quotes]


# --- references ---------------------------------------------------------------------------


def test_page_line_and_section_references():
    refs = parse_refs("page 5, lines 120-125; p. 5, l. 12; pp. 3--4; ll. 7\u20139; Section 3.2; "
                      "Sec. 2; \u00a74.1; Appendix B; pages 6 and 8")
    got = {(r.kind, r.start, r.end) for r in refs}
    assert ("page", "5", "5") in got
    assert ("line", "120", "125") in got
    assert ("line", "12", "12") in got
    assert ("page", "3", "4") in got
    assert ("line", "7", "9") in got
    assert {("section", "3.2", "3.2"), ("section", "2", "2"), ("section", "4.1", "4.1"),
            ("section", "B", "B")} <= got
    assert {("page", "6", "6"), ("page", "8", "8")} <= got


def test_references_ignore_words_that_only_look_alike():
    assert parse_refs("the p-value and the pipeline; line search; sections of the city") == []


def test_reference_text_is_normalised():
    (ref,) = parse_refs(r"p.~5")
    assert ref.text == "p. 5"


# --- headings and item boundaries -----------------------------------------------------------


def test_markdown_letter_items(files):
    items = read_letter(str(files["md"]))
    assert [it.label for it in items] == [
        "Reviewer 1, Comment 1.1", "Reviewer 1, Comment 1.2", "Reviewer 1, Comment 1.3",
        "Reviewer 2, Comment 2.1", "Reviewer 2, Comment 2.2", "Reviewer 2, Comment 2.3",
        "Reviewer 2, Comment 2.4", "Reviewer 2, Comment 2.5"]
    first = items[0]
    assert first.comment == "The sample size is not stated."
    assert first.response.startswith("We now state the sample size.")
    assert first.line == 7


def test_latex_letter_environments(files):
    items = read_letter(str(files["latex"]))
    assert [it.label for it in items] == [
        "Reviewer 1, Comment 1", "Reviewer 1, Comment 2", "Reviewer 1, Comment 3",
        "Reviewer 2, Comment 2.1", "Reviewer 2, Comment 2.2", "Reviewer 2, Comment 2.3",
        "Reviewer 2, Comment 2.4"]
    assert items[0].auto_id and not items[3].auto_id
    assert items[0].comment == "The sample size is not stated."
    assert items[5].response == ""
    # The % comment that mentions "now reads" is not part of any item.
    assert all("ignored" not in (it.response or "") for it in items)


def test_comment_heading_styles():
    text = """
## Reviewer 2, Comment 3
Too long.

Response: Shortened.

**R1.2:** Typo.

Reply: Fixed.

Point 4 (minor). Units.

Answer: Added.

**Comment 5.** Something.

Our response: Done.

R3C2: Another.

Response: Yes.

## Associate Editor
Comment 1: Please shorten.

Response: Shortened.
"""
    items = parse_letter(text, "markdown")
    assert [it.label for it in items] == [
        "Reviewer 2, Comment 3", "Reviewer 1, Comment 1.2", "Comment 4", "Comment 5",
        "Reviewer 3, Comment 3.2", "Associate editor, Comment 1"]
    assert [it.comment for it in items] == ["Too long.", "Typo.", "Units.", "Something.", "Another.",
                                            "Please shorten."]
    assert [it.response for it in items] == ["Shortened.", "Fixed.", "Added.", "Done.", "Yes.", "Shortened."]


def test_prose_that_mentions_a_comment_is_not_a_heading():
    text = """### Comment 1
> Please clarify.

Response: As noted in Comment 2 above, we clarified this.
Comment 2 is answered below.
Reviewer 2 asked a similar question.
"""
    items = parse_letter(text, "markdown")
    assert len(items) == 1
    assert "Reviewer 2 asked" in items[0].response


def test_latex_section_headings_and_bold_labels():
    tex = r"""\begin{document}
\section*{Response to Reviewer 1}
\noindent\textbf{Comment 1.1:} The method is unclear about $\alpha$.

\noindent\textbf{Response:} Thank you. Section~3.2 (page~4, lines~88--90) now reads:
\begin{quote}
We set the significance level to $\alpha = 0.05$ following \citet{smith2020}.
\end{quote}
\subsection*{Comment 1.2}
\begin{comment}
Typo.
\end{comment}
\begin{reply}
Corrected.
\end{reply}
\end{document}
"""
    a, b = parse_letter(tex, "latex")
    assert a.label == "Reviewer 1, Comment 1.1"
    assert a.comment == r"The method is unclear about $\alpha$."
    assert roles(a) == [("new", "We set the significance level to $\\alpha = 0.05$ following \u2026 .")]
    assert {r.text for r in a.quotes[0].refs} == {"page 4", "lines 88-90", "Section 3.2"}
    assert (b.label, b.comment, b.response) == ("Reviewer 1, Comment 1.2", "Typo.", "Corrected.")


def test_unsplit_item_is_not_guessed():
    text = """**Comment 4.** The sentence now reads "this was written by the reviewer, not the authors".
We think the authors should change it.

Revised text: This explicit text is trusted anyway.
"""
    (item,) = parse_letter(text, "markdown")
    assert item.response is None
    assert roles(item) == [("new", "This explicit text is trusted anyway.")]


def test_leading_blockquote_is_the_comment():
    text = """### Comment 1
> The reviewer's words, "which now reads like this quoted part", span
> two lines.

We added: "The authors' new sentence is here."
"""
    (item,) = parse_letter(text, "markdown")
    assert item.comment.startswith("The reviewer's words")
    assert roles(item) == [("new", "The authors' new sentence is here.")]


def test_no_items_without_markers():
    assert parse_letter("Dear editor,\n\nThank you.\n", "markdown") == []


# --- quoted passages ------------------------------------------------------------------------


def _quotes(response, fmt="markdown"):
    body = f"### Comment 1\n> Comment.\n\nResponse: {response}\n" if fmt == "markdown" else \
        f"\\begin{{comment}}C.\\end{{comment}}\n\\begin{{reply}}\n{response}\n\\end{{reply}}\n"
    (item,) = parse_letter(body, fmt)
    return roles(item)


def test_now_reads_and_has_been_changed_to():
    assert _quotes('The sentence now reads: "Alpha beta gamma delta."') == [("new", "Alpha beta gamma delta.")]
    assert _quotes('It has been changed to \u201cAlpha beta gamma delta.\u201d') == [
        ("new", "Alpha beta gamma delta.")]
    assert _quotes('It was revised to read "Alpha beta gamma delta."') == [("new", "Alpha beta gamma delta.")]


def test_changed_a_to_b_and_arrow():
    assert _quotes('We changed "old words here" to "new words here".') == [
        ("old", "old words here"), ("new", "new words here")]
    assert _quotes('We replaced the phrase "old words here" with "new words here".') == [
        ("old", "old words here"), ("new", "new words here")]
    assert _quotes('"old words here" has been changed to "new words here".') == [
        ("old", "old words here"), ("new", "new words here")]
    assert _quotes('"old words here" \u2192 "new words here"') == [
        ("old", "old words here"), ("new", "new words here")]


def test_added_removed_and_previously_read():
    assert _quotes('We have added a sentence (p. 3): "Alpha beta gamma delta."') == [
        ("new", "Alpha beta gamma delta.")]
    assert _quotes('The sentence "Alpha beta gamma delta." has been added.') == [
        ("new", "Alpha beta gamma delta.")]
    assert _quotes('The sentence "Alpha beta gamma delta." has been removed.') == [
        ("old", "Alpha beta gamma delta.")]
    assert _quotes('It previously read "Alpha beta gamma delta."') == [("old", "Alpha beta gamma delta.")]


def test_quotes_without_a_trigger_phrase_are_ignored():
    assert _quotes('As the reviewer says, "the claim is too strong". We agree.') == []
    # A quote in a later sentence is not tied to "we added".
    assert _quotes('We added a paragraph on robustness. The reviewer wrote "this is a quote here".') == []


def test_markdown_italics_and_blockquote_after_trigger():
    assert _quotes("The text now reads *Alpha beta gamma delta epsilon.*") == [
        ("new", "Alpha beta gamma delta epsilon.")]
    text = "### Comment 1\n> C.\n\nResponse: The paragraph now reads as follows:\n\n> Alpha beta\n> gamma delta.\n"
    (item,) = parse_letter(text, "markdown")
    assert roles(item) == [("new", "Alpha beta gamma delta.")]


def test_latex_quote_styles():
    assert _quotes(r"It now reads ``Alpha beta gamma delta.''", "latex") == [("new", "Alpha beta gamma delta.")]
    assert _quotes(r"We have added \textit{Alpha beta \emph{gamma} delta.}", "latex") == [
        ("new", "Alpha beta gamma delta.")]
    assert _quotes(r"We replaced \emph{old words here} with \emph{new words here}.", "latex") == [
        ("old", "old words here"), ("new", "new words here")]
    assert _quotes("It now reads:\n\\begin{quotation}\nAlpha beta gamma delta.\n\\end{quotation}", "latex") == [
        ("new", "Alpha beta gamma delta.")]


def test_markdown_convention():
    text = """### Comment 1
> C.

Response: Done.

**Revised text (page 5, lines 120-125):**
> First new line
> second new line.

Original text: The old sentence that was removed.

```revised p. 6
A fenced new passage.
```

```original
A fenced old passage.
```
"""
    (item,) = parse_letter(text, "markdown")
    assert roles(item) == [("new", "First new line second new line."),
                           ("old", "The old sentence that was removed."),
                           ("new", "A fenced new passage."), ("old", "A fenced old passage.")]
    assert {r.text for r in item.quotes[0].refs} == {"page 5", "lines 120-125"}
    assert {r.text for r in item.quotes[2].refs} == {"p. 6"}


def test_latex_convention():
    tex = r"""\begin{comment}C.\end{comment}
\begin{reply}
Done. \location{p.~5, lines 120--125}
\begin{revised}[p.~4]
A new passage in an environment.
\end{revised}
\revised{A new passage in a macro.}
\original[p. 3]{An old passage in a macro.}
\begin{original}
An old passage in an environment.
\end{original}
\textbf{Revised text:} ``A labelled passage.''
\end{reply}
"""
    (item,) = parse_letter(tex, "latex")
    assert roles(item) == [("new", "A new passage in an environment."), ("new", "A new passage in a macro."),
                           ("old", "An old passage in a macro."), ("old", "An old passage in an environment."),
                           ("new", "A labelled passage.")]
    assert [r.text for r in item.quotes[0].refs] == ["p. 4"]
    assert {r.text for r in item.quotes[1].refs} == {"p. 5", "lines 120-125"}


def test_html_comments_in_markdown_are_ignored():
    text = "<!-- ### Comment 9\nResponse: hidden -->\n### Comment 1\n> C.\n\nResponse: Shown.\n"
    (item,) = parse_letter(text, "markdown")
    assert item.label == "Comment 1"


# --- LaTeX to text --------------------------------------------------------------------------


def test_latex_to_text_markup():
    src = (r"Na\"ive caf\'e~\textbf{bold} \emph{it} \added[id=R1]{new words}\deleted{old words} "
           r"\replaced{kept}{dropped} \textcolor{red}{red text} 50\% \href{http://x}{link} "
           r"{\color{blue} blue} \footnote{note} \cite{a,b} \ref{fig:1} $x^2$ % comment")
    assert tokens(latex_to_text(src)) == ["naive", "cafe", "bold", "it", "new", "words", "kept", "red", "text",
                                          "50", "link", "blue", "note"]


def test_citation_keys_are_kept_without_spaces():
    out = latex_to_text(r"see \citep[p.~3]{smith2020, jones2021} and Fig.~\ref{fig:map}", ref_mark=REF_MARK)
    assert REF_MARK + "cite:smith2020,jones2021\ue003" in out
    assert REF_MARK + "ref:fig:map\ue003" in out


def test_latex_to_text_environments():
    src = r"""\begin{figure}[t]\centering\includegraphics[width=\linewidth]{a.pdf}
\caption{A caption.}\label{fig:a}\end{figure}
\begin{equation} E = mc^2 \end{equation}
\begin{tabular}{lcr} a & b \\ \hline \end{tabular}
\begin{tikzpicture}\node {hidden};\end{tikzpicture}"""
    assert tokens(latex_to_text(src)) == ["a", "caption", "a", "b"]


def test_input_files_are_spliced(tmp_path):
    (tmp_path / "sec").mkdir()
    (tmp_path / "sec" / "intro.tex").write_text("Intro text % hidden\n", encoding="utf-8")
    main = tmp_path / "main.tex"
    main.write_text("\\begin{document}\n\\input{sec/intro}\nMain text.\n\\end{document}\n", encoding="utf-8")
    assert tokens(latex_to_text(read_tex(main))) == ["intro", "text", "main", "text"]


def test_normalisation_of_spaces_quotes_ligatures_and_accents():
    nbsp, em, ideo = "\u00a0", "\u2003", "\u3000"
    a = tokens(f"The{nbsp}e\ufb03cient{em}na\u00efve{ideo}model \u2014 \u201cquoted\u201d [12]")
    assert a == ["the", "efficient", "naive", "model", "quoted"]


def test_words_between_we_and_the_verb():
    assert _quotes('We agree and have removed the sentence "The effect is universal across climates."') == [
        ("old", "The effect is universal across climates.")]
    assert _quotes('We agree and have added: "Alpha beta gamma delta."') == [("new", "Alpha beta gamma delta.")]
    assert _quotes('We have clarified this in Section 2 (lines 3-4): "Alpha beta gamma delta."') == [
        ("new", "Alpha beta gamma delta.")]
    assert _quotes('We have therefore revised the paragraph as follows: "Alpha beta gamma delta."') == [
        ("new", "Alpha beta gamma delta.")]


def test_reviewer_quotes_after_we_are_not_taken():
    # Without a colon, the quote after "corrected" or "clarified" may be the old wording.
    assert _quotes('We corrected "teh results are here" in the abstract.') == []
    assert _quotes('We agree and have clarified the issue raised in "the second comment of the reviewer".') == []
    assert _quotes('We agree with the reviewer that "the effect is overstated here".') == []
    assert _quotes('The reviewer notes "the claim is too strong here"; we have revised the discussion.') == []


def test_labelled_quote_stops_at_the_next_label():
    text = """**Comment 1:** C.

**Response:** We removed the claim.
Original text: We believe the effect is universal across all climates.
Location: page 2, lines 10-11
Revised text: Our results are limited to one summer and one city.
Location: p. 3
Response to the editor: thanks.
"""
    (item,) = parse_letter(text, "markdown")
    assert roles(item) == [("old", "We believe the effect is universal across all climates."),
                           ("new", "Our results are limited to one summer and one city.")]
    assert [r.text for r in item.quotes[0].refs] == ["page 2", "lines 10-11"]
    assert [r.text for r in item.quotes[1].refs] == ["p. 3"]


def test_comment_without_response_in_a_labelled_letter():
    text = """**Comment 2.4:** First.

**Response:** Done.

**Comment 2.5:** This comment was never answered.
**Comment 2.6:** Last.

**Response:** Done too.
"""
    items = parse_letter(text, "markdown")
    assert [(it.comment_id, it.response, it.no_response_label) for it in items] == [
        ("2.4", "Done.", False), ("2.5", "", True), ("2.6", "Done too.", False)]


def test_bold_labels_without_punctuation():
    md = """## Reviewer 1

**Comment 1.1** Please state the sample size.

**Response 1.1** We added: "We collected many records from rooftop stations."

**Reviewer 1, Comment 2** Shorten it.

Reply 1.2: Done.

__Comment 3__ Third.

**Answer 3:** Yes.
"""
    items = parse_letter(md, "markdown")
    assert [(it.label, it.comment, it.response) for it in items] == [
        ("Reviewer 1, Comment 1.1", "Please state the sample size.",
         'We added: "We collected many records from rooftop stations."'),
        ("Reviewer 1, Comment 2", "Shorten it.", "Done."),
        ("Reviewer 1, Comment 3", "Third.", "Yes.")]
    assert roles(items[0]) == [("new", "We collected many records from rooftop stations.")]
    tex = r"""\begin{document}
\section*{Reviewer 1}
\textbf{Comment 1.1} Please state the sample size.

\textbf{Response 1.1} Done.

{\bf Comment 1.2} Shorten it.

\textbf{Reply} Shortened.
\end{document}
"""
    assert [(it.label, it.comment, it.response) for it in parse_letter(tex, "latex")] == [
        ("Reviewer 1, Comment 1.1", "Please state the sample size.", "Done."),
        ("Reviewer 1, Comment 1.2", "Shorten it.", "Shortened.")]


def test_bold_prose_is_not_a_label():
    md = "### Comment 1\n> C.\n\nResponse: Done.\n\n**Comment 2 of the reviewer was helpful** and we thank them.\n"
    assert len(parse_letter(md, "markdown")) == 1


def test_lineno_commands_and_footnotes():
    assert tokens(latex_to_text(r"A \linelabel{x}sentence\linelabel{y} as on line~\lineref{x}.")) == [
        "a", "sentence", "as", "on", "line"]
    text = latex_to_text(r"Readings were corrected\footnote{Weekly comparisons.} before use.", footnotes_last=True)
    assert tokens(text) == ["readings", "were", "corrected", "before", "use", "weekly", "comparisons"]
