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
    "footnotemark": 0, "linelabel": 1, "phantom": 1, "hphantom": 1, "vphantom": 1, "today": 0,
}
# Citations and cross-references: their printed form (numbers, author-year) is unknown in the source.
_REFS = {
    "cite", "citep", "citet", "citealp", "citealt", "citeauthor", "citeyear", "parencite",
    "textcite", "autocite", "footcite", "nocite", "ref", "eqref", "autoref", "cref", "Cref",
    "pageref", "vref", "nameref", "Autoref", "fullcite", "supercite", "lineref", "linerefr",
    "linerefp", "citealp", "citeyearpar", "citetext", "smartcite", "Textcite", "Parencite",
    "Citet", "Citep", "Cite", "labelcref", "namecref", "nameCref",
}
# Commands with several arguments of which one is shown: name -> (number of arguments, index kept).
_KEEP_ONE = {"textcolor": (2, 1), "href": (2, 1), "colorbox": (2, 1), "replaced": (2, 0),
             "fcolorbox": (3, 2), "multicolumn": (3, 2), "multirow": (3, 2)}
_SPACE = {",", ";", ":", "!", " ", "\\", "quad", "qquad", "newline", "par", "linebreak",
          "enspace", "thinspace", "\n", "\t", "/"}
_ESCAPES = {"%": "%", "&": "&", "$": "$", "#": "#", "_": "_", "{": "{", "}": "}",
            "textbackslash": "\\", "ldots": "...", "dots": "...", "textendash": "-",
            "textemdash": "-", "textminus": "\u2212", "textpm": "\u00b1", "texttimes": "\u00d7",
            "textless": "<", "textgreater": ">", "ss": "ss", "o": "o", "O": "O", "ae": "ae", "AE": "AE",
            "oe": "oe", "OE": "OE", "aa": "a", "AA": "A", "l": "l", "L": "L", "i": "i",
            "j": "j", "S": "", "P": "", "textregistered": "", "texttrademark": "",
            "copyright": "", "LaTeX": "LaTeX", "TeX": "TeX", "-": ""}
_ACCENTS = {"'", '"', "`", "^", "~", "=", ".", "c", "u", "v", "H", "r", "k", "d", "b", "t"}
_MATH_ENVS = {"equation", "equation*", "align", "align*", "gather", "gather*", "multline",
              "multline*", "eqnarray", "eqnarray*", "displaymath", "math", "flalign",
              "flalign*", "alignat", "alignat*", "dmath", "dmath*"}
# Commands without arguments that print nothing. In a manuscript, any other command without
# arguments may be one of the authors' own macros, such as a number: "\\nTrain{} records".
_SILENT = set("""item bfseries mdseries itshape slshape scshape upshape rmfamily sffamily ttfamily normalfont em bf it
rm sf tt tiny scriptsize footnotesize small normalsize large Large LARGE huge Huge selectfont xspace relax null
leavevmode begingroup endgroup bgroup egroup hfill vfill hrulefill dotfill sloppy fussy singlespacing
onehalfspacing doublespacing balance flushbottom raggedbottom FloatBarrier makeatletter makeatother
frontmatter mainmatter backmatter listoffigures listoftables printbibliography allowbreak nobreak break
unskip ignorespaces textdegree textmu textperiodcentered textbullet textasciitilde textquotesingle""".split())
# Units and prefixes of siunitx that it prints as plain letters.
_PREFIXES = {"kilo": "k", "milli": "m", "centi": "c", "deci": "d", "hecto": "h", "nano": "n", "pico": "p", "mega": "M",
             "giga": "G", "tera": "T"}
