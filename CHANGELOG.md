# Changelog

## Unreleased

- Compare the numbers inside formulas and the keys of citations. A quote with `$0.91$` where the manuscript has `$0.84$`, or `\cite{jones2021}` where it has `\cite{smith2009}`, was `ok` and is now `wording differs`, with both values shown. Old text whose formula now has another number is no longer reported as still present.
- A macro of the authors' own in the running text, such as `\nTrain{}`, may stand for the number or short words that the letter has in its place.
- Compare signs and comparison symbols, in formulas and in plain text. `-0.35` for `0.35`, `p < 0.05` for `p > 0.05` and `$10^{-3}$` for `$10^{3}$` were `ok` and are now `wording differs`.
- Accept the same number in another notation, also outside formulas: `p < .05` for `p < 0.05`, and `1e-4` for `10^-4`, `10⁻⁴`, `$10^{-4}$`, `$1\times10^{-4}$` or `\num{1e-4}`. Many of these were `wording differs`.
- Read both numbers of `\numrange{5}{10}`, `\SIrange`, `\qtyrange`, `\nicefrac` and `\sfrac` in the running text. They were run together as `510`.
- Compare intervals such as "a confidence interval of [12, 15]", which were ignored as if they were citations.
- When the source has another value than the quote, a PDF that does not show the value (an exponent, a fraction, an unreadable symbol) no longer makes the item `ok`.
- The closest passage is shown as it is written, with its punctuation: `0.35` instead of `0 35`.

## 0.1.0 (2026-12-18)

- First release: reads a response letter in LaTeX or Markdown, splits it into reviewer comments and responses, and finds the passages the responses quote as new or removed text, with their page, line and section references.
- Checks against the revised manuscript as LaTeX source and/or PDF: quoted new text present (word for word after normalisation, otherwise the closest passage with a similarity score), quoted old text gone (optionally confirmed in the original manuscript), cited pages, cited lines when the PDF has lineno line numbers (one or two columns, also every N lines), and an answer to every comment. Citations and cross-references in the source may stand for their printed form ("Smith et al. (2020)", "Figure 1"); a quote may run over a page break with footnotes and floats; repeated passages are judged at the cited occurrence. LaTeX sources are read with their `\input`, `\include`, `\import` and `\subimport` files; missing files are reported.
- Command line with text, Markdown and JSON output, and a composite GitHub Action.
