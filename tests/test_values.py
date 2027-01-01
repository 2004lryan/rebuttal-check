"""Numbers in formulas, signs, comparisons, intervals and citation keys must agree, not only the words."""

import itertools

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


R = "The rate was set to {} for all of the runs."
T = "The effect was significant ({}) in all three groups."
POWERS = ["1e-4", "$1e-4$", r"$1\times10^{-4}$", "$10^{-4}$", "10$^{-4}$", r"1$\times$10$^{-4}$", r"\num{1e-4}",
          r"$\num{1e-4}$", r"10\textsuperscript{-4}", r"$1\mathrm{e}{-4}$"]
MARKDOWN_POWERS = ["1e-4", "1E-4", "10^-4", "10^{-4}", "10\u207b\u2074", "1 \u00d7 10\u207b\u2074", "1x10^-4",
                   "10<sup>-4</sup>", "$10^{-4}$", r"$1\times10^{-4}$"]


@pytest.mark.parametrize("source", POWERS)
def test_ways_to_write_a_power_of_ten(tmp_path, source):
    for fmt, quotes in (("latex", POWERS), ("markdown", MARKDOWN_POWERS)):
        for quote in quotes:
            for sentence in (R, "The rate was set to {}."):
                assert check(tmp_path, sentence.format(quote), sentence.format(source), fmt).status == OK, (fmt, quote)


@pytest.mark.parametrize("source", ["1e-3", "1e4", "2e-4", "$10^{-3}$", "$10^{4}$", r"$2\times10^{-4}$", "$11^{-4}$",
                                    r"$1.1\times10^{-4}$", r"\num{1e-3}", r"\num{1e4}", r"2$\times$10$^{-4}$"])
def test_other_powers_of_ten_are_reported(tmp_path, source):
    for fmt, quotes in (("latex", POWERS), ("markdown", MARKDOWN_POWERS)):
        for quote in quotes:
            assert check(tmp_path, R.format(quote), R.format(source), fmt).status == WORDING, (fmt, quote)


SAME_NUMBERS = [
    ("markdown", T.format("p < .05"), T.format("p < 0.05")),
    ("markdown", T.format("p < 0.05"), T.format("p < .05")),
    ("latex", T.format("p < .05"), T.format("p < 0.05")),
    ("latex", T.format("p < 0.05"), T.format("p < .05")),
    ("markdown", T.format("p < .05"), T.format("$p$ < 0.05")),
    ("latex", T.format("$p <$ .05"), T.format("$p$ < 0.05")),
    ("markdown", T.format("r = -.35"), T.format("r = -0.35")),
    ("markdown", T.format("r = -0.35"), T.format("$r$ = $-$.35")),
    ("markdown", ".05 was the level of all the tests.", "0.05 was the level of all the tests."),
    ("markdown", "0.05 was the level of all the tests.", ".05 was the level of all the tests."),
    ("markdown", "The level of all the tests was .05.", "The level of all the tests was 0.05."),
    ("markdown", T.format("p = .03, 95% CI [.20, .50]"), T.format("p = 0.03, 95\\% CI [0.20, 0.50]")),
    # Powers of ten with a factor, and lists of them.
    ("markdown", R.format("2.5e-4"), R.format(r"2.5$\times$10$^{-4}$")),
    ("latex", R.format(r"$2.5 \times$ 10$^{-4}$"), R.format(r"$2.5\times10^{-4}$")),
    ("markdown", R.format("5 \u00d7 10\u2075"), R.format(r"$5\times10^5$")),
    ("markdown", R.format("1e-3, 1e-4, and 1e-5"), R.format("$10^{-3}$, $10^{-4}$, and $10^{-5}$")),
    ("markdown", R.format("-1e-4"), R.format("$-10^{-4}$")),
    ("markdown", R.format("2\u00b9\u2070"), R.format("$2^{10}$")),
    ("latex", R.format("$10^5$"), R.format(r"\num{e5}")),
    # The same formula, typed partly as text.
    ("markdown", A.format("$R^2$ = 0.91"), A.format("$R^2 = 0.91$")),
    ("latex", A.format("R$^2$ = 0.91"), A.format("$R^2$ = 0.91")),
    ("latex", A.format("$-80^\\circ$C"), A.format("$-80\\,^\\circ\\mathrm{C}$")),
    ("latex", "The area of each of the sites was 3.5 m$^2$.", "The area of each of the sites was $3.5\\,\\mathrm{m}^2$."),
    # Ranges, deviations and fractions.
    ("latex", A.format("$5$--$10$"), A.format(r"\numrange{5}{10}")),
    ("latex", A.format("$5-10$"), A.format(r"\numrange{5}{10}")),
    ("latex", A.format(r"91.2\textpm0.3"), A.format(r"91.2\textpm0.3")),
    ("latex", A.format(r"$91.2\pm0.3$"), A.format(r"$91.2_{\pm 0.3}$")),
    ("latex", A.format("$1/2$"), A.format(r"\nicefrac{1}{2}")),
    # Longer than eight words.
    ("latex", "The difference was significant, $t(28) = 2.10$, $p = .045$, $d = 0.77$.",
     "The difference was significant, t(28) = 2.10, p = 0.045, d = 0.77."),
]