_UNITS = {"metre": "m", "meter": "m", "gram": "g", "kilogram": "kg", "second": "s", "minute": "min", "hour": "h",
          "day": "d", "litre": "L", "liter": "L", "mole": "mol", "molar": "M", "kelvin": "K", "celsius": "\u00b0C",
          "degreeCelsius": "\u00b0C", "degree": "\u00b0", "percent": "%", "ampere": "A", "volt": "V", "watt": "W",
          "joule": "J", "electronvolt": "eV", "newton": "N", "pascal": "Pa", "hertz": "Hz", "tesla": "T", "bar": "bar",
          "hectare": "ha", "tonne": "t", "decibel": "dB"}
_POWERS = {"square": "^2", "squared": "^2", "cubic": "^3", "cubed": "^3"}
# Commands outside math whose two arguments are numbers, which print with something between them.
_NUMBER_PAIRS = {"numrange", "SIrange", "qtyrange", "nicefrac", "sfrac"}
_SKIP_ENVS = {"tikzpicture", "pgfpicture", "comment", "filecontents", "filecontents*"}
# Environments followed by arguments that are not text: name -> number of mandatory arguments.
_ENV_ARGS = {"tabular": 1, "tabular*": 2, "tabularx": 2, "tabulary": 2, "array": 1,
             "longtable": 1, "minipage": 1, "wrapfigure": 2, "wraptable": 2, "multicols": 1,
             "multicols*": 1, "tabu": 1, "supertabular": 1, "subfigure": 1, "xltabular": 2}

# Comparison symbols: how they are written -> the symbol they are compared as.
_RELATIONS = {"<": "<", ">": ">", "=": "=", "==": "=", "<=": "\u2264", "=<": "\u2264", ">=": "\u2265",
              "<<": "\u226a", ">>": "\u226b", "\u2264": "\u2264", "\u2a7d": "\u2264", "\u2266": "\u2264",
              "\u2265": "\u2265", "\u2a7e": "\u2265", "\u2267": "\u2265", "\u2260": "\u2260", "\u226a": "\u226a",
              "\u226b": "\u226b", "\u2248": "\u2248", "\u223c": "\u2248", "\u2243": "\u2248"}
_RELATION_COMMANDS = {"lt": "<", "gt": ">", "le": "\u2264", "leq": "\u2264", "leqslant": "\u2264", "leqq": "\u2264",
                      "ge": "\u2265", "geq": "\u2265", "geqslant": "\u2265", "geqq": "\u2265", "ne": "\u2260",
                      "neq": "\u2260", "ll": "\u226a", "gg": "\u226b", "approx": "\u2248", "sim": "\u2248",
                      "simeq": "\u2248"}


# The end of the argument of \num{1e-5}; 10 before \textsuperscript{-5}, and that argument.
_E_NUMBER = re.compile(r"(?:^|\d)\s*[eE][+-]?\d+\s*$")
_POWER_BASE = re.compile(r"(?<![\d.,])(?:10|2)$")
_EXPONENT = re.compile(r"\s*\{\s*(?:\$?[-\u2212\u2013+]\$?|\\textminus(?:\s|\{\})*)?\s*\$?\d+\$?\s*\}")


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


def latex_to_text(src: str, placeholder: str = "", keep_math: bool = False, ref_mark: str | None = None,
                  math_mark: str | None = None, footnotes_last: bool = False) -> str:
    """Convert LaTeX to plain text.

    Formatting commands keep their text, structural commands disappear, and math,
    citations and cross-references become ``placeholder`` (surrounded by spaces), or
    ``math_mark`` and ``ref_mark`` when given. The marks of :mod:`.textnorm` also carry the
    formula or the keys, so that they can be compared. With ``keep_math``, math is kept as written
    (for display). With ``footnotes_last``, footnote text is moved to the end, as a PDF
    prints it away from the sentence that carries the footnote mark.
    """
    notes: list[str] | None = [] if footnotes_last else None
    text = _convert(strip_comments(src), placeholder, keep_math, ref_mark, math_mark, notes)
    return text + ("\n" + "\n".join(notes) if notes else "")


