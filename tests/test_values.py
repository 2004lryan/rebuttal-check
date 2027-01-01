"""Numbers in formulas, signs, comparisons, intervals and citation keys must agree, not only the words."""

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


E = "The effect was {} in summer."
CI = "We report a confidence interval of {} in summer."

OTHER_SYMBOLS = [
    # (letter format, quote, manuscript source)
    ("latex", E.format("-0.35 degrees (p > 0.05)"), E.format("0.35 degrees (p < 0.05)")),
    ("markdown", E.format("-0.35 degrees"), E.format("0.35 degrees")),
    ("markdown", E.format("0.35 degrees"), E.format("-0.35 degrees")),
    ("markdown", E.format("\u22120.35 degrees"), E.format("$0.35$ degrees")),
    ("markdown", E.format("0.35 degrees"), E.format("$-0.35$ degrees")),
    ("markdown", E.format("0.35 degrees"), E.format("$-$0.35 degrees")),
    ("latex", E.format("$-0.35$ degrees"), E.format("$0.35$ degrees")),
    ("latex", E.format("$-0.35$ degrees"), E.format("0.35 degrees")),
    ("latex", E.format(r"$-\frac{1}{2}$"), E.format(r"$\frac{1}{2}$")),
    ("latex", E.format("$x-1$"), E.format("$x+1$")),
    ("latex", E.format("$10^{-3}$"), E.format("$10^{3}$")),
    ("markdown", E.format("10^-3"), E.format("$10^{3}$")),
    ("markdown", E.format("1.2e-5"), E.format(r"$1.2\times10^{5}$")),
    ("markdown", E.format("1.2 \u00d7 10\u207b\u2075"), E.format(r"$1.2\times10^{5}$")),
    ("latex", "The effect in summer was $-0.35$.", "The effect in summer was $0.35$."),
    ("latex", "$-0.35$ was the effect in summer.", "$0.35$ was the effect in summer."),
    ("markdown", E.format("significant (p < 0.05)"), E.format("significant (p > 0.05)")),
    ("markdown", E.format("significant (p < 0.05)"), E.format("significant (p = 0.05)")),
    ("markdown", E.format("significant (p < 0.05)"), E.format("significant ($p>0.05$)")),
    ("markdown", E.format("significant (p < 0.05)"), E.format("significant ($p$ $>$ 0.05)")),
    ("markdown", E.format("significant (p < 0.05)"), E.format("significant ($p >$ 0.05)")),
    ("markdown", E.format("significant (p \u2264 0.05)"), E.format(r"significant ($p \geq 0.05$)")),
    ("markdown", E.format("significant (p \u2264 0.05)"), E.format(r"significant ($p \geq$ 0.05)")),
    ("latex", E.format("significant ($p<0.05$)"), E.format("significant ($p>0.05$)")),
    ("latex", E.format("significant ($p$ $<$ $0.05$)"), E.format("significant ($p>0.05$)")),
    ("latex", E.format("significant ($p$ < 0.05)"), E.format("significant ($p > 0.05$)")),
    ("latex", E.format(r"significant (p \textless{} 0.05)"), E.format("significant (p > 0.05)")),
    ("latex", E.format(r"larger for $x \le y$"), E.format(r"larger for $x \ge y$")),
    # No way around the differing symbol by splitting a number or by a neighbouring formula.
    ("markdown", "The excess was largest (95% CI [0.31, 0.53], p > 0.001) in summer.",
     "The excess was largest (95\\% CI $[0.31, 0.53]$, $p < 0.001$) in summer."),
    ("markdown", "For x \u2264 0 and n \u2192 \u221e the estimator converges under mild conditions.",
     r"For $x \geq 0$ and $n \to \infty$ the estimator converges under mild conditions."),
    # Two integers in brackets are an interval when the words before them say so.
    ("latex", CI.format("[12, 15]"), CI.format("[2, 40]")),
    ("latex", CI.format("[12, 15]"), CI.format("$[2, 40]$")),
    ("latex", CI.format("$[12, 15]$"), CI.format("[2, 40]")),
    ("latex", "The confidence interval was $[12, 15]$.", "The confidence interval was [2, 40]."),
    ("markdown", "All inputs were scaled to [0, 1] before we trained the model.",
     "All inputs were scaled to [0, 255] before we trained the model."),
]