OTHER_NUMBERS = [
    ("markdown", T.format("p < .05"), T.format("p < 0.5")),
    ("markdown", T.format("p < .05"), T.format("p < 0.005")),
    ("markdown", T.format("p < .05"), T.format("p < 1.05")),
    ("markdown", T.format("p < .05"), T.format("p > 0.05")),
    ("markdown", T.format("r = .35"), T.format("r = -0.35")),
    ("markdown", T.format("version v.2"), T.format("version v 0.2")),
    ("markdown", "We describe it in Section 5. 12 samples were used.",
     "We describe it in Section 5. 0.12 samples were used."),
    ("markdown", R.format("1e-3, 1e-4, and 1e-5"), R.format("$10^{-3}$, $10^{-4}$, and $10^{-6}$")),
    ("markdown", R.format("-1e-4"), R.format("$10^{-4}$")),
    ("latex", A.format("$5$--$10$"), A.format(r"\numrange{5}{12}")),
    ("latex", A.format(r"$91.2\pm0.3$"), A.format(r"$91.2_{\pm 0.4}$")),
    ("latex", A.format("R$^2$ = 0.91"), A.format("$R^2 = 0.81$")),
    ("latex", A.format("$0.91$ now"), A.format("$0.91$")),
]


@pytest.mark.parametrize("fmt,quote,source", SAME_NUMBERS)
def test_same_numbers_written_differently_are_ok(tmp_path, fmt, quote, source):
    assert check(tmp_path, quote, source, fmt).status == OK


@pytest.mark.parametrize("fmt,quote,source", OTHER_NUMBERS)
def test_other_numbers_are_reported(tmp_path, fmt, quote, source):
    assert check(tmp_path, quote, source, fmt).status == WORDING


@pytest.mark.parametrize("quote,printed,status", [
    ("1e-4", "1 \u00d7 10-4", OK),
    ("$10^{-4}$", "1e-4", OK),
    (r"$1\times10^{-4}$", "10-4", OK),
    (r"$1\times10^{-4}$", "10", OK),  # without the superscript
    (".05", "0.05", OK),
    ("$10^{-4}$", "1e-3", WORDING),
    ("$10^{-4}$", "1e4", WORDING),
    (r"$1\times10^{-4}$", "2 \u00d7 10-4", WORDING),
    (".05", "0.5", WORDING),
])
def test_numbers_against_a_pdf(tmp_path, quote, printed, status):
    for sentence in (R, "The rate was set to {}."):
        assert check(tmp_path, sentence.format(quote), None, "markdown", pdf=sentence.format(printed)).status == status


M = "The mean error was {} on the unseen cities."

ORDER_AND_POINT = [
    # A quote, the same passage with another number: in plain text on one side and in a formula on the other.
    ("0.5", "5"), ("5", "0.5"), ("2.3", "3.2"), ("0.91", "91"), ("1.204", "1204"), ("1204", "1.204"), ("1,500", "1.500"),
    ("3.0", "3"), ("20", "2.0"), ("(2, 57)", "(57, 2)"), ("[0.12, 0.45]", "[0.45, 0.12]"), ("0.12/0.45", "0.45/0.12"),
    ("3:1", "1:3"), ("224 by 128", "128 by 224"),
]


