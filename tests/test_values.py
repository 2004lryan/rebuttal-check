"""Numbers inside formulas and citation keys must agree, not only the words around them."""

import pytest

from fixtures import make_pdf
from rebuttal_check import check_items, load, parse_letter
from rebuttal_check.checks import OK, OLD_PRESENT, WORDING


def check(tmp_path, quote, source, fmt="latex", pdf=None, old=None):
    """Status and findings of one quoted passage against one line of LaTeX source and/or a PDF."""
    if fmt == "latex":
        said = f"It now reads: ``{quote}''" if old is None else f"We removed ``{old}''."
        letter = f"\\begin{{comment}}C.\\end{{comment}}\n\\begin{{reply}}\n{said}\n\\end{{reply}}\n"
    else:
        letter = f'### Comment 1\n> C.\n\nResponse: It now reads: "{quote}"\n'
    files = []
    if source is not None:
        tex = tmp_path / "paper.tex"
        tex.write_text("\\begin{document}\nSome words come first. " + source + " More words follow here.\n"
                       "\\end{document}\n", encoding="utf-8")
        files.append(str(tex))
    if pdf is not None:
        files.append(str(make_pdf(tmp_path / "paper.pdf", [["Some words come first. " + pdf +
                                                            " More words follow here."]])))
    (res,) = check_items(parse_letter(letter, fmt), load(files))
    return res


A = "The accuracy rose to {} on the held-out set."

DIFFERENT = [
    # (letter format, quote, manuscript source)
    ("latex", A.format("$0.91$"), A.format("$0.84$")),
    ("markdown", A.format("0.91"), A.format("$0.84$")),
    ("markdown", A.format("$0.91$"), A.format("$0.84$")),
    ("latex", A.format("$0.91$"), A.format("0.84")),
    ("latex", A.format("0.91"), A.format("$0.84$")),
    ("latex", A.format("$0.91$"), A.format(r"\(0.84\)")),
    ("latex", A.format(r"$1.2\times10^{-5}$"), A.format(r"$1.2\times10^{-6}$")),
    ("markdown", A.format("1.2e-5"), A.format(r"$1.2\times10^{-6}$")),
    ("latex", A.format(r"$\frac{1}{2}$"), A.format(r"$\frac{2}{1}$")),
    ("latex", A.format("$[12, 15]$"), A.format("$[2, 40]$")),
    ("latex", A.format("$(0.2, 0.5)$"), A.format("$(0.5, 0.2)$")),
    ("latex", A.format("$1.204$"), A.format("$1{,}204$")),
    # At the start and at the end of a quote.
    ("latex", "The accuracy rose to $0.91$.", "The accuracy rose to $0.84$."),
    ("latex", "The accuracy rose to 0.91.", "The accuracy rose to $0.84$."),
    ("latex", "$0.91$ was the accuracy on the held-out set.", "$0.84$ was the accuracy on the held-out set."),
    ("latex", "The excess grows with building density~\\cite{jones2021}.",
     "The excess grows with building density~\\cite{smith2009}."),
    # Citation keys inside a sentence.
    ("latex", "As shown by \\citet{jones2021}, the excess grows on calm nights.",
     "As shown by \\citet{smith2009}, the excess grows on calm nights."),
    ("latex", "The excess grows \\citep{a,b} on calm nights in summer.",
     "The excess grows \\citep{a,c} on calm nights in summer."),
    ("markdown", "The excess grows \\cite{jones2021} on calm nights in summer.",
     "The excess grows \\cite{smith2009} on calm nights in summer."),
]

