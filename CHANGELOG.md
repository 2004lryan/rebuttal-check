# Changelog

## 0.1.0 (unreleased)

- First release: reads a response letter in LaTeX or Markdown, splits it into reviewer comments and responses, and finds the passages the responses quote as new or removed text, with their page, line and section references.
- Checks against the revised manuscript as LaTeX source and/or PDF: quoted new text present (word for word after normalisation, otherwise the closest passage with a similarity score), quoted old text gone (optionally confirmed in the original manuscript), cited pages, cited lines when the PDF has line numbers, and an answer to every comment.
- Command line with text, Markdown and JSON output, and a composite GitHub Action.