@pytest.mark.parametrize("quote,source", ORDER_AND_POINT)
def test_numbers_are_compared_in_full_and_in_order(tmp_path, quote, source):
    quoted, written = quote.replace(" by ", r" \times "), source.replace(" by ", r" \times ")
    for sentence in (M, "{} was the mean error on the unseen cities.", "On the unseen cities the mean error was {}."):
        for fmt, q, s in [("markdown", quote.replace("by", "\u00d7"), f"${written}$"),
                          ("latex", f"${quoted}$", source.replace("by", r"$\times$")),
                          ("latex", f"${quoted}$", f"${written}$")]:
            assert check(tmp_path, sentence.format(q), sentence.format(s), fmt).status == WORDING, (fmt, q, s)
            same = s.replace(written, quoted) if "$" in s and written in s else quote.replace("by", r"$\times$")
            assert check(tmp_path, sentence.format(q), sentence.format(same), fmt).status == OK, (fmt, q, same)


def test_old_text_whose_number_was_changed_in_a_formula_is_gone(tmp_path):
    assert check(tmp_path, None, M.format("$5$"), old=M.format("0.5")).status == OK
    assert check(tmp_path, None, M.format("$0.5$"), old=M.format("0.5")).status == OLD_PRESENT


AT_THE_EDGES = [
    # (quote, what the manuscript has)
    ("$p < 0.05$ was the chosen level for all tests.", "$p$ > 0.05 was the chosen level for all tests."),
    ("$p < 0.05$ was the chosen level for all tests.", "p > 0.05 was the chosen level for all tests."),
    ("$0.84$ was the mean score for all tests.", "1.84 was the mean score for all tests."),
    ("$0.84$ was the mean score for all tests.", "10.84 was the mean score for all tests."),
    (".84 was the mean score for all tests.", "1.84 was the mean score for all tests."),
    ("84 was the mean score for all tests.", "0.84 was the mean score for all tests."),
    ("For all tests the mean score was $5$.", "For all tests the mean score was 5.3."),
    ("For all tests the mean score was 5.", "For all tests the mean score was 5.3."),
    ("For all tests the mean score was 1.", "For all tests the mean score was 1,204."),
    ("$R^2 = 0.84$ on the unseen test cities.", "$R^2$ = -0.84 on the unseen test cities."),
    ("$R^5 = 0.84$ on the unseen test cities.", "$R^2$ = 0.84 on the unseen test cities."),
    ("-0.84 was the mean change at night.", "0.84 was the mean change at night."),
    ("$-0.84$ was the mean change at night.", "0.84 was the mean change at night."),
    ("The model was fitted. -0.84 was the mean change.", "The model was fitted.\n0.84 was the mean change."),
]


@pytest.mark.parametrize("quote,source", AT_THE_EDGES)
def test_numbers_at_the_edges_of_a_quote_are_compared_in_full(tmp_path, quote, source):
    for fmt in ("latex", "markdown"):
        assert check(tmp_path, quote, "\n" + source, fmt).status == WORDING
        assert check(tmp_path, quote, "\n" + quote, fmt).status == OK


def test_another_citation_at_the_start_of_a_quote_is_reported(tmp_path):
    source = "\\citet{smith2020} used $12$ stations in a single city."
    for fmt in ("latex", "markdown"):
        for number in ("12", "$12$"):
            quote = "\\citet{%s} used " + number + " stations in a single city."
            assert check(tmp_path, quote % "wong2018", source, fmt).status == WORDING
            assert check(tmp_path, quote % "smith2020", source, fmt).status == OK


