"""Numbers, signs and comparisons in LaTeX math, and whether two passages state the same ones."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple

from .latex import (_CMD, _DROP, _ENV_ARGS, _KEEP_ONE, _REFS, _RELATION_COMMANDS, _RELATIONS, read_group,
                    read_optional)

#: A numeric citation such as ``[12]`` or ``[3, 5-7]`` in plain text.
NUM_CITE = re.compile(r"\[\s*\d+(?:\s*[,;\u2013\u2014-]\s*\d+)*\s*\]")

_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:(?:\{,\}|\\,|\{\\,\})\d{3})+(?!\d)(?:\.\d+)?")
_DECIMAL_COMMA = re.compile(r"\d+\{,\}\d+")
_PLAIN = re.compile(r"\d+(?:\.\d+)?|\.\d+")
# 1e-5, also as 1\mathrm{e}{-5} or 1\text{e-}5
_E_NOTATION = re.compile(
    r"(?:\\[,!]|\s)*(?:[eE]|\\(?:mathrm|textrm|text|mathtt|texttt)\s*\{\s*[eE](?P<inner>[+\u2212-]?)\s*\})\s*"
    r"(?:\{\s*(?P<group>[+\u2212-]?\d+)\s*\}|(?P<sign>\{?[+\u2212-]?\}?)(?P<digits>\d+))")
# The factor of 1\times10^{-5}, which is the same number as 10^{-5}
_UNIT_FACTOR = re.compile(r"1(?:\s|\\[,;:! ]|[{}])*(?:\\(?:times|cdot)(?![A-Za-z])|[\u00d7\u00b7*])"
                          r"(?=(?:\s|\\[,;:! ]|[{}])*10\s*\}?\s*\^)")
_DEVIATION = re.compile(r"(?:\s|\\(?:script|scriptscript|text)style(?![A-Za-z])|\\[,;:! ]|[{(])*"
                        r"(?:\\pm(?![A-Za-z])|\u00b1)")
_LENGTH = re.compile(r"\s*=?\s*-?[\d.]+\s*(?:pt|mm|cm|in|em|ex|mu|bp|pc|sp)\b")

_DASHES = "-\u2010\u2011\u2012\u2013\u2212"
# An arrow is not a comparison; a PDF prints "not equal" as a stroke and an equals sign.
_RELATION = re.compile("(?P<arrow><?[-=\u2212]+>|<-(?!\\s*[\\d.]))|(?P<slashed>\u0338\\s*=|=\u0338)|(?P<rel><=|=<|>=|<<|>>|==|["
                       + "".join(r for r in _RELATIONS if len(r) == 1) + "])")
_TRAILING = re.compile(r"(?:(?:\\(?:" + "|".join(sorted(_RELATION_COMMANDS, key=len, reverse=True))
                       + r")(?![A-Za-z])|[" + "".join(r for r in _RELATIONS if len(r) == 1) + r"]+)\s*)?["
                       + _DASHES + r"]?\s*$")
# After these a minus belongs to the number that follows it; after anything else it may be a subtraction or a range.
_OPENERS = set("times cdot div pm mp ast star to in ni colon quad qquad lbrace langle lfloor lceil lbrack and or".split())
# These leave open what stands before the next number.
_TRANSPARENT = set("""left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr mathrm mathbf mathit
mathsf mathtt mathnormal boldsymbol bm text textrm textbf textit textsf texttt textnormal emph mbox hbox ensuremath
rm bf it sf tt displaystyle textstyle scriptstyle scriptscriptstyle small footnotesize normalsize boxed sqrt num
mathopen mathclose mathstrut strut limits nolimits added highlight newtext revised""".split()) | set(",;:!/ >")

# Commands whose arguments a PDF may print above or below the line: name -> number of arguments.
_STACKED = {"frac": 2, "dfrac": 2, "tfrac": 2, "cfrac": 2, "nicefrac": 2, "sfrac": 2, "binom": 2, "dbinom": 2,
            "tbinom": 2, "overset": 2, "underset": 2, "stackrel": 2, "substack": 1}
_DROP_ARGS = {"tag": 1, "mspace": 1, "rule": 2, "raisebox": 1, "notag": 0, "nonumber": 0}
# Commands that print a range of their two arguments.
_RANGES = {"numrange", "SIrange", "qtyrange"}
_LENGTHS = {"kern", "mkern", "hskip", "mskip"}

#: Commands of LaTeX and common packages that print no number. Any other command may be one of the
#: authors' own macros, so the numbers it prints are unknown.
_KNOWN = set("""
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa varkappa lambda mu nu xi
omicron pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda
Xi Pi Sigma Upsilon Phi Psi Omega aleph hbar ell Re Im partial nabla infty emptyset varnothing degree
pm mp times div cdot ast star circ bullet oplus ominus otimes oslash odot cap cup setminus wedge vee land lor
lnot neg dagger ddagger sum prod coprod int iint iiint oint bigcup bigcap bigoplus bigotimes bigvee bigwedge
le leq leqslant ge geq geqslant ne neq equiv sim simeq approx cong propto ll gg lll ggg lesssim gtrsim
prec succ preceq succeq subset supset subseteq supseteq subsetneq in ni notin mid parallel perp models vdash
to gets rightarrow leftarrow leftrightarrow Rightarrow Leftarrow Leftrightarrow longrightarrow
longleftarrow Longrightarrow iff implies mapsto uparrow downarrow updownarrow xrightarrow xleftarrow
forall exists nexists therefore because top bot angle triangle square prime colon
ldots cdots vdots ddots dots dotsc dotsb quad qquad enspace thinspace medspace thickspace negthinspace
left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr langle rangle lfloor rfloor
lceil rceil lvert rvert lVert rVert vert Vert lbrace rbrace lbrack rbrack backslash
sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth log ln lg exp min max sup inf lim limsup
liminf arg det dim ker gcd hom deg Pr mod bmod pmod operatorname argmin argmax limits nolimits
mathrm mathbf mathit mathsf mathtt mathcal mathbb mathfrak mathscr mathnormal boldsymbol bm symbf symbfit
text textrm textbf textit textsf texttt textsc textnormal emph mbox hbox fbox ensuremath rm bf it sf tt cal
textsuperscript textsubscript textdegree textmu textasciitilde hat widehat tilde widetilde bar overline
underline vec dot ddot acute grave check breve mathring overbrace underbrace overrightarrow boxed sqrt
displaystyle textstyle scriptstyle scriptscriptstyle small footnotesize normalsize large mathop mathrel mathbin
mathord mathopen mathclose mathstrut strut smash hfill begin end noindent label centering
num SI si qty unit ang SIrange numrange qtyrange per percent celsius kelvin metre meter second gram kilo milli
micro nano mega giga centi hertz pascal joule watt volt ampere mole litre liter tesla newton hour minute
squared cubed kilogram degreeCelsius added highlight newtext revised lt gt leqq geqq
""".split())


class Atom(NamedTuple):
    """A number, a comparison symbol or a command of unknown meaning, as it stands in a text or a formula."""

    kind: str  # "number", "relation" or "unknown"
    text: str  # a decimal number such as "0.05", a symbol or the name of a command
    sign: str = ""  # of a number: "-", "" or, for "x-5" and "5-10", "?"
    #: Where a number stands: "" on the line, "part" of a fraction, "factor" of a printed power of ten,
    #: "power" for the exponent of a number, "script" for a subscript or the superscript of a symbol.
    role: str = ""
    #: It may go on the number before it: "group" for the 204 of "1,204", "decimals" for the 5 of "0{,}5".
    joins: str = ""


@dataclass
class _Before:
    """What stands before the next number."""

    open: bool = True  # nothing, a comparison, an operator or a bracket, so that a minus is a sign
    sign: str = ""

    def minus(self) -> None:
        self.sign = "-" if self.open else "?"
        self.open = True

    def item(self, opens: bool = False) -> None:
        self.open, self.sign = opens, ""


def _argument(s: str, i: int) -> tuple[str, int]:
    """One TeX argument at ``i``: a group, a command (with its groups) or a single character."""
    content, j = read_group(s, i)
    if content is not None:
        return content, j
    while i < len(s) and s[i].isspace():
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "\\":
        m = _CMD.match(s, i)
        j = m.end() if m else i + 1
        while j < len(s) and s[j] == "{":
            _, j = read_group(s, j)
        return s[i:j], j
    m = re.compile(r"[-+\u2212]\d+").match(s, i)  # "10^-5", as people type it
    return (m.group(0), m.end()) if m else (s[i], i + 1)


@lru_cache(maxsize=None)
def read_atoms(src: str) -> tuple[Atom, ...]:
    """The numbers, comparisons and unknown commands in LaTeX math, in reading order."""
    out: list[Atom] = []
    _scan(src, out, "", _Before())
    return tuple(out)


def _scan(s: str, out: list[Atom], role: str, before: _Before) -> None:
    def store(value: str, joins: str = "") -> None:
        out.append(Atom("number", "0" + value if value.startswith(".") else value, before.sign, role, joins))
        before.item()

    i, n = 0, len(s)
    after_number = False  # is the previous item a number (that a following ^ would raise)?
    number_end = slash = -1  # where the last number ended; how many atoms there were at a slash right after one
    while i < n:
        c = s[i]
        if c.isdigit() or (c == "." and s[i + 1:i + 2].isdigit()):
            factor = _UNIT_FACTOR.match(s, i)
            if factor:
                i = factor.end()
                continue
            m = _THOUSANDS.match(s, i) or _DECIMAL_COMMA.match(s, i) or _PLAIN.match(s, i)
            if not m:  # a digit of another script
                i += 1
                continue
            e = _E_NOTATION.match(s, m.end())
            if slash == len(out) and role == "":
                out[-1] = out[-1]._replace(role="part")
            count = len(out)
            if m.re is _DECIMAL_COMMA:
                whole, decimals = m.group(0).split("{,}")
                store(whole)
                store(decimals, "decimals")
            elif not e or m.group(0) != "1":  # 1e-5 is 10^{-5}
                value = re.sub(r"[{},\\]", "", m.group(0))
                store(value, "group" if 0 < number_end == i - 1 and c != "." and s[i - 1] == ","
                      and re.match(r"\d{3}(?!\d)", value) else "")
            if slash == count and role == "" and count < len(out):
                out[count] = out[count]._replace(role="part")
            i = number_end = m.end()
            after_number = True
            if e:  # 1.2e-5, as in \num{1.2e-5}
                store("10")
                power = "".join(part or "" for part in e.group("inner", "group", "sign", "digits"))
                out.append(Atom("number", re.sub(r"\D", "", power).lstrip("0") or "0",
                                "-" if re.search("[\u2212-]", power) else "", "power"))
                i = number_end = e.end()
            continue
        if c in "^_":
            i, after_number = _scripts(s, i, out, role, after_number)
            continue
        if c == "\\":
            after_number = False
            i = _command(s, i, out, role, before)
            continue
        relation = _RELATION.match(s, i)
        if relation:
            if not relation.group("arrow"):
                out.append(Atom("relation", "\u2260" if relation.group("slashed") else _RELATIONS[relation.group("rel")]))
            before.item(opens=True)
            after_number = False
            i = relation.end()
            continue
        if c not in "{}~ \t\n":
            if c == "/" and after_number:
                slash = len(out)
            after_number = False
            if c in _DASHES:
                before.minus()
            elif c != "|" and c != "$":
                before.item(opens=c in "([,;:/*+&\u00b1\u00d7\u00b7")
        i += 1


def _scripts(s: str, i: int, out: list[Atom], role: str, after_number: bool) -> tuple[int, bool]:
    """Read the subscript and superscript at ``i``, the subscript first: x_1^2 is x^2_1."""
    scripts: dict[str, str] = {}
    while (m := re.compile(r"\s*([_^])").match(s, i)) and m.group(1) not in scripts:
        scripts[m.group(1)], i = _argument(s, m.end())
    for c, arg in sorted(scripts.items(), reverse=True):
        if c == "_" and after_number and _DEVIATION.match(arg):  # 91.2_{\pm0.3} states the same as 91.2\pm0.3
            _scan(arg, out, role, _Before())
        else:
            raised = c == "^" and after_number and role in ("", "part")
            _scan(arg, out, "power" if raised else "script", _Before())
    return i, after_number and "^" not in scripts


def _command(s: str, i: int, out: list[Atom], role: str, before: _Before) -> int:
    m = _CMD.match(s, i)
    if not m:
        return i + 1
    name, j = m.group(1).rstrip("*") or "*", m.end()
    if name == "\\":
        before.item(opens=True)
        return read_optional(s, j)[1]
    if name in _RELATION_COMMANDS:
        out.append(Atom("relation", _RELATION_COMMANDS[name]))
        before.item(opens=True)
        return j
    if name == "not" and (equals := re.compile(r"\s*=").match(s, j)):
        out.append(Atom("relation", "\u2260"))
        before.item(opens=True)
        return equals.end()
    if name == "begin":
        env, j = read_group(s, j)
        _, j = read_optional(s, j)
        for _ in range(_ENV_ARGS.get(env or "", 0)):
            _, j = read_group(s, j)
        return j
    if name == "end":
        return read_group(s, j)[1]
    if name in _LENGTHS:
        length = _LENGTH.match(s, j)
        return length.end() if length else j
    if name in _STACKED:
        for _ in range(_STACKED[name]):
            arg, j = _argument(s, j)
            _scan(arg, out, role or "part", _Before(sign=before.sign))
            before.item()
        return j
    if name in _RANGES:
        _, j = read_optional(s, j)
        for sign in ("", "?"):  # like the dash of 5-10
            arg, j = read_group(s, j)
            _scan(arg or "", out, role, _Before(sign=sign))
        before.item()
        return j
    if name in _KEEP_ONE:
        count, keep = _KEEP_ONE[name]
        _, j = read_optional(s, j)
        for k in range(count):
            arg, j = read_group(s, j)
            if k == keep:
                _scan(arg or "", out, role, before)
        return j
    if name in _REFS or name in _DROP or name in _DROP_ARGS:
        count = 1 if name in _REFS else _DROP.get(name, _DROP_ARGS.get(name, 0))
        if count:
            _, j = read_optional(s, j)
        for _ in range(count):
            _, j = read_group(s, j)
        return j
    if name == "sqrt":
        root, j = read_optional(s, j)
        _scan(root or "", out, "script", _Before())
        return j
    if name not in _TRANSPARENT:
        before.item(opens=name in _OPENERS or name == "{")
    if len(name) > 1 and name not in _KNOWN:
        out.append(Atom("unknown", name))
    return j


def _readings(atoms: tuple[Atom, ...], i: int) -> list[tuple[str, int]]:
    """The values that the number at ``i`` may have, and how many atoms each takes: "1,204" is 1 or 1204."""
    text = atoms[i].text
    out = [(text, 1)]
    for k in range(i + 1, len(atoms)):
        if atoms[k].joins == "group" and text.isdigit() and text[0] != "0" and (k > i + 1 or len(text) <= 3):
            text += atoms[k].text
        elif atoms[k].joins == "decimals" and text.isdigit():
            text += "." + atoms[k].text
        else:
            break
        out.append((text, k + 1 - i))
    return out


@lru_cache(maxsize=None)
def same_values(quoted: tuple[Atom, ...], found: tuple[Atom, ...], *, strict: bool = False, minus_is_sign: bool = False,
                more: bool = False, pdf: bool = False, full: bool = False) -> bool:
    """Do a quote and the manuscript state the same numbers in the same order, with the same signs and comparisons?

    A comparison, a subscript or a superscript of a symbol that only one of them has is no conflict:
    it may stand outside the formula or be lost in plain text. With ``strict``, for two formulas,
    the scripts must be the same. A command that is not known may print any numbers. A minus that
    may be a hyphen or a range is no conflict either, except with ``minus_is_sign``. With ``more``,
    the manuscript may have more numbers: those of a printed reference.

    A PDF (``pdf``) may have more numbers too, such as misplaced digits, and may lack exponents and
    the parts of fractions: superscripts are dropped when it is read or run into their base ("210"),
    and a fraction may be anywhere. With ``full``, it has to show everything.
    """
    unknown_a = Counter(x.text for x in quoted if x.kind == "unknown")
    unknown_b = Counter(x.text for x in found if x.kind == "unknown")
    if unknown_a - unknown_b and unknown_b - unknown_a:
        return True
    a = tuple(x for x in quoted if x.kind != "unknown" or x.text in unknown_a - unknown_b)
    b = tuple(x for x in found if x.kind != "unknown" or x.text in unknown_b - unknown_a)

    def signs_agree(x: Atom, y: Atom) -> bool:
        if not x.text.strip("0.") or x.sign == y.sign:
            return True
        return bool(x.sign and y.sign) if minus_is_sign else "?" in (x.sign, y.sign)

    def may_lack(x: Atom) -> bool:  # may the other side, which is not a PDF with ``full``, lack this number?
        return not strict and (x.role == "script" or pdf and x.role == "power")

    # A state is a place in both, and which of them had a comparison and which a script or exponent
    # passed over since the last number on the line. Passing over one of each is a conflict.
    stack = [(0, 0, "", "")]
    seen = set()
    while stack:
        state = stack.pop()
        if state in seen:
            continue
        seen.add(state)
        i, j, passed, lowered = state
        if i == len(a) and j == len(b):
            return True
        x = a[i] if i < len(a) else None
        y = b[j] if j < len(b) else None
        if x and y and x.kind == y.kind == "number":
            for value, n in _readings(a, i):
                for other, m in _readings(b, j):
                    if value == other and signs_agree(x, y):
                        low = x.role in ("script", "power") and y.role in ("script", "power")
                        stack.append((i + n, j + m, passed, lowered) if low else (i + n, j + m, "", ""))
            if pdf and i + 1 < len(a) and a[i + 1].role == "power" and y.text.startswith(x.text) and signs_agree(x, y):
                stack.append((i + 1, j + 1, "", ""))
        if x and y and x.kind == y.kind == "relation" and (
                x.text == y.text or pdf and {x.text, y.text} == {"=", "\u2260"}):  # some PDFs print only the equals sign
            stack.append((i + 1, j + 1, passed, lowered))
        if x:
            if x.kind == "unknown":
                stack.append((i + 1, j, passed, lowered))
            elif x.kind == "relation" and passed != "b" and not full:
                stack.append((i + 1, j, "a", lowered))
            elif x.kind == "number" and not full and (pdf and x.role == "part" or may_lack(x) and lowered != "b"):
                stack.append((i + 1, j, passed, lowered if x.role == "part" else "a"))
        if y:
            if y.kind == "unknown":
                stack.append((i, j + 1, passed, lowered))
            elif y.kind == "relation" and passed != "a":
                stack.append((i, j + 1, "b", lowered))
            elif y.kind == "number" and may_lack(y) and lowered != "a":
                stack.append((i, j + 1, passed, "b"))
            elif y.kind == "number" and (more or pdf and y.role not in ("factor", "power", "script")):
                stack.append((i, j + 1, passed, lowered))
        if x and y and "unknown" in (x.kind, y.kind):
            stack.append((i + (y.kind == "unknown"), j + (x.kind == "unknown"), passed, lowered))
    return False


def split_trailing_symbols(formula: str) -> tuple[str, str]:
    """A formula without the comparison or minus it ends with, and these: ``p <`` of ``$p <$ 0.05``."""
    m = _TRAILING.search(formula)
    return formula[:m.start()], formula[m.start():].strip()


@lru_cache(maxsize=None)
def symbols_before(previous: str, gap: str, word: str) -> tuple[str, str]:
    """The comparison symbol and the sign before ``word`` in running text.

    ``gap`` is the text between it and the ``previous`` word. The sign is "-", "" or, when a dash
    there may also be a hyphen, a range or a subtraction, "?".
    """
    gap = gap.replace("\u207b", "^-").replace("!=", "\u2260")
    gap = gap.replace("~", "\u223c" if word[:1].isdigit() else " ")  # "5~m" has a space of LaTeX
    gap = re.sub("[$\u20ac\u00a3\u00a5\\\\]", "", unicodedata.normalize("NFKC", gap))
    gap = gap.replace("{", "")  # "10^{-4}" outside a formula
    gap = re.sub("[\"'*_`\u2018\u2019\u201c\u201d]", ",", gap)
    gap = re.sub("-{3,}|\u2014", ",", gap)
    uncertain = re.search(f"[{_DASHES}]\\s+$|(?<![{_DASHES}])--$", gap)
    # Nothing before "a change of -0.35" or a new sentence; but "5 -10" may be a range.
    if apart := re.match(r"[)\]},]*[.!?][)\]},]*\s" if re.search(r"\d$", previous) else r"[)\]},.!?;:%]*\s", gap):
        previous, gap = "", gap[apart.end() - 1:]
    number = re.match(r"\d*", word).group(0)
    atoms = read_atoms(f"{previous}{gap}{number}")
    relations = [x.text for x in atoms if x.kind == "relation"]
    sign = atoms[-1].sign if number and atoms and atoms[-1].kind == "number" else ""
    if sign == "?" and re.search(r"\s\u2212$", gap):  # "5 -10" may be a range, a minus sign there is not
        return relations[-1] if relations else "", "-"
    return relations[-1] if relations else "", "?" if sign and uncertain else sign
