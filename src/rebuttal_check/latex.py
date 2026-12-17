"""Turn LaTeX source into plain text that can be compared with a PDF or another source."""

from __future__ import annotations

import re
from pathlib import Path

_CMD = re.compile(r"\\([A-Za-z@]+\*?|.)", re.S)

# Commands whose arguments are dropped. The number is how many mandatory arguments they take.
_DROP = {
    "label": 1, "includegraphics": 1, "bibliography": 1, "bibliographystyle": 1,
    "usepackage": 1, "documentclass": 1, "RequirePackage": 1, "vspace": 1, "hspace": 1,
    "vskip": 0, "hskip": 0, "addcontentsline": 3, "setlength": 2, "addtolength": 2,
    "setcounter": 2, "addtocounter": 2, "color": 1, "pagecolor": 1, "definecolor": 3,
    "hypersetup": 1, "pagestyle": 1, "thispagestyle": 1, "graphicspath": 1, "input": 1,
    "include": 1, "subfile": 1, "newcommand": 2, "renewcommand": 2, "providecommand": 2,
    "newenvironment": 3, "renewenvironment": 3, "deleted": 1, "sout": 1, "xout": 1, "st": 1,
    "linenumbers": 0, "nolinenumbers": 0, "modulolinenumbers": 0, "maketitle": 0,
    "centering": 0, "raggedright": 0, "raggedleft": 0, "noindent": 0, "indent": 0,
    "clearpage": 0, "newpage": 0, "pagebreak": 0, "nopagebreak": 0, "smallskip": 0,
    "medskip": 0, "bigskip": 0, "hline": 0, "toprule": 0, "midrule": 0, "bottomrule": 0,
    "cline": 1, "cmidrule": 1, "tableofcontents": 0, "appendix": 0, "protect": 0,
    "footnotemark": 0, "phantom": 1, "hphantom": 1, "vphantom": 1, "today": 0,
}
# Citations and cross-references: their printed form (numbers, author-year) is unknown in the source.
_REFS = {
    "cite", "citep", "citet", "citealp", "citealt", "citeauthor", "citeyear", "parencite",
    "textcite", "autocite", "footcite", "nocite", "ref", "eqref", "autoref", "cref", "Cref",
    "pageref", "vref", "nameref", "Autoref", "fullcite", "supercite",
}
# Commands with several arguments of which one is shown: name -> (number of arguments, index kept).
_KEEP_ONE = {"textcolor": (2, 1), "href": (2, 1), "colorbox": (2, 1), "replaced": (2, 0),
             "fcolorbox": (3, 2), "multicolumn": (3, 2), "multirow": (3, 2)}
_SPACE = {",", ";", ":", "!", " ", "\\", "quad", "qquad", "newline", "par", "linebreak",
          "enspace", "thinspace", "\n", "\t", "/"}
_ESCAPES = {"%": "%", "&": "&", "$": "$", "#": "#", "_": "_", "{": "{", "}": "}",
            "textbackslash": "\\", "ldots": "...", "dots": "...", "textendash": "-",
            "textemdash": "-", "ss": "ss", "o": "o", "O": "O", "ae": "ae", "AE": "AE",
            "oe": "oe", "OE": "OE", "aa": "a", "AA": "A", "l": "l", "L": "L", "i": "i",
            "j": "j", "S": "", "P": "", "textregistered": "", "texttrademark": "",
            "copyright": "", "LaTeX": "LaTeX", "TeX": "TeX", "-": ""}
_ACCENTS = {"'", '"', "`", "^", "~", "=", ".", "c", "u", "v", "H", "r", "k", "d", "b", "t"}
_MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*", "multline",
              "multline*", "eqnarray", "eqnarray*", "displaymath", "math", "flalign",
              "flalign*", "alignat", "alignat*", "dmath", "dmath*"}
_SKIP_ENVS = {"tikzpicture", "pgfpicture", "comment", "filecontents", "filecontents*"}
# Environments followed by arguments that are not text: name -> number of mandatory arguments.
_ENV_ARGS = {"tabular": 1, "tabular*": 2, "tabularx": 2, "tabulary": 2, "array": 1,
             "longtable": 1, "minipage": 1, "wrapfigure": 2, "wraptable": 2, "multicols": 1,
             "multicols*": 1, "tabu": 1, "supertabular": 1, "subfigure": 1, "xltabular": 2}


def strip_comments(src: str) -> str:
    """Remove ``%`` comments, keeping every line (so line numbers stay valid)."""
    out = []
    for line in src.split("\n"):
        i = 0
        while i < len(line):
            c = line[i]
            if c == "\\":
                i += 2
                continue
            if c == "%":
                line = line[:i]
                break
            i += 1
        out.append(line)
    return "\n".join(out)


def skip_group(s: str, i: int, open_: str = "{", close: str = "}") -> int:
    """``s[i]`` is ``open_``; return the index just after the matching ``close``."""
    depth = 0
    n = len(s)
    j = i
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if open_ == "[" and c == "{":
            j = skip_group(s, j)
            continue
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return n


def _skip_ws(s: str, i: int) -> int:
    while i < len(s) and s[i] in " \t\n":
        i += 1
    return i


def read_group(s: str, i: int) -> tuple[str | None, int]:
    """Read a ``{...}`` argument at ``i`` (after optional spaces); return (content, next index)."""
    j = _skip_ws(s, i)
    if j < len(s) and s[j] == "{":
        end = skip_group(s, j)
        return s[j + 1:end - 1], end
    return None, i


def read_optional(s: str, i: int) -> tuple[str | None, int]:
    """Read a ``[...]`` argument at ``i`` (after optional spaces)."""
    j = _skip_ws(s, i)
    if j < len(s) and s[j] == "[":
        end = skip_group(s, j, "[", "]")
        return s[j + 1:end - 1], end
    return None, i