SCRIPTS = [
    # (Markdown, LaTeX in the letter, LaTeX in the manuscript, with another number)
    ("12 m\u00b2", r"12\,m\textsuperscript{2}", "$12$~m$^2$", "$12$~m$^3$"),
    ("12 m2", "12 m$^2$", r"$12\,\mathrm{m}^2$", r"$12\,\mathrm{m}^3$"),
    ("12 m^2", "$12$ m$^2$", r"12 m\textsuperscript{2}", r"12 m\textsuperscript{3}"),
    ("450 W/m\u00b2", "450 W/m$^2$", r"$450$\,W/m$^2$", r"$450$\,W/m$^3$"),
    ("1.2 g/cm\u00b3", r"1.2 g/cm\textsuperscript{3}", r"$1.2$\,g/cm$^3$", r"$1.2$\,g/cm$^2$"),
    ("9.8 m/s\u00b2", "9.8 m/s$^2$", r"$9.8$\,m/s$^2$", r"$9.8$\,m/s$^3$"),
    ("5 m s\u207b\u00b9", r"5 m\,s\textsuperscript{-1}", r"$5$\,m\,s$^{-1}$", r"$5$\,m\,s$^{-2}$"),
    ("5% CO\u2082", r"5\% CO\textsubscript{2}", r"$5\%$ CO$_2$", r"$5\%$ CO$_3$"),
    ("5% H2O", r"5\% H$_2$O", r"$5\%$ H\textsubscript{2}O", r"$5\%$ H\textsubscript{3}O"),
    ("an R\u00b2 of 0.9", r"an R\textsuperscript{2} of 0.9", "an R$^2$ of $0.9$", "an R$^3$ of $0.9$"),
    ("2 mM Ca\u00b2\u207a", r"2 mM Ca\textsuperscript{2+}", "$2$ mM Ca$^{2+}$", "$2$ mM Ca$^{3+}$"),
]


@pytest.mark.parametrize("markdown,latex,source,other", SCRIPTS)
def test_superscripts_and_subscripts_of_units_and_symbols(tmp_path, markdown, latex, source, other):
    for sentence in ("Every site had {} during the summer.", "During the summer every site had {}.",
                     "{} were measured at every site in summer."):
        for fmt, quote in (("markdown", markdown), ("latex", latex)):
            assert check(tmp_path, sentence.format(quote), sentence.format(source), fmt).status == OK, quote
            assert check(tmp_path, sentence.format(quote), sentence.format(other), fmt).status != OK, quote


@pytest.mark.parametrize("fmt,quote,source", [
    ("latex", r"The plot had \SI{12}{m^2} in the shade.", "The plot had $12$ m$^2$ in the shade."),
    ("markdown", "The plot had 5mg/kg in the soil.", r"The plot had \qty{5}{mg/kg} in the soil."),
    ("markdown", "The plot had 2\u00b9\u2070 cells in total.", r"The plot had 2\textsuperscript{10} cells in total."),
    ("latex", "The plot had $2^{10}$ cells in total.", r"The plot had 2\textsuperscript{10} cells in total."),
    ("latex", "The value rose, $t_{28} = 2.1$, in summer.", "The value rose, $t(28) = 2.1$, in summer."),
    ("markdown", "The value fell to -80 \u00baC in the freezer.", "The value fell to $-80\\,^\\circ$C in the freezer."),
    ("markdown", "The effect was small (p &lt; .05) in summer.", "The effect was small ($p < 0.05$) in summer."),
])
def test_other_notations_of_the_same_value_are_ok(tmp_path, fmt, quote, source):
    assert check(tmp_path, quote, source, fmt).status == OK


@pytest.mark.parametrize("fmt,quote,source", [
    ("latex", "For all $0 < a < 1$ the sum is finite.", r"For all $0 \leq a < 1$ the sum is finite."),
    ("markdown", "For all 0 < a < 1 the sum is finite.", r"For all $0 < a \leq 1$ the sum is finite."),
    ("markdown", "The ratio (95% interval [CI] -0.58 to 0.89) fell.", "The ratio (95\\% interval [CI] $0.58$ to $0.89$) fell."),
    ("markdown", "The rate was not 12 in the summer.", "The rate was $12$ in the summer."),
    ("markdown", "The rate was .05 in the summer.", "The rate was 05 in the summer."),
])
def test_other_differences_beside_a_formula_are_reported(tmp_path, fmt, quote, source):
    assert check(tmp_path, quote, source, fmt).status == WORDING