SAME_SYMBOLS = [
    ("markdown", E.format("-0.35 degrees"), E.format("$-0.35$ degrees")),
    ("markdown", E.format("\u22120.35 degrees"), E.format("$-$0.35 degrees")),
    ("markdown", E.format("\u20130.35 degrees"), E.format("-0.35 degrees")),
    ("markdown", E.format("$-$0.35 degrees"), E.format("$-0.35$ degrees")),
    ("latex", E.format("-0.35 degrees"), E.format(r"$-.35$ degrees")),
    ("latex", E.format(r"\textminus 0.35 degrees"), E.format("$-0.35$ degrees")),
    ("latex", E.format("$-0.35$ degrees"), E.format("-$0.35$ degrees")),
    ("markdown", E.format("-1,204 records"), E.format("$-1{,}204$ records")),
    ("markdown", E.format("seen in 5-10 stations"), E.format("seen in 5--10 stations")),
    ("markdown", E.format("seen in 5 - 10 stations"), E.format("seen in $5$--$10$ stations")),
    ("latex", E.format("seen in $5-10$ stations"), E.format("seen in $5$ to $10$ stations")),
    ("markdown", E.format("seen in COVID-19 wards"), E.format("seen in COVID 19 wards")),
    ("markdown", E.format("10^-3"), E.format("$10^{-3}$")),
    ("markdown", E.format("between -10 and -5"), E.format("between $-10$ and $-5$")),
    ("markdown", E.format("significant (p<0.05)"), E.format("significant ($p < 0.05$)")),
    ("markdown", E.format("significant (p < 0.05)"), E.format("significant ($p <$ 0.05)")),
    ("markdown", E.format("significant ($p$ < 0.05)"), E.format("significant ($p < 0.05$)")),
    ("markdown", E.format("significant (p <= 0.05)"), E.format(r"significant ($p \leqslant 0.05$)")),
    ("latex", E.format("significant ($p$ $<$ $0.05$)"), E.format("significant (p < 0.05)")),
    ("latex", E.format("significant (p < 0.05)"), E.format(r"significant (p \textless{} 0.05)")),
    ("latex", E.format("below $0.05$"), E.format("below $<0.05$")),
    ("latex", E.format("at $n = 5$, $k = -3$"), E.format("at $n=5, k=-3$")),
    ("latex", CI.format("[12, 15]"), CI.format("$[12,15]$")),
    ("latex", CI.format("$[12, 15]$"), CI.format("[12, 15]")),
    ("latex", CI.format("[12, 15]"), CI.format("[12,15]")),
    ("markdown", E.format("significant (p < 0.05)"), E.format(r"significant (\pval{})")),
    # Citations, whose numbers change when the manuscript does.
    ("markdown", "The excess grows [3, 5] on calm nights in summer.",
     "The excess grows [4, 6] on calm nights in summer."),
    ("markdown", "We use bootstrap confidence intervals [3, 5] on calm nights.",
     "We use bootstrap confidence intervals [4, 6] on calm nights."),
    ("markdown", "This covers a wide range of applications [3, 5] on calm nights.",
     "This covers a wide range of applications [4, 6] on calm nights."),
]


@pytest.mark.parametrize("fmt,quote,source", OTHER_SYMBOLS)
def test_other_signs_comparisons_and_intervals_are_reported(tmp_path, fmt, quote, source):
    res = check(tmp_path, quote, source, fmt)
    assert res.status == WORDING
    assert res.findings[0].differences


@pytest.mark.parametrize("fmt,quote,source", SAME_SYMBOLS)
def test_same_symbols_written_differently_are_ok(tmp_path, fmt, quote, source):
    assert check(tmp_path, quote, source, fmt).status == OK


def test_the_differing_symbols_are_shown(tmp_path):
    (f,) = check(tmp_path, E.format("-0.35 degrees (p > 0.05)"), E.format("0.35 degrees (p < 0.05)")).findings
    assert f.differences == ['"-0.35" -> "0.35"', '"> 0.05" -> "< 0.05"']
    assert f.closest == "The effect was 0.35 degrees (p < 0.05) in summer"


@pytest.mark.parametrize("quote,printed,status", [
    (E.format("$-0.35$ degrees"), E.format("\u22120.35 degrees"), OK),
    (E.format("$-0.35$ degrees"), E.format("0.35 degrees"), WORDING),
    (E.format("-0.35 degrees"), E.format("0.35 degrees"), WORDING),
    (E.format("significant ($p < 0.05$)"), E.format("significant (p < 0.05)"), OK),
    (E.format("significant ($p < 0.05$)"), E.format("significant (p > 0.05)"), WORDING),
    (E.format("significant ($p < 0.05$)"), E.format("significant (p \u00a1 0.05)"), OK),  # "<" in an old font
    (E.format("$1.2\\times10^{-5}$"), E.format("1.2 \u00d7 10-5"), OK),
    (CI.format("[12, 15]"), CI.format("[12, 15]"), OK),
    (CI.format("[12, 15]"), CI.format("[2, 40]"), WORDING),
])
def test_symbols_against_a_pdf(tmp_path, quote, printed, status):
    assert check(tmp_path, quote, None, pdf=printed).status == status


@pytest.mark.parametrize("quote,source,printed", [
    (E.format("$10^{-5}$"), E.format("$10^{5}$"), E.format("105")),
    (E.format("$10^{-5}$"), E.format("$10^{-6}$"), E.format("10-6")),
    (E.format(r"$\frac{1}{2}$"), E.format(r"$\frac{1}{3}$"), E.format("1 3")),
    (E.format("significant (p < 0.05)"), E.format("significant (p > 0.05)"), E.format("significant (p \u00bf 0.05)")),
])
def test_a_pdf_that_hides_the_difference_does_not_overrule_the_source(tmp_path, quote, source, printed):
    assert check(tmp_path, quote, source, pdf=printed).status == WORDING


def test_an_interval_broken_across_lines_of_a_pdf(tmp_path):
    pdf = make_pdf(tmp_path / "paper.pdf", [["We report a confidence interval of", "[12, 15] in summer and p <",
                                             "0.05 for the change of", "-0.35 degrees in winter."]])
    for quote, status in [("a confidence interval of [12, 15] in summer and p < 0.05 for the change of -0.35", OK),
                          ("a confidence interval of [12, 15] in summer and p > 0.05 for the change of -0.35", WORDING),
                          ("a confidence interval of [12, 15] in summer and p < 0.05 for the change of 0.35", WORDING)]:
        letter = f'### Comment 1\n> C.\n\nResponse: It now reads: "{quote}"\n'
        (res,) = check_items(parse_letter(letter, "markdown"), load([str(pdf)]))
        assert res.status == status, quote


def test_old_text_with_another_comparison_is_gone(tmp_path):
    old = "The effect was significant ($p > 0.05$) in summer."
    assert check(tmp_path, None, E.format("significant ($p < 0.05$)"), old=old).status == OK
    assert check(tmp_path, None, E.format("significant ($p > 0.05$)"), old=old).status == OLD_PRESENT