def _find_math_end(s: str, i: int, delim: str) -> int:
    j = i
    while j < len(s):
        if s[j] == "\\":
            if s.startswith(delim, j) and delim.startswith("\\"):
                return j
            j += 2
            continue
        if s.startswith(delim, j):
            return j
        j += 1
    return len(s)


def find_env_end(s: str, i: int, env: str) -> tuple[int, int]:
    """Find ``\\end{env}`` after ``i`` (nesting of the same environment is respected).

    Returns (start of ``\\end``, index after it); both are ``len(s)`` when missing.
    """
    pat = re.compile(r"\\(begin|end)\s*\{" + re.escape(env) + r"\}")
    depth = 1
    for m in pat.finditer(s, i):
        depth += 1 if m.group(1) == "begin" else -1
        if depth == 0:
            return m.start(), m.end()
    return len(s), len(s)


def latex_to_text(src: str, placeholder: str = "", keep_math: bool = False) -> str:
    """Convert LaTeX to plain text.

    Formatting commands keep their text, structural commands disappear, and math,
    citations and cross-references become ``placeholder`` (surrounded by spaces).
    With ``keep_math``, math is kept as written (for display).
    """
    return _convert(strip_comments(src), placeholder, keep_math)


def _convert(s: str, ph: str, keep_math: bool = False) -> str:
    out: list[str] = []
    i = 0
    n = len(s)
    mark = f" {ph} " if ph else " "
    while i < n:
        c = s[i]
        if c == "\\":
            m = _CMD.match(s, i)
            if not m:
                i += 1
                continue
            name = m.group(1)
            j = m.end()
            base = name.rstrip("*") if len(name) > 1 else name
            if name in ("(", "["):
                end = _find_math_end(s, j, "\\)" if name == "(" else "\\]")
                out.append(s[i:end + 2] if keep_math else mark)
                i = end + 2
                continue
            if name in _SPACE:
                out.append(" ")
                if name == "\\":
                    _, j = read_optional(s, j)
                i = j
                continue
            if name in _ESCAPES:
                out.append(_ESCAPES[name])
                i = j
                continue
            if name in _ACCENTS:
                i = j
                continue
            if base == "begin":
                env, j = read_group(s, j)
                env = (env or "").strip()
                if env in _MATH_ENVS:
                    _, after = find_env_end(s, j, env)
                    out.append(mark)
                    i = after
                    continue
                if env in _SKIP_ENVS:
                    _, after = find_env_end(s, j, env)
                    i = after
                    continue
                _, j = read_optional(s, j)
                for _k in range(_ENV_ARGS.get(env, 0)):
                    _, j = read_group(s, j)
                out.append(" ")
                i = j
                continue
            if base == "end":
                _, j = read_group(s, j)
                out.append(" ")
                i = j
                continue
            if base in _REFS:
                while True:
                    opt, j2 = read_optional(s, j)
                    if opt is None:
                        break
                    j = j2
                _, j = read_group(s, j)
                out.append(mark)
                i = j
                continue
            if base in _DROP:
                while _DROP[base] or base == "modulolinenumbers":
                    opt, j2 = read_optional(s, j)
                    if opt is None:
                        break
                    j = j2
                for _k in range(_DROP[base]):
                    _, j = read_group(s, j)
                out.append(" ")
                i = j
                continue
            if base in _KEEP_ONE:
                count, keep = _KEEP_ONE[base]
                _, j = read_optional(s, j)
                args = []
                for _k in range(count):
                    a, j = read_group(s, j)
                    args.append(a or "")
                out.append(" " + _convert(args[keep], ph, keep_math) + " ")
                i = j
                continue
            # Any other command: drop the name and an optional argument, keep braced text.
            if len(name) > 1:
                _, j = read_optional(s, j)
            i = j
            continue
        if c == "$":
            if s.startswith("$$", i):
                end = _find_math_end(s, i + 2, "$$")
                out.append(s[i:end + 2] if keep_math else mark)
                i = end + 2
            else:
                end = _find_math_end(s, i + 1, "$")
                out.append(s[i:end + 1] if keep_math else mark)
                i = end + 1
            continue
        if c == "~":
            out.append(" ")
        elif c in "{}":
            pass
        elif c == "`" and s.startswith("``", i):
            out.append('"')
            i += 2
            continue
        elif c == "'" and s.startswith("''", i):
            out.append('"')
            i += 2
            continue
        else:
            out.append(c)
        i += 1
    return "".join(out)


_INPUT = re.compile(r"\\(input|include|subfile)\s*\{([^{}]+)\}")


def read_tex(path: str | Path, _depth: int = 0) -> str:
    """Read a .tex file, strip comments and splice in ``\\input`` / ``\\include`` files."""
    path = Path(path)
    src = strip_comments(path.read_text(encoding="utf-8", errors="replace"))
    if _depth > 20:
        return src

    def splice(m: re.Match) -> str:
        name = m.group(2).strip()
        for cand in (path.parent / name, path.parent / (name + ".tex")):
            if cand.is_file():
                return "\n" + read_tex(cand, _depth + 1) + "\n"
        return m.group(0)

    return _INPUT.sub(splice, src)


def document_body(src: str) -> tuple[str, int]:
    """Return the text between ``\\begin{document}`` and ``\\end{document}`` and its offset."""
    m = re.search(r"\\begin\s*\{document\}", src)
    start = m.end() if m else 0
    e = re.search(r"\\end\s*\{document\}", src[start:])
    end = start + e.start() if e else len(src)
    return src[start:end], start