@pytest.mark.parametrize("quote,printed,status", [
    ("$0.5$", "5", WORDING),
    ("$5$", "0.5", WORDING),
    ("$2.3$", "3.2", WORDING),
    ("$1/2$", "1", OK),  # a fraction whose parts are not on one line
    ("$1/2$", "1/2", OK),
    (r"$3\times10^{-4}$", "3 \u00d7 10-", OK),  # without the superscript
    ("3e-4", "3 \u00d7 10-", WORDING),
])
def test_full_numbers_against_a_pdf(tmp_path, quote, printed, status):
    assert check(tmp_path, M.format(quote), None, "markdown", pdf=M.format(printed)).status == status


# One list of results, divided into formulas and text in every usual way.
DIVISIONS = [
    ("$p < 0.001$", "$p$ $<$ $0.001$", "$p <$ 0.001", "p < 0.001"),
    ("$R^2 = 0.81$", "$R^2$ = 0.81", "$R^2 =$ 0.81", "$R^2$ $=$ $0.81$"),
    (r"$45\,\mathrm{m}^2$", "45~m$^2$", r"45~$\mathrm{m^2}$", r"$45\,\mathrm{m^2}$"),
]
LISTS = ["The model fitted well (" + ", ".join(x) + r") \citep{lee2020} in both of the cities."
         for x in itertools.product(*DIVISIONS)]
LISTS.append(r"The model fitted well ($p < 0.001, R^2 = 0.81, 45\,\mathrm{m}^2$) \citep{lee2020} in both of the cities.")


@pytest.mark.parametrize("fmt", ["latex", "markdown"])
def test_neighbouring_formulas_divided_in_other_places_are_ok(tmp_path, fmt):
    for known in (LISTS[0], LISTS[21], LISTS[-1]):
        for other in LISTS:
            for quote, source in ((known, other), (other, known)):
                res = check(tmp_path, quote, source, fmt)
                assert res.status == OK, (quote, source, res.findings[0].differences)


@pytest.mark.parametrize("changed", [("0.001", "0.002"), ("0.81", "0.87"), ("45", "46"), ("<", ">"), ("lee2020", "kim2021")])
def test_another_value_among_neighbouring_formulas_is_reported(tmp_path, changed):
    for known in (LISTS[0], LISTS[-1]):
        for other in LISTS[::3]:
            for quote, source in ((known, other.replace(*changed)), (other, known.replace(*changed))):
                assert check(tmp_path, quote, source).status == WORDING, (quote, source)


@pytest.mark.parametrize("quote,source", [
    (r"We used Adam with $\beta_1 = 0.9$, $\beta_2$ = 0.999 and a batch size of 32.",
     r"We used Adam with $\beta_1 = 0.9$, $\beta_2 = 0.999$ and a batch size of 32."),
    (r"Levels of CO$_2$ \citep{lee2020} have risen in every decade.",
     r"Levels of $\mathrm{CO_2}$ \citep{lee2020} have risen in every decade."),
    (r"The flux was 3.5~W\,m$^{-2}$ \citep{lee2020} higher in the city.",
     r"The flux was $3.5$~W\,m$^{-2}$ \citep{lee2020} higher in the city."),
    (r"The sum $x$ = $3, y$ = 4 holds for all of the cities.", "The sum $x = 3$, $y = 4$ holds for all of the cities."),
    # At the start and at the end.
    (r"$5\,\mathrm{m}^2$, $n$ = 12 was the size of all of the plots.", "5~m$^2, n = 12$ was the size of all of the plots."),
    (r"The fit was good in all of the cities, CO$_2$ \citep{lee2020}.",
     r"The fit was good in all of the cities, $\mathrm{CO_2}$ \citep{lee2020}."),
    # An interval that is a formula on one side only, or in part.
    ("The scores had a mean of 5 [$3$, $7$], $p = 0.04$, in all groups.",
     "The scores had a mean of 5 [3, 7], $p = 0.04$, in all groups."),
    ("The scores had a mean of 5~m$^2$, [3, 7] in all groups.", r"The scores had a mean of $5\,\mathrm{m}^2, [3, 7]$ in all groups."),
])
def test_formulas_divided_in_other_places_are_ok(tmp_path, quote, source):
    for a, b in ((quote, source), (source, quote)):
        for fmt in ("latex", "markdown"):
            res = check(tmp_path, a, b, fmt)
            assert res.status == OK, (fmt, a, b, res.findings[0].differences)