SAME = [
    ("latex", A.format("$0.91$"), A.format("$0.91$")),
    ("markdown", A.format("0.91"), A.format("$0.91$")),
    ("markdown", A.format("$0.91$"), A.format("$ 0.91 $")),
    ("latex", A.format("$0.91$"), A.format("0.91")),
    ("latex", A.format("0.91"), A.format("$0.91$")),
    ("latex", A.format("$n = 1204$"), A.format("$n=1{,}204$")),
    ("latex", A.format("$n = 1,204$"), A.format("$n=1\\,204$")),
    ("markdown", A.format("1,204"), A.format("$1{,}204$")),
    ("markdown", A.format("1204"), A.format("$1{,}204$")),
    ("latex", A.format("$p < .05$"), A.format("$p<0.05$")),
    ("markdown", A.format("p < 0.05"), A.format("$p<0.05$")),
    ("markdown", A.format("p < .05"), A.format("$p<0.05$")),
    ("latex", A.format("$(100, 200)$"), A.format("$(100,200)$")),
    ("latex", A.format(r"$1.2\times10^{-5}$"), A.format(r"$1.2 \times 10^{-5}$")),
    ("markdown", A.format("1.2e-5"), A.format(r"$1.2\times10^{-5}$")),
    ("markdown", A.format("1.2 \u00d7 10\u207b\u2075"), A.format(r"$1.2\times10^{-5}$")),
    ("latex", A.format("$1/2$"), A.format(r"$\frac12$")),
    ("latex", A.format("$x_1^2$"), A.format("$x^2_1$")),
    ("markdown", A.format("R 0.91"), A.format("$R^2$ $0.91$")),
    ("markdown", A.format("[2, 40]"), A.format("$[2, 40]$")),
    ("latex", A.format(r"\textcolor{blue}{$0.91$}"), A.format(r"$\textcolor{red!50}{0.91}$")),
    ("latex", A.format(r"$0.91\hspace{2mm}$"), A.format("$0.91$")),
    ("latex", A.format("$0.91$ $\\pm$ $0.02$"), A.format("$0.91\\pm0.02$")),
    # The value of a macro of the authors' own is unknown.
    ("latex", A.format("$n = 1204$"), A.format(r"$n = \nTrain$")),
    ("markdown", A.format("n = 1204"), A.format(r"$n = \nTrain$")),
    ("latex", A.format(r"$\nTrain$"), A.format("$1204$")),
    ("latex", A.format("$0.91$"), A.format(r"\bestAcc{}")),
    ("latex", "The accuracy rose to $0.91$.", r"The accuracy rose to \bestAcc."),
    ("markdown", A.format("0.91"), A.format(r"\bestAcc{}")),
    ("latex", A.format("$0.91$"), A.format(r"{\bfseries $0.91$}")),
    ("latex", "The accuracy rose to $0.91$.", "The accuracy rose to $0.91$ and $0.84$."),
    ("latex", "The excess grows \\citep{a,b} on calm nights in summer.",
     "The excess grows \\citep{b, a} on calm nights in summer."),
    ("latex", "The excess grows \\cite{a}, \\cite{b} on calm nights in summer.",
     "The excess grows \\cite{a,b} on calm nights in summer."),
    ("latex", "The excess grows with building density \\cite{a}.",
     "The excess grows with building density \\cite{a}. \\citet{b} disagree."),
    ("markdown", "The excess grows [15] on calm nights in summer.",
     "The excess grows [12] on calm nights in summer."),
]


@pytest.mark.parametrize("fmt,quote,source", DIFFERENT)
def test_different_values_are_reported(tmp_path, fmt, quote, source):
    res = check(tmp_path, quote, source, fmt)
    assert res.status == WORDING
    assert res.findings[0].differences


@pytest.mark.parametrize("fmt,quote,source", SAME)
def test_same_values_written_differently_are_ok(tmp_path, fmt, quote, source):
    assert check(tmp_path, quote, source, fmt).status == OK


def test_the_differing_values_are_shown(tmp_path):
    (f,) = check(tmp_path, A.format("$0.91$"), A.format("$0.84$")).findings
    assert f.differences == ['"$0.91$" -> "$0.84$"']
    assert "$0.84$" in f.closest
    (f,) = check(tmp_path, A.format("0.91"), A.format("$0.84$"), "markdown").findings
    assert f.differences == ['"0.91" -> "$0.84$"']
    (f,) = check(tmp_path, "The excess grows with density \\cite{jones2021} here.",
                 "The excess grows with density \\cite{smith2009} here.").findings
    assert f.differences == ['"[cite:jones2021]" -> "[cite:smith2009]"']


@pytest.mark.parametrize("quote,printed,status", [
    (A.format("$0.91$"), A.format("0.91"), OK),
    (A.format("$0.91$"), A.format("0.84"), WORDING),
    ("The accuracy rose to $0.91$.", "The accuracy rose to 0.91.", OK),
    ("The accuracy rose to $0.91$.", "The accuracy rose to 0.84.", WORDING),
    (A.format("$1.2\\times10^{-5}$"), A.format("1.2 \u00d7 10-5"), OK),
    (A.format("$2^{10}$"), A.format("210"), OK),
    (A.format("$n=1{,}204$"), A.format("n = 1,204"), OK),
    (A.format("$n=1{,}204$"), A.format("n = 1,240"), WORDING),
])
def test_formula_in_the_letter_against_a_pdf(tmp_path, quote, printed, status):
    assert check(tmp_path, quote, None, pdf=printed).status == status


def test_value_found_in_the_pdf_settles_an_unmatched_source(tmp_path):
    res = check(tmp_path, A.format("$0.91$"), A.format(r"$\ifdraft 0.84\else 0.91\fi$"), pdf=A.format("0.91"))
    assert res.status == OK


def test_old_text_with_another_value_is_gone(tmp_path):
    old = "The accuracy rose to $0.84$ on the held-out set."
    assert check(tmp_path, None, A.format("$0.91$"), old=old).status == OK
    assert check(tmp_path, None, A.format("$0.84$"), old=old).status == OLD_PRESENT
