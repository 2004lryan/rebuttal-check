# rebuttal-check

When you revise a paper, the response letter says what changed: "the sentence now reads ...",
"we added ... (page 5, lines 120-125)", "we removed ...". Sometimes the final manuscript was not
changed, was changed to different wording, or the page and line numbers point somewhere else.
Second-round reviewers notice. `rebuttal-check` reads the response letter and checks each claim
against the revised manuscript (LaTeX source and/or PDF), on your own machine and in CI.

It is for authors (and co-authors checking each other's work) before a revision goes back to the
journal or conference. It does not write the letter and it does not judge whether a response is
convincing.

For every reviewer comment it reports one of:

| Status | Meaning |
|---|---|
| `ok` | The quoted new text is in the manuscript, at the cited page and lines when those could be checked. |
| `missing` | The quoted new text is not in the manuscript, and nothing close enough is either. |
| `wording differs` | Not word for word, but a passage at least 80 % similar is; or the words are there with another number in a formula, another sign or comparison, or another citation. The closest passage and the differences are shown. |
| `old text still present` | Text the letter says was removed or replaced is still in the manuscript. |
| `wrong page` | The new text is on a different page than cited, or at different lines (when the PDF has line numbers). |
| `no response` | The comment has an empty response (or only "TODO", "TBD", ...). |
| `not checkable` | Nothing in the response could be checked reliably, e.g. "we shortened the discussion" with no quoted text. |

The exit code is 1 when any item is `missing`, `wording differs`, `old text still present`,
`wrong page` or `no response`, so it can fail a CI job.

## Install

```sh
pipx install rebuttal-check     # or: pip install rebuttal-check
```

Python 3.10 or newer. The only dependency is pdfminer.six (for reading PDFs). Files are read
locally and never uploaded anywhere.

## Use

```sh
rebuttal-check response.md --revised paper.tex                 # LaTeX source only
rebuttal-check response.tex --revised main.tex paper.pdf       # source and PDF (pages, lines)
rebuttal-check response.md --revised paper.pdf --original old.pdf
rebuttal-check response.md --revised paper.pdf --format markdown -o report.md
rebuttal-check response.md --parse-only                        # show how the letter was read
```

| Option | Default | Meaning |
|---|---|---|
| `-r`, `--revised FILE ...` | | The revised manuscript: one or more `.tex` files (in order; `\input`, `\include`, `\import` and `\subimport` are followed, and an included file that cannot be found is reported as a warning) and/or one PDF. |
| `--original FILE ...` | | The original manuscript. Confirms that quoted old text was there before and notes new text that was already there. |
| `-f`, `--format` | `text` | `text`, `markdown` (a table, e.g. for a pull request comment) or `json`. |
| `-o`, `--output FILE` | | Write the report to a file. |
| `--letter-format` | `auto` | `latex` or `markdown`; by default `.tex` files are LaTeX and everything else Markdown. |
| `--similarity X` | 0.8 | From this similarity on, a near miss is `wording differs` rather than `missing`. |
| `--min-words N` | 4 | Quotes with fewer words are too short to locate reliably and are not checked. |
| `--page-offset N` | 0 | PDF page = cited page + N, for a PDF with a cover page or other front matter. |
| `--line-tolerance N` | 1 | Accept line references that are off by up to N lines. |
| `--strict` | | Also exit 1 when an item is `not checkable`. |
| `--parse-only` | | Print the comments, responses, quotes and references found in the letter as JSON, without checking. |

Exit codes: 0 all checked items are fine, 1 something failed, 2 a file could not be read or the
letter has no recognisable comments.

## Example

Copy this into a shell; it writes a tiny manuscript and response letter and checks them:

```sh
mkdir rebuttal-demo && cd rebuttal-demo
cat > revised.tex <<'EOF'
\documentclass{article}
\begin{document}
\section{Methods}
We collected 1{,}204 hourly temperature records from 36 rooftop stations.
The stations were calibrated against a reference thermometer before deployment.

\section{Discussion}
Our results are limited to one summer and one city.
We believe the effect is universal across all climates.
\end{document}
EOF
cat > response.md <<'EOF'
## Reviewer 1

**Comment 1.1:** Please state the sample size.

**Response:** Done. The sentence now reads: "We collected 1,204 hourly temperature records
from 36 rooftop stations."

**Comment 1.2:** How were the stations calibrated?

**Response:** We added: "The stations were carefully calibrated against a reference thermometer
before deployment."

**Comment 1.3:** The claim of universality is not supported.

**Response:** We agree and removed it.

Original text: We believe the effect is universal across all climates.

**Comment 1.4:** Please discuss wind.

**Response:** TODO
EOF
rebuttal-check response.md --revised revised.tex
```

Output (exit code 1):

```
response.md against revised.tex: 4 item(s), 1 ok, 3 failed

ok                      Reviewer 1, Comment 1.1  (letter line 3)
                        - new text found: "We collected 1,204 hourly temperature records from 36
                            rooftop stations."
WORDING DIFFERS         Reviewer 1, Comment 1.2  (letter line 8)
                        - [wording differs] new text "The stations were carefully calibrated against
                            a reference thermometer before deployment." is not in the manuscript
                            word for word (similarity 0.95)
                            closest passage: "The stations were calibrated against a reference
                            thermometer before deployment"
                            differences: "carefully" not in manuscript
OLD TEXT STILL PRESENT  Reviewer 1, Comment 1.3  (letter line 13)
                        - [old text still present] old text is still in the manuscript: "We believe
                            the effect is universal across all climates."
NO RESPONSE             Reviewer 1, Comment 1.4  (letter line 19)
                        - [no response] the comment has no response
```

Note that `1,204` in the letter matches `1{,}204` in the source: both sides are compared as plain
words. Give the compiled PDF as well (`--revised revised.tex revised.pdf`) to also check page
references, and line references if the PDF was compiled with line numbers.

## Letters it can read

### Comments and responses

A new item starts at a line that begins with a comment label: as a heading, in bold (also
`**Comment 1.1** Please ...` or `\textbf{Comment 1.1} Please ...` with no punctuation), or as
plain text followed by `:` or `.`:

- `Comment 1.2`, `Point 3`, `Remark 4`, `Question 2`, `Issue 1`, `Concern 5`
- `Reviewer 2, Comment 3`, `Referee 1 Point 4`
- `R1.2`, `R1-2`, `Rev1.2`, `R1C2`

Reviewer sections are headings such as `## Reviewer 2`, `\section*{Response to Reviewer 1}`,
`Referee B`, `Editor` or `Associate Editor`.

Inside an item, the response starts at a line beginning with `Response:`, `Reply:`, `Answer:`,
`Our response:` or `Authors' response:`, also numbered (`Response 1.1:`) or in bold without the
colon (`**Response 1.1** We ...`). In Markdown, a comment quoted as a
`> blockquote` at the top of the item is also understood; everything after it is the response.
In LaTeX, comment and response environments are recognised:

```latex
\begin{comment}[1.2] ... \end{comment}          % also: reviewercomment, revcomment, point, ...
\begin{reply} ... \end{reply}                   % also: response, answer, authorresponse, ...
```

When the tool cannot tell the comment from the response, the item is `not checkable` and only the
explicit markers below are used, never phrases that may be the reviewer's own words. In a letter
that marks most responses with a label or a reply environment, a comment that runs into the next
comment without one is reported as `no response`.

### Marking changes explicitly (recommended)

Quoted text found by phrases (see below) is a heuristic. To be sure every change is checked,
mark it. In Markdown:

````markdown
**Revised text (p. 5, lines 120-125):**
> The new sentence as it appears in the manuscript.

Original text: The sentence as it was before.

```revised p. 6
A passage in a fenced block.
```
````

Labels: `Revised text:`, `New text:`, `Added text:`, `Changed to:`, `Now reads:` for new text;
`Original text:`, `Old text:`, `Previous text:`, `Removed text:` for old text. The text follows on
the same line, in the next paragraph, a blockquote or a fenced block, and ends at a blank line or
the next label. `Location: p. 5, lines 3-4` on the line right after a quote belongs to that quote;
elsewhere it applies to the whole response.

In LaTeX, the same with environments (and the same labels as in Markdown). These definitions
print them as quotes; copy them into the letter's preamble or use your own:

```latex
\newenvironment{reviewercomment}{\par\medskip\noindent\itshape}{\par}
\newenvironment{reply}{\par\smallskip\noindent\textbf{Response:}\ }{\par}
\newenvironment{revised}[1][]{\begin{quote}\textbf{Revised text\ifx\relax#1\relax\else\ (#1)\fi:}\ }{\end{quote}}
\newenvironment{original}[1][]{\begin{quote}\textbf{Original text\ifx\relax#1\relax\else\ (#1)\fi:}\ }{\end{quote}}
\newcommand{\location}[1]{\textbf{Location:} #1}

\begin{reviewercomment}[1.1] Please state the sample size. \end{reviewercomment}
\begin{reply}
Done. \begin{revised}[p.~1, lines 2--3] We collected 1{,}204 records. \end{revised}
\end{reply}
```

`\newtext{...}` and `\oldtext{...}` (with an optional `[location]`) are read the same way as the
environments, for letters that prefer commands.

### Recognised phrases

Without explicit markers, a quoted passage counts only when a phrase in the response ties it to
the manuscript, within the same sentence:

- new text: "now reads", "reads as follows", "has been changed / revised / rewritten to", "was
  replaced by", "we (have) added / inserted", "has been added", "as follows", ...
- new text after a colon, "as follows" or "to read" only: "we revised / rewrote / rephrased /
  corrected / clarified / expanded ..." (without the colon the quote may be the old wording).
- old text: "previously read", "the original sentence was", "we removed / deleted", "has been
  removed", ...
- between "we" and the verb a few words are allowed: "we agree and have removed", "we have now
  also added", "we have therefore revised ... as follows:".
- pairs: changed "A" to "B", replaced "A" with "B", "A" has been changed to "B", "A" -> "B".

Quotes can be `"..."`, `“...”`, ` ``...'' `, `\textit{...}`, `\emph{...}`, a `quote` or
`quotation` environment, Markdown italics, or a blockquote after a line ending in a colon. A quote
that no phrase points at (for example the reviewer's words repeated in the response) is ignored.

References are read from the same sentence (or the label): `page 5`, `p. 5`, `pp. 5-6`,
`lines 120-125`, `l. 12`, `ll. 3-9`, `Section 3.2`, `Sec. 2`, `§4.1`, `Appendix B`. Without
a reference next to the quote, all page and line references in the response apply.

## How the checks work

- **Text is compared as words.** LaTeX formatting commands keep their text; comments,
  `\label`, figures' file names, tables' column specs, TikZ pictures and `\deleted{}` (changes
  package) disappear. Case, punctuation, spacing (including non-breaking and full-width spaces),
  ligatures and accents do not matter, and numeric citations like `[12]` are ignored.
  Signs and comparison symbols do matter (see below).
- **Math, citations and cross-references** in a quote (`$...$`, `\cite{}`, `\ref{}`) may stand
  for up to eight words of a PDF or of the source, or more when the formula itself is longer.
- **Numbers in formulas are compared** in full and in order, also with a number in plain text:
  `$0.91$` in the letter does not pass for `$0.84$`, `0.84` or a printed 0.84, `0.5` does not
  pass for `$5$`, nor `(2, 57)` for `$(57, 2)$`. `1{,}204` and `1204`, `1/2` and
  `\frac{1}{2}`, `5-10` and `\numrange{5}{10}` are the same there. It does not matter which part is
  a formula: `$R^2$ = 0.81` is the same as `$R^2 = 0.81$`. A command the tool does not know, such
  as your own `\nTrain`, may stand for any number that only the letter has: "on 500 images" passes
  for `on \nTrain{} images`, but "We used 12 CNN models" not for `We used 15 \cnn{} models`. The
  limitations list what is not compared.
- **These notations are the same** in formulas and in plain text: `.05` and `0.05`; `1e-4`,
  `10^-4`, `10⁻⁴`, `$10^{-4}$`, `$1\times10^{-4}$` and `\num{1e-4}`; `m²`, `m^2`, `m$^2$` and
  `m\textsuperscript{2}`; `CO₂`, `CO2`, `CO$_2$` and `CO\textsubscript{2}`. Against a PDF, see
  the limitations.
- **Signs and comparisons are compared**, in formulas and in plain text: `-0.35` does not pass for
  `0.35`, `$10^{-3}$` for `$10^{3}$`, or `p < 0.05` for `p > 0.05` or `p = 0.05`. `-`, `−` and
  `$-$`, or `<=`, `≤` and `\leq`, are the same symbol. A dash that may be a hyphen or a range
  (`5-10`, `COVID-19`) is not taken for a sign, and a comparison that only one side has is not
  reported. In a range joined by a dash, the sign of the upper bound is therefore not compared:
  `$-4.6$--$0.4$` passes for `$-4.6$--$-0.4$`. Write "to" or brackets, as in `$-4.6$ to $-0.4$`.
- **Intervals**: two integers in brackets are compared when the words before them show that they
  are values, as in "confidence interval of [12, 15]", "scaled to [0, 1]" or "= [2, 40]".
  Otherwise they are taken for a citation and ignored.
- **Citation keys are compared** when the letter and the source both have a citation command at the
  same place: `\cite{jones2021}` does not pass for `\cite{smith2009}`. The order of the keys does
  not matter. Another key may go unnoticed when a symbol such as `$\alpha$` or a macro of your own
  stands a few short words from the citation, and when a PDF is given too (see the next item). A
  citation that only one side has is not reported, nor is another page in `\cite[p. 5]{}`.
- **Citations and cross-references in the LaTeX source** (`\citet`, `\citep`, `\ref`, `\autoref`,
  `\cref`, ...) may stand for up to eight words of a quote that look like their printed form:
  "Figure 1", "Section 2", "Eq. 3" for a cross-reference; author names, "et al.", "and" and
  years for a citation. A name or year in the quote must appear in the citation key when the
  keys contain names and years, so "Jones et al. (2021)" does not pass for `\citet{smith2020}`.
  Math in the source, or a macro of your own without arguments, may stand for up to eight short
  words with the same numbers. When a PDF is given too and
  the quote is in the PDF word for word, the item is `ok` even if the source did not match. When
  the source has the same words with another value, the PDF must show the quoted value itself;
  a citation key never shows there, so another key passes.
- **Footnotes**: in the source, footnote text is moved to the end (a PDF prints it at the foot of
  the page), so a quote that runs over a footnote mark still matches; in a PDF, superscript
  footnote marks and citation numbers are ignored.
- **Near misses** are found by comparing the quote with the most similar passage of the
  manuscript (difflib). From `--similarity` (0.8) on the item is `wording differs`.
- **Old text** is reported when it occurs word for word anywhere except inside the matching new
  text (so changing "the model was fitted" to "the model was fitted by least squares" is not a
  false alarm).
- **Pages** come from the PDF (pdfminer.six). Words hyphenated across a line or page break are
  joined. A quote that runs over a page break may skip up to 150 words there (the footnotes at
  the foot of the page, the running header, a table or figure at the top of the next page),
  after at least three matching words near the end of the page.
- **Repeated passages**: when the quoted text occurs more than once, the occurrence on the cited
  page and lines (or the nearest one) is judged.
- **Line numbers** are only used when the PDF prints them in a column, as the lineno package
  does: numbers counting up by a constant step, about one line apart, standing beside text
  lines. A column in the left or right margin (outside the document's text block) must not be
  crossed by any text of its page. A column inside the text block (the gutter of a two-column
  page) must not be crossed near its numbers, must run along a good part of the page and must
  have text close by on both sides. This rules out section numbers and numbered table columns,
  also on a page that holds only a table. Each text line takes the number of the nearest column
  on the side where its numbers are printed, so in two-column layouts the right column uses the
  numbers in the gutter. With `\modulolinenumbers[N]`, lines between two printed numbers are
  counted only where the two numbers are exactly N regular lines apart. When a line has no
  number beside it, its line references are reported as "not checked", never guessed. Tested
  against pdflatex output: one column with numbers on the left and on the right
  (`\usepackage[right]{lineno}`), two columns at 10 and 11 pt, every fifth line numbered, and
  pages with a numbered table.
- **Section references** are listed but not checked.

## Pair it with latexdiff

[latexdiff](https://ctan.org/pkg/latexdiff) marks up the differences between the original and the
revised LaTeX source, which many journals want as a "tracked changes" PDF. It shows what changed,
but not whether the response letter describes those changes correctly. Run both: latexdiff for
the marked-up manuscript, rebuttal-check for the letter. Give rebuttal-check the clean revised
source or PDF, not the latexdiff output (whose deleted text would still be found).

## GitHub Actions

```yaml
- uses: 2004lryan/rebuttal-check@v0
  with:
    letter: response/response.tex
    revised: paper/main.tex build/main.pdf
    args: --original submitted/main.pdf --strict
```

## Python

```python
from rebuttal_check import Settings, check_items, load, read_letter

items = read_letter("response.md")
for result in check_items(items, load(["revised.tex"]), settings=Settings(similarity=0.85)):
    print(result.status, result.item.label, [f.message for f in result.findings])
```

## Limitations

- The letter parser is heuristic. Letters that number comments only through `\item` in a list,
  or interleave comment and response without any label, are not split; check with
  `--parse-only`, and use the explicit markers above when in doubt.
- Paraphrased claims ("we added a paragraph on wind") cannot be checked; such items are
  `not checkable`.
- PDF text extraction depends on the PDF. A table, figure or footnote that falls inside a quoted
  passage other than at a page break (as described above), or a page break whose quote also
  differs in wording, can turn a correct item into `wording differs` or even `missing`, because
  the float's words are mixed into the passage. Giving the LaTeX source as well avoids this for
  the text check. Scanned PDFs have no text.
- PDF text extraction can also put a formula a line or two away from its place. When nothing stands in
  its place in the PDF, a formula with the same numbers nearby on the page counts as found.
- Citation keys that carry no names or years (`ref12`) cannot catch a wrong author or year in a
  quote checked against LaTeX source only; give the PDF as well. Conversely, a correct quote
  that names co-authors missing from the key ("Smith and Jones (2020)" for `\citet{smith2020}`)
  only passes when the PDF is given.
- Page numbers are PDF page numbers (use `--page-offset` if the printed numbers differ). Line
  numbers are only checked on pages where a line-number column is found; lineno sometimes prints
  a paragraph's last number next to a float instead of the line, which then has no number. With
  `\modulolinenumbers`, lines next to a heading, float or display, where the spacing is not
  regular, have no number.
- A comment left out of the letter altogether (a gap in the numbering) is not detected; only the
  comments that are in the letter are checked.
- With `--original`, new text that was already in the original manuscript only gets a note; the
  item is not failed for it.
- In a formula, `$\alpha = 0.05$` and `$\beta = 0.05$` are not told apart, and neither are `$A - B$`
  and `$A + B$`: letters and the operators between them are not compared.
- An interval of two integers that no such words introduce, as in "ages [18, 65] were included",
  is ignored like a citation when neither side writes it as a formula. Decimal numbers in brackets
  are compared.
- Against a PDF, the superscripts, subscripts, fractions and bracketed integers of a formula, such
  as `$[2, 40]$`, are not compared, because PDF text does not show reliably where they belong. A
  raised number that the letter has in plain text, such as `m²`, `10⁻⁴` or `3e-4` for a printed
  3 × 10⁻⁴, is often missing from the PDF text, and the quote is then reported. Give the LaTeX
  source as well.
- Numbers, formulas and macros of your own in a row, with no words between them, can be read in more
  than one way; a changed number there may pass.
- Checking takes longer the more formulas there are. On a laptop, 60 quotes against a source of 12,000
  words take about a second when up to a fifth of the words are numbers, formulas or citations, and 10
  to 20 seconds when half of them are. Long quotes with almost no words between the formulas can take
  minutes.
- `--0.84` in LaTeX, with two hyphens for a minus, may be a dash, so it also passes for `0.84`.
- `$x^2$` passes for `$x_2$`: a superscript and a subscript are not told apart.
- The keys of cross-references are not compared: `\ref{fig:a}` passes for `\ref{fig:b}`.
- Units written as commands in the source are not compared with the letter's. In a LaTeX letter,
  `\SI{12}{\square\metre}` and `\qty{12}{\kilogram}` are read as `12 m^2` and `12 kg`, but a unit with
  `\per`, a Greek letter or a command the tool does not know may stand for any unit.
- A letter with its own bibliography may use other citation keys than the manuscript for the same
  papers; such quotes are reported as `wording differs` with both keys.
- Section references are not checked.

## Related tools

- [rejoinderoo](https://github.com/andreas-bauer/rejoinderoo) creates a response letter (LaTeX or
  Typst) from a CSV or Excel file of comments and responses.
- [latex-response-reviewers](https://github.com/firefly-cpp/latex-response-reviewers) (on CTAN as
  `jourrr`) is a LaTeX template for response letters.
- [latexdiff](https://ctan.org/pkg/latexdiff) marks up differences between two LaTeX files.

None of these read the response letter and check it against the manuscript; rebuttal-check can be
used with any of them.

## Development

```sh
python -m pip install -e ".[test]"
python -m pytest
```

Most test PDFs are built on the fly with reportlab: manuscripts with and without lineno-style
line numbers, two-column pages, hyphenation across lines and pages, a quote across a page break
with a footnote and a table. `tests/data` also holds manuscripts compiled by pdflatex with lineno:
one column with numbers on the left or right, two columns at 10 and 11 pt, every fifth line
numbered, with natbib citations, `\autoref`, a footnote, a numbered table and a repeated
sentence. Their `.aux` files give the true line numbers of `\linelabel` marks, and the `.tex`
files rebuild them. Letters that the tool misreads (with a description of their layout) are
especially welcome as bug reports.

## License

MIT
