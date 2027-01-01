"""Markdown, maths and the summary format, without web or database."""

import re

import pytest

from exam_desk import notes

TOPICS = [("t1", "Moments"), ("t2", "Queueing: M/M/1")]


def test_markdown_becomes_html():
    html = notes.to_html("**Mean** is\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |")
    assert "<strong>Mean</strong>" in html and "<li>one</li>" in html and "<table>" in html


def test_maths_becomes_mathml():
    html = notes.to_html(r"Inline $\frac{a}{b}$ and" "\n\n$$\nE[X]=\\sum_x x\\,p(x)\n$$")
    assert html.count("<math") == 2 and "<mfrac>" in html and 'display="block"' in html
    assert "$" not in html


@pytest.mark.parametrize("formula", [
    r"\begin{aligned}a&=b\\c&=d\end{aligned}", r"\begin{pmatrix}0.5&0.5\\0.2&0.8\end{pmatrix}",
    r"P(A\mid B)=\frac{P(A\cap B)}{P(B)}", r"\binom{n}{k}p^k q^{n-k}", r"\text{if } x<0",
    r"\text{A & B < C}", r"T(n)=2T\left(\frac n2\right)+\Theta(n\log n)",
    r"\sigma_{A=1 \land B<3}(R)\bowtie S"])
def test_formulas_this_syllabus_needs(formula):
    assert notes.formula_problems(f"${formula}$") == []
    assert "<math" in notes.to_html(f"${formula}$")


@pytest.mark.parametrize("formula", [r"\nosuch{x}", r"\frac{1", r"\begin{nosuch}x\end{nosuch}", "x}"])
def test_a_formula_that_cannot_be_read_is_shown_as_typed_and_reported(formula):
    html = notes.to_html(f"See ${formula}$ here")
    assert "<math" not in html and "Formula not readable" in html
    assert notes.formula_problems(f"${formula}$") == [formula]


@pytest.mark.parametrize("text", [
    "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "[x](javascript:alert(1))",
    r"$\text{<script>alert(1)</script>}$", r"$\text{<img src=x onerror=alert(1)>}$",
    # These get past the escaping of \\text, so only the check of the tags stops them.
    r"$\mbox{<script>alert(1)</script>}$", r"$\text{a{<script>alert(1)</script>}}$",
    r"$\mbox{<b>x</b>}$",
    r"$\href{javascript:alert(1)}{x}$", r"$\nosuch{<b>}$", "![x](https://example.com/a.png)",
    "$$\n\\text{</mtext></math><script>alert(1)</script>}\n$$", "[x](data:text/html,<script>)"])
def test_nothing_typed_becomes_active_html(text):
    html = notes.to_html(text)
    assert not re.search(r"<(script|img|iframe|b)\b", html)
    assert not re.search(r"<[^>]*(onerror|javascript:|data:)", html)


def test_links_open_apart_and_do_not_say_where_you_came_from():
    html = notes.to_html("[VisuAlgo](https://visualgo.net/)")
    assert 'href="https://visualgo.net/"' in html and 'rel="noreferrer"' in html


GOOD = """
# Summary

The mean is $E[X]$. [notes.pdf p. 12]

## t2
A queue has
- arrivals
- a server [my slides 2.pdf p. 3-4]

# Formulas

## moments
$$
\\mu_2 = E[X^2] - E[X]^2
$$
[notes.pdf p.13]

# Missing
- A worked example for M/M/1
- Past questions
"""


def test_reading_a_summary():
    result = notes.read_summary(GOOD, TOPICS)
    assert result.problems == []
    assert [(p.kind, p.topic_id, p.file, p.page) for p in result.points] == [
        ("summary", None, "notes.pdf", "12"), ("summary", "t2", "my slides 2.pdf", "3-4"),
        ("formula", "t1", "notes.pdf", "13")]
    assert result.points[0].body == "The mean is $E[X]$."
    assert result.points[1].body == "A queue has\n- arrivals\n- a server"
    assert result.missing == ["A worked example for M/M/1", "Past questions"]


@pytest.mark.parametrize("text, message", [
    ("# Summary\n\nNo source here.\n\nFine. [a.pdf p. 1]", "line 3"),
    ("# Summary\n\nNo page. [a.pdf]", "line 3"),
    ("# Summary\n\n[a.pdf p. 1]", "line 3"),
    ("# Summary\n\n## nowhere\nText [a.pdf p. 1]", "nowhere"),
    ("Text before a heading [a.pdf p. 1]", "# Summary"),
    ("# Other\n\nText [a.pdf p. 1]", "Other"),
    ("# Summary\n\n![x](a.png) [a.pdf p. 1]", "picture"),
    ("# Summary\n\nText [../../secret.pdf p. 1]", "file name"),
    ("# Missing\nnot a list", "line 2"),
    ("", "empty"),
])
def test_a_wrong_summary_says_where(text, message):
    result = notes.read_summary(text, TOPICS)
    assert any(message in p for p in result.problems), result.problems


def test_windows_line_ends_and_a_byte_mark_are_fine():
    result = notes.read_summary("\ufeff" + GOOD.replace("\n", "\r\n"), TOPICS)
    assert result.problems == [] and len(result.points) == 3
