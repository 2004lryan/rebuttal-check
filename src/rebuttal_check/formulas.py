"""Numbers in LaTeX math, and whether two passages with formulas state the same ones."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from .latex import _CMD, _DROP, _ENV_ARGS, _KEEP_ONE, _REFS, read_group, read_optional

#: A numeric citation such as ``[12]`` or ``[3, 5-7]`` in plain text.
NUM_CITE = re.compile(r"\[\s*\d+(?:\s*[,;\u2013\u2014-]\s*\d+)*\s*\]")

_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:(?:\{,\}|\\,|\{\\,\})\d{3})+(?!\d)(?:\.\d+)?")
_COMMA_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:,\d{3})+(?!\d)(?:\.\d+)?")
_DECIMAL_COMMA = re.compile(r"\d+\{,\}\d+")
_PLAIN = re.compile(r"\d+(?:\.\d+)?|\.\d+")
_E_NOTATION = re.compile(r"[eE]([+-]?\d+)")
_LENGTH = re.compile(r"\s*=?\s*-?[\d.]+\s*(?:pt|mm|cm|in|em|ex|mu|bp|pc|sp)\b")

# Commands whose arguments a PDF may print above or below the line: name -> number of arguments.
_STACKED = {"frac": 2, "dfrac": 2, "tfrac": 2, "cfrac": 2, "nicefrac": 2, "sfrac": 2, "binom": 2, "dbinom": 2,
            "tbinom": 2, "overset": 2, "underset": 2, "stackrel": 2, "substack": 1}
_DROP_ARGS = {"tag": 1, "mspace": 1, "rule": 2, "raisebox": 1, "notag": 0, "nonumber": 0}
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
squared cubed kilogram degreeCelsius added highlight newtext revised
""".split())


@dataclass
class Values:
    """The numbers of one or more formulas, as canonical decimal strings."""

    line: list[str] = field(default_factory=list)  # in reading order; fractions included
    scripts: list[str] = field(default_factory=list)  # subscripts, and superscripts of symbols
    exponents: list[str] = field(default_factory=list)  # superscripts of numbers: 10^{-5}
    powers: list[str] = field(default_factory=list)  # the numbers in ``line`` that have an exponent
    stacked: list[str] = field(default_factory=list)  # the numbers in ``line`` from fractions
    unknown: Counter = field(default_factory=Counter)  # commands that may print anything

    def all(self) -> list[str]:
        return self.line + self.scripts + self.exponents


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
    m = re.compile(r"[-+]\d+").match(s, i)  # "10^-5", as people type it
    return (m.group(0), m.end()) if m else (s[i], i + 1)


@lru_cache(maxsize=None)
def read_values(src: str, comma_groups: bool = True) -> Values:
    """The numbers in LaTeX math. ``comma_groups``: read "1,204" as one number, not as a pair.

    The result is shared between calls; do not change it.
    """
    v = Values()
    _scan(src, v, "line", comma_groups)
    return v


def _scan(s: str, v: Values, where: str, comma_groups: bool) -> None:
    def store(value: str) -> None:
        value = value.replace("{,}", "").replace("{\\,}", "").replace("\\,", "").replace(",", "")
        value = "0" + value if value.startswith(".") else value
        if where == "stacked":
            v.line.append(value)
            v.stacked.append(value)
        else:
            getattr(v, where).append(value)

    i, n = 0, len(s)
    after_number = False  # is the previous item a number (that a following ^ would raise)?
    while i < n:
        c = s[i]
        if c.isdigit() or (c == "." and s[i + 1:i + 2].isdigit()):
            m = _THOUSANDS.match(s, i) or (comma_groups and _COMMA_THOUSANDS.match(s, i)) or None
            if m:
                store(m.group(0))
            else:
                m = _DECIMAL_COMMA.match(s, i)
                if m:
                    store(m.group(0).replace("{,}", "."))
                else:
                    m = _PLAIN.match(s, i)
                    if not m:  # a digit of another script
                        i += 1
                        continue
                    store(m.group(0))
            i = m.end()
            after_number = True
            e = _E_NOTATION.match(s, i)
            if e:  # 1.2e-5, as in \num{1.2e-5}
                store("10")
                v.powers.append("10")
                v.exponents.append(e.group(1).lstrip("+-"))
                i = e.end()
            continue
        if c in "^_":
            arg, i = _argument(s, i + 1)
            power = c == "^" and after_number and where in ("line", "stacked")
            if power and re.search(r"\d", arg):
                v.powers.append(v.line[-1])
            _scan(arg, v, "exponents" if power else "scripts", comma_groups)
            continue
        if c == "\\":
            after_number = False
            i = _command(s, i, v, where, comma_groups)
            continue
        if c not in "{} \t\n":
            after_number = False
        i += 1