BESIDE_A_MACRO = [
    # (letter format, the quote, and the source with another value at {})
    ("latex", r"We used 12 \ours{} models in each of the cities.", r"We used {} \ours{} models in each of the cities.", "12", "15"),
    ("latex", r"We used $12$ \ours{} models in each of the cities.", r"We used {} \ours{} models in each of the cities.", "12", "15"),
    ("latex", r"The AUC of 0.84 for \ours{} is higher than before.", r"The AUC of {} for \ours{} is higher than before.", "0.84", "0.91"),
    ("latex", r"The AUC of 0.84 for \ours{} is higher than before.", r"The AUC of {} for \ours{} is higher than before.", "$0.84$", "$0.91$"),
    ("markdown", "We used 12 CNN models in each of the cities.", r"We used {} \cnn{} models in each of the cities.", "12", "15"),
    ("latex", r"$\beta =$ 80 \ours{} models in each of the cities.", r"$\beta =$ {} \ours{} models in each of the cities.", "80", "86"),
    ("markdown", "In each of the cities we compared it with CNN 12.", r"In each of the cities we compared it with \cnn{} {}.", "12", "15"),
    ("markdown", "In each of the cities we ran CNN for 12 h.", r"In each of the cities we ran \cnn{} for {} h.", "12", "15"),
    ("latex", r"In the cities we ran \ours{} $x = 1$, $y$ = 2 for a day.", r"In the cities we ran \ours{} $x = {}$, $y = 2$ for a day.", "1", "3"),
    # Beside a citation or cross-reference.
    ("latex", r"In 2019, \citet{lee2020} reported the same effect.", r"In {}, \citet{lee2020} reported the same effect.", "2019", "2018"),
    ("markdown", "Table 2 and Figure 3 show the mean error for each site.",
     r"Table {} and Figure~\ref{fig:a} show the mean error for each site.", "2", "4"),
    ("latex", r"The r $>$ 67 \citep{lee2020} holds in all of the cities.", r"The $r{}$ 67 \citep{lee2020} holds in all of the cities.", ">", "="),
]


@pytest.mark.parametrize("fmt,quote,source,same,other", BESIDE_A_MACRO)
def test_numbers_beside_a_macro_or_citation_are_compared(tmp_path, fmt, quote, source, same, other):
    fill = source.replace("{}", "\0").replace("\\ours\0", "\\ours{}").replace("\\cnn\0", "\\cnn{}")
    assert check(tmp_path, quote, fill.replace("\0", same), fmt).status == OK
    assert check(tmp_path, quote, fill.replace("\0", other), fmt).status == WORDING


@pytest.mark.parametrize("fmt,quote,source", [
    ("markdown", "CNN with 12 layers was trained in each of the cities.", r"The rate was 15. \cnn{} with 12 layers was trained in each of the cities."),
    ("markdown", "Net 4 models were trained in each of the cities.", r"It began in 2019. \net{} models were trained in each of the cities."),
    ("markdown", "In each of the cities we trained 12 models for a day.", r"In each of the cities we trained \nmodels{} models for a day."),
    ("latex", r"The accuracy was 84.2 $\pm$ 0.3 on the held-out set.", r"The accuracy was \best{} on the held-out set."),
    ("latex", r"The accuracy was $84.2 \pm 0.3$ on the held-out set.", r"The accuracy was \best{} $\pm$ 0.3 on the held-out set."),
])
def test_a_macro_may_print_numbers_that_the_words_beside_it_lack(tmp_path, fmt, quote, source):
    assert check(tmp_path, quote, source, fmt).status == OK


