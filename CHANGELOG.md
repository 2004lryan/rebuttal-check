# Changelog

## Unreleased

- Compare the numbers inside formulas and the keys of citations. A quote with `$0.91$` where the manuscript has `$0.84$`, or `\cite{jones2021}` where it has `\cite{smith2009}`, was `ok` and is now `wording differs`, with both values shown. Old text whose formula now has another number is no longer reported as still present.
- A macro of the authors' own in the running text, such as `\nTrain{}`, may stand for the number or short words that the letter has in its place.

## 0.1.0 (2026-12-18)

- First release: reads a response letter in LaTeX or Markdown, splits it into reviewer comments and responses, and finds the passages the responses quote as new or removed text, with their page, line and section references.
- Checks against the revised manuscript as LaTeX source and/or PDF: quoted new text present (word for word after normalisation, otherwise the closest passage with a similarity score), quoted old text gone (optionally confirmed in the original manuscript), cited pages, cited lines when the PDF has lineno line numbers (one or two columns, also every N lines), and an answer to every comment. Citations and cross-references in the source may stand for their printed form ("Smith et al. (2020)", "Figure 1"); a quote may run over a page break with footnotes and floats; repeated passages are judged at the cited occurrence. LaTeX sources are read with their `\input`, `\include`, `\import` and `\subimport` files; missing files are reported.
- Command line with text, Markdown and JSON output, and a composite GitHub Action.