def plain_symbol(formula: str) -> str | None:
    """The character for a formula that is only a minus or a comparison, as in ``$-$0.35``."""
    formula = formula.strip()
    if formula in ("-", "\u2212"):
        return "\u2212"
    symbol = _RELATION_COMMANDS.get(formula[1:]) if formula.startswith("\\") else _RELATIONS.get(formula)
    return None if symbol == "\u2248" else symbol


def _unit(source: str, mark: str) -> str:
    """A unit made of commands, as in ``\\SI{12}{\\square\\metre}``, as plain text.

    One that has a command without plain letters, such as ``\\per``, is ``mark``, which stands for any unit."""
    names = re.findall(r"\\([A-Za-z]+)", source)
    if not names or re.sub(r"\\[A-Za-z]+|\s", "", source):
        return ""
    out = power = ""
    for name in names:
        if name in ("squared", "cubed"):
            out += _POWERS[name]
        elif name in _POWERS:
            power = _POWERS[name]
        elif name in _PREFIXES:
            out += _PREFIXES[name]
        elif name in _UNITS:
            out, power = out + _UNITS[name] + power, ""
        else:
            return carry(mark, "macro", "\\units")
    return out


def carry(mark: str, kind: str, source: str) -> str:
    """``mark`` with what it stands for, when it is one of the private-use marks of textnorm.

    A formula that is only a minus or a comparison is that symbol: ``$-$0.35``, ``p $<$ 0.05``.
    """
    if mark and kind == "math" and (symbol := plain_symbol(source)):
        return symbol
    if not "\ue000" <= mark <= "\ue002":
        return f" {mark} " if mark else " "
    return f" {mark}{kind}:{' '.join(source.split())}\ue003 "


def _convert(s: str, ph: str, keep_math: bool = False, ref_ph: str | None = None,
             math_ph: str | None = None, notes: list[str] | None = None) -> str:
    out: list[str] = []
    i = 0
    n = len(s)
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
                out.append(s[i:end + 2] if keep_math else carry(math_ph or ph, "math", s[j:end]))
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
                    if env.startswith("alignat"):
                        _, j = read_group(s, j)
                    end, after = find_env_end(s, j, env)
                    out.append(carry(math_ph or ph, "math", s[j:end]))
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
                keys, j = read_group(s, j)
                kind = "cite" if "cite" in base.lower() else "ref"
                out.append(carry(ref_ph or ph, kind, re.sub(r"\s+", "", keys or "")))
                i = j
                continue
            if base in ("footnote", "footnotetext") and notes is not None:
                _, j = read_optional(s, j)
                content, j = read_group(s, j)
                notes.append(_convert(content or "", ph, keep_math, ref_ph, math_ph, notes))
                out.append(" ")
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
                out.append(" " + _convert(args[keep], ph, keep_math, ref_ph, math_ph, notes) + " ")
                i = j
                continue
            if base in _NUMBER_PAIRS:
                _, j = read_optional(s, j)
                a, j = read_group(s, j)
                b, j = read_group(s, j)
                pair = f"\\{base}{{{a or ''}}}{{{b or ''}}}"
                out.append(s[i:j] if keep_math else carry(math_ph or ph, "math", pair))
                i = j
                continue
            if base in ("num", "SI", "qty"):
                _, after = read_optional(s, j)
                number, after = read_group(s, after)
                if number and (base != "num" or _E_NUMBER.search(number)):
                    if base == "num" and "\\pm" in number and not keep_math:
                        out.append(carry(math_ph or ph, "math", number))
                        i = after
                        continue
                    if _E_NUMBER.search(number):  # \num{e-5} prints 10^{-5}
                        number = re.sub(r"^\s*(?=[eE])", "1", re.sub(r"(?<=\d)\s+(?=[eE])", "", number))
                    out.append(_convert(number, ph, keep_math, ref_ph, math_ph, notes) + " ")
                    unit, end = read_group(s, after)
                    if base != "num" and math_ph != "\ue002" and (printed := _unit(unit or "", ph)):
                        out.append(printed + " ")
                        after = end
                    i = after
                    continue
            if base == "textsuperscript" and _POWER_BASE.search("".join(out[-3:])) and _EXPONENT.match(s, j) \
                    and "\ue000" <= (math_ph or ph) <= "\ue002":
                exponent, i = read_group(s, j)
                out.append(carry(math_ph or ph, "math", f"^{{{(exponent or '').replace('$', '')}}}"))
                continue
            if base == "textsuperscript" and out[-1:] in (["."], [","]):
                out.append("^")  # a citation number after a full stop, not decimals
            # Any other command: drop the name and an optional argument, keep braced text.
            if len(name) > 1:
                _, j = read_optional(s, j)
                if math_ph == "\ue002" and base not in _SILENT:
                    content, after = read_group(s, j)
                    if not (content or "").strip():
                        out.append(carry(math_ph, "macro", "\\" + name))
                        j = after
            i = j
            continue
        if c == "$":
            if s.startswith("$$", i):
                end = _find_math_end(s, i + 2, "$$")
                out.append(s[i:end + 2] if keep_math else carry(math_ph or ph, "math", s[i + 2:end]))
                i = end + 2
            else:
                end = _find_math_end(s, i + 1, "$")
                out.append(s[i:end + 1] if keep_math else carry(math_ph or ph, "math", s[i + 1:end]))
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