@pytest.mark.parametrize("quote,source", [
    (r"This was shown by \citet{lee2020} and \citet{kim2021} for other cities.",
     r"This was shown by \citet{lee2020} and \citet{diaz2011} for other cities."),
    (r"We compare our model with \cnn{} \citep{kim2021} on both of the tasks.",
     r"We compare our model with \cnn{} \citep{diaz2011} on both of the tasks."),
    (r"We use the learning rate $\eta$ \citep{kim2021} for all of the runs.",
     r"We use the learning rate $\eta$ \citep{diaz2011} for all of the runs."),
    (r"Mortality rose by $5\%$ (see \citealp{kim2021}) in most of the cities.",
     r"Mortality rose by $5\%$ (see \citealp{diaz2011}) in most of the cities."),
])
def test_each_citation_is_compared(tmp_path, quote, source):
    assert check(tmp_path, quote, quote).status == OK
    assert check(tmp_path, quote, source).status == WORDING


def test_a_comparison_and_a_minus_at_the_end_of_a_formula(tmp_path):
    quote = "The change was $<-$60 in all of the rural stations."
    assert check(tmp_path, quote, "The change was $<-60$ in all of the rural stations.").status == OK
    assert check(tmp_path, quote, "The change was $>-$60 in all of the rural stations.").status == WORDING


def test_a_range_written_with_a_word(tmp_path):
    quote = "Wavelengths of 400 to 700 nm were used in every measurement."
    assert check(tmp_path, quote, r"Wavelengths of $400$--$700$\,nm were used in every measurement.").status == OK
    assert check(tmp_path, quote, r"Wavelengths of $400$--$800$\,nm were used in every measurement.").status == WORDING


def test_a_word_before_a_formula_is_not_printed_by_it(tmp_path):
    quote = r"$6.73$ and \ours{} 1.8 were the values in each of the cities."
    assert check(tmp_path, quote, r"$6.73$ and \ours{} $1.8$ were the values in each of the cities.").status == OK
    assert check(tmp_path, quote, r"$9.91$ and \ours{} $1.8$ were the values in each of the cities.").status == WORDING


def test_a_number_command_with_an_uncertainty_and_an_exponent(tmp_path):
    quote = r"The values were \num{1.2 \pm 0.3 e-4} in all of the cities."
    source = r"The values were (1.2 $\pm$ 0.3) $\times$ 10$^{-4}$ in all of the cities."
    assert check(tmp_path, quote, source).status == OK
    assert check(tmp_path, source, quote).status == OK
    assert check(tmp_path, quote, source.replace("-4", "-5")).status == WORDING


UNITS = [r"12 m$^2$", r"$12$\,m$^2$", r"$12\,\mathrm{m}^2$", r"\SI{12}{\metre\squared}", r"\qty{12}{\square\metre}"]


@pytest.mark.parametrize("sentence", ["{} of leaf area was measured for each of the trees.",
                                      "{} ($n = 9$) of leaf area was measured for each of the trees.",
                                      "A total of {} of leaf area was measured for each of the trees.",
                                      "The leaf area measured for each of the trees was {}."])
def test_units_written_as_commands_in_the_letter(tmp_path, sentence):
    for quote in UNITS[3:]:
        for source in UNITS:
            res = check(tmp_path, sentence.replace("{}", quote), sentence.replace("{}", source))
            assert res.status == OK, (quote, source, res.findings[0].differences)
        for source in UNITS:
            res = check(tmp_path, sentence.replace("{}", quote), sentence.replace("{}", source.replace("12", "13")))
            assert res.status == WORDING, (quote, source)


@pytest.mark.parametrize("quote,source,status", [
    (r"\SI{12}{\kilogram} of dry leaves was measured for each tree.", "12 kg of dry leaves was measured for each tree.", OK),
    (r"\SI{12}{\kilogram} of dry leaves was measured for each tree.", "12 g of dry leaves was measured for each tree.", WORDING),
    (r"\SI{5}{\milli\metre} of rain fell on each of the days.", "5 mm of rain fell on each of the days.", OK),
    (r"A wind of \SI{5}{\metre\per\second} blew on each of the days.",
     r"A wind of \SI{5}{\metre\per\second} blew on each of the days.", OK),
    # Units without plain letters are not compared, but the numbers beside them are.
    (r"\SI{5}{\metre\per\second} of wind blew on each of the days.",
     r"5~m\,s$^{-1}$ of wind blew on each of the days.", OK),
    (r"On each of the days blew a wind of \SI{5}{\kilo\ohm}.", r"On each of the days blew a wind of 5~k$\Omega$.", OK),
    (r"A wind of \SI{5}{\metre\per\second} blew at 12 of the sites.",
     "A wind of 5~m/s blew at 13 of the sites.", WORDING),
    (r"A wind of \SI{5}{\metre\per\second} blew on each of the days.",
     "A wind of 6~m/s blew on each of the days.", WORDING),
])
def test_other_units_written_as_commands(tmp_path, quote, source, status):
    assert check(tmp_path, quote, source).status == status