def _command(s: str, i: int, v: Values, where: str, comma_groups: bool) -> int:
    m = _CMD.match(s, i)
    if not m:
        return i + 1
    name, j = m.group(1).rstrip("*") or "*", m.end()
    if name == "\\":
        return read_optional(s, j)[1]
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
            _scan(arg, v, "stacked" if where == "line" else where, comma_groups)
        return j
    if name in _KEEP_ONE:
        count, keep = _KEEP_ONE[name]
        _, j = read_optional(s, j)
        for k in range(count):
            arg, j = read_group(s, j)
            if k == keep:
                _scan(arg or "", v, where, comma_groups)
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
        _scan(root or "", v, "scripts", comma_groups)
        return j
    if len(name) > 1 and name not in _KNOWN:
        v.unknown[name] += 1
    return j


@lru_cache(maxsize=None)
def same_formulas(a: str, b: str) -> bool:
    """Do two pieces of LaTeX math state the same numbers?

    Spacing, "1{,}204" or "1204", ".05" or "0.05", and "1/2" or "\\frac{1}{2}" make no difference.
    A command that is not known may print any numbers, so then only the numbers of the other side
    that cannot be missing are compared.
    """
    return any(_same(read_values(a, ca), read_values(b, cb)) for ca in (True, False) for cb in (True, False))


def _same(a: Values, b: Values) -> bool:
    more_a, more_b = a.unknown - b.unknown, b.unknown - a.unknown
    if more_a and more_b:
        return True
    if more_a:
        return not Counter(a.all()) - Counter(b.all())
    if more_b:
        return not Counter(b.all()) - Counter(a.all())
    return a.line == b.line and Counter(a.scripts + a.exponents) == Counter(b.scripts + b.exponents)


def _groups(numbers: list[str] | tuple[str, ...]) -> Counter:
    """Digit groups of numbers: "1204", "1,204" and "1 204" all give 1 and 204.

    A PDF or a letter in Markdown is compared as words, in which "0.91" is "0" and "91". The
    zero before a decimal point is left out, as some styles do.
    """
    out: Counter = Counter()
    for number in numbers:
        for run in re.findall(r"\d+", number):
            head = len(run) % 3
            for part in [run[:head]] + [run[k:k + 3] for k in range(head, len(run), 3)]:
                if part and part != "0":
                    out[part] += 1
    return out


def formulas_agree_with_words(formulas: str, plain: list[str], *, others: str = "", refs: bool = False) -> bool:
    """Do ``formulas`` (LaTeX) state the numbers in the words ``plain`` and the formulas ``others``?

    The scripts of symbols may be missing from the words (R for R^2), and "1.2e-5" is accepted for
    1.2\\times10^{-5}. Bracketed integers may have been removed from the words as a numeric
    citation. With ``refs``, the words may hold more numbers: those of a printed reference.
    """
    return _agree_with_words(formulas, tuple(w for w in plain if any(c.isdigit() for c in w)), others, refs)


@lru_cache(maxsize=None)
def _agree_with_words(formulas: str, plain: tuple[str, ...], others: str, refs: bool) -> bool:
    found = _groups(plain)
    fixed = _groups(read_values(others).all())
    for src in (formulas, NUM_CITE.sub(" ", formulas)):
        v = read_values(src)
        bases = Counter(_groups([p for p in v.powers if p == "10"]))
        for optional in (Counter(), bases):
            need = _groups(v.line + v.exponents) - optional
            may = need + _groups(v.scripts)
            if need - (found + fixed):
                continue
            if v.unknown or not (fixed if refs else found + fixed) - may:
                return True
    return False


def formulas_agree_with_pdf(formulas: str, plain: list[str]) -> bool:
    """Are the numbers of ``formulas`` that a PDF prints on the text line among its words ``plain``?

    Superscripts are dropped when a PDF is read or run into their base ("10-5", "210"), and the
    parts of a fraction may be anywhere, so these are not compared.
    """
    if "cid" in plain:  # a font without a character map: the digits are unreadable
        return True
    found = _groups(plain)
    runs = [run for word in plain for run in re.findall(r"\d+", word)]
    for src in (formulas, NUM_CITE.sub(" ", formulas)):
        v = read_values(src)
        loose = Counter(v.stacked)
        loose += Counter(p for p in v.powers if any(run.startswith(p.split(".")[-1]) for run in runs))
        if not _groups(list((Counter(v.line) - loose).elements())) - found:
            return True
    return False