_INPUT = re.compile(
    r"\\(?P<cmd>input|include|subfile)\s*\{(?P<name>[^{}]+)\}"
    r"|\\(?P<icmd>import|subimport|inputfrom|includefrom|subinputfrom|subincludefrom)\*?"
    r"\s*\{(?P<dir>[^{}]*)\}\s*\{(?P<iname>[^{}]+)\}"
    r"|\\input\s+(?P<bare>[\w./\-]+)")


def read_tex(path: str | Path, warnings: list[str] | None = None, *, _root: Path | None = None,
             _base: Path | None = None, _depth: int = 0) -> str:
    """Read a .tex file, strip comments and splice in the files it includes.

    Follows ``\\input``, ``\\include``, ``\\subfile`` and the import package's ``\\import``
    and ``\\subimport``. Files that cannot be found are left out and reported in ``warnings``.
    """
    path = Path(path)
    root = _root or path.parent
    base = _base or root
    src = strip_comments(path.read_text(encoding="utf-8", errors="replace"))
    if _depth > 20:
        return src
    begin = re.search(r"\\begin\s*\{document\}", src)
    body_start = begin.start() if begin else 0

    def splice(m: re.Match) -> str:
        if m.group("icmd"):
            directory, name = m.group("dir").strip(), m.group("iname").strip()
            if m.group("icmd").startswith("sub"):
                dirs = [path.parent / directory]
            else:
                dirs = [Path(directory)] if Path(directory).is_absolute() else [root / directory, path.parent / directory]
        else:
            name = (m.group("name") or m.group("bare")).strip()
            directory = ""
            dirs = [base, path.parent, root]
        for d in dirs:
            for cand in (d / name, d / (name + ".tex")):
                if cand.is_file():
                    new_base = cand.parent if m.group("icmd") else base
                    return "\n" + read_tex(cand, warnings, _root=root, _base=new_base, _depth=_depth + 1) + "\n"
        if m.start() < body_start:  # a preamble file such as glyphtounicode from the TeX installation
            return m.group(0)
        if warnings is not None:
            shown = f"{directory}{name}" if directory else name
            warnings.append(f"{path}: cannot find included file {shown!r}; its text is not checked")
        return " "

    return _INPUT.sub(splice, src)


def document_body(src: str) -> tuple[str, int]:
    """Return the text between ``\\begin{document}`` and ``\\end{document}`` and its offset."""
    m = re.search(r"\\begin\s*\{document\}", src)
    start = m.end() if m else 0
    e = re.search(r"\\end\s*\{document\}", src[start:])
    end = start + e.start() if e else len(src)
    return src[start:end], start