def test_a_minus_after_another_number(tmp_path):
    quote = r"The values were \num{8.81e-3} $-$3.41 in both of the two groups."
    source = r"The values were $8.81\times10^{-3}$ {} in both of the two groups."
    assert check(tmp_path, quote, source.replace("{}", "$-3.41$", 1)).status == OK
    assert check(tmp_path, quote, source.replace("{}", "$3.41$", 1)).status == WORDING


@pytest.mark.parametrize("source,status", [("[2, 728]", OK), ("[2, $728$]", OK), ("$[2, 728]$", OK),
                                           ("[7, $728$]", WORDING), ("$[2, 729]$", WORDING)])
def test_an_interval_at_an_edge_of_a_quote(tmp_path, source, status):
    for sentence in ("{} were the two values returned by the search in each run.",
                     "The search returned two values in each of the runs, namely {}."):
        assert check(tmp_path, sentence.replace("{}", "[2, 728]"), sentence.replace("{}", source)).status == status


def test_two_intervals_at_the_start_of_a_quote(tmp_path):
    quote = "[625, 156]; [381, 458] were the values returned by the search in each run."
    assert check(tmp_path, quote, quote.replace("[625, 156]", "[$625$, $156$]")).status == OK
    assert check(tmp_path, quote, quote.replace("[625, 156]", "$[625, 157]$")).status == WORDING


def test_a_superscript_above_a_subscript_does_not_break_the_line_of_a_pdf(tmp_path):
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(tmp_path / "paper.pdf"))
    x = 72
    # As pdflatex prints $\eta_p^2$: the PDF reader takes "p = .14) in both of the" for the line after the next.
    for text, size, rise, back in (("The model fitted the data well (F(1, 46) = 7.31, N", 11, 0, 0), ("2", 8, 4, 0),
                                   ("p", 8, -3, 1), (" = .14) in both of the", 11, 0, 0)):
        c.setFont("Helvetica", size)
        x -= back * c.stringWidth("2", "Helvetica", 8)
        c.drawString(x, 720 + rise, text)
        x += c.stringWidth(text, "Helvetica", size)
    c.setFont("Helvetica", 11)
    c.drawString(72, 706, "cities. Another plain sentence follows here to fill the line of the page.")
    c.save()
    quote = "The model fitted the data well ($F(1,46) = 7.31$, $N_p^2$ = .14) in both of the cities."

    def status(text):
        letter = f"\\begin{{comment}}C.\\end{{comment}}\n\\begin{{reply}}\nIt now reads: ``{text}''\n\\end{{reply}}\n"
        (res,) = check_items(parse_letter(letter, "latex"), load([str(tmp_path / "paper.pdf")]))
        return res.status

    assert status(quote) == OK
    assert status(quote.replace("$N_p^2$ = .14", "$N_p^2 = .14$")) == OK
    assert status(quote.replace(".14", ".41")) != OK
    assert status(quote.replace("7.31", "7.13")) != OK


@pytest.mark.parametrize("quote", ["Each curve was measured on a fine grid {} for a total of some hours in the day.",
                                   "Each curve was measured on a fine grid {}."])
def test_a_formula_that_the_pdf_reader_puts_on_another_line(tmp_path, quote):
    printed = "Each curve was measured on a fine grid for a total of some hours in the day. G \u2265 3."
    assert check(tmp_path, quote.replace("{}", "$G \\geq 3$"), None, pdf=printed).status == OK
    assert check(tmp_path, quote.replace("{}", "$G \\geq 4$"), None, pdf=printed).status == WORDING
    in_place = "Each curve was measured on a fine grid G = 5 for a total of some hours in the day. G = 3."
    assert check(tmp_path, quote.replace("{}", "$G = 3$"), None, pdf=in_place).status == WORDING
