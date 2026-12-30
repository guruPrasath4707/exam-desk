"""Markdown with maths, and the text format for summaries. No web, no database.

Maths is turned into MathML here, in Python, so pages need no JavaScript.
"""

import html
import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, field
from typing import NamedTuple

from latex2mathml.converter import convert
from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin

# --- Maths

# The converter copies some text through unchanged, so its result is not trusted.
# Only these tags and attributes may come out. Anything else is shown as typed.
MATH_TAGS = {
    "math", "mfrac", "mi", "mn", "mo", "mover", "mpadded", "mphantom", "mroot", "mrow", "mspace",
    "msqrt", "mstyle", "msub", "msubsup", "msup", "mtable", "mtd", "mtext", "mtr", "munder",
    "munderover",
}
MATH_ATTRIBUTES = {
    "accent", "columnalign", "columnlines", "columnspacing", "depth", "display", "displaystyle",
    "fence", "form", "height", "largeop", "linebreak", "linethickness", "lspace", "mathvariant",
    "maxsize", "minsize", "movablelimits", "rowlines", "rowspacing", "rspace", "scriptlevel",
    "separator", "stretchy", "symmetric", "voffset", "width",
}
# The converter drops environments it does not know, which would change the meaning.
ENVIRONMENTS = {"align", "align*", "aligned", "array", "bmatrix", "Bmatrix", "cases", "matrix",
                "pmatrix", "vmatrix", "Vmatrix"}
NAMESPACE = "{http://www.w3.org/1998/Math/MathML}"


def to_mathml(formula: str, block: bool = False) -> str:
    """Raises ValueError if the formula cannot be read safely and completely."""
    if formula.count("{") - formula.count(r"\{") != formula.count("}") - formula.count(r"\}"):
        raise ValueError("a { or } is missing")
    if not set(re.findall(r"\\(?:begin|end)\{([^}]*)\}", formula)) <= ENVIRONMENTS:
        raise ValueError("it uses an unknown environment")
    # Words inside \text{...} are copied unchanged, so make them safe first.
    source = re.sub(r"(\\text\w*\{)([^{}]*)(\})",
                    lambda m: m[1] + html.escape(m[2].replace(r"\&", "&"), quote=False) + m[3], formula)
    # The converter knows aligned equations only by this name.
    source = re.sub(r"\\(begin|end)\{(?:aligned|align)\}", r"\\\1{align*}", source)
    try:
        result = convert(source, display="block" if block else "inline")
        tree = ElementTree.fromstring(result)
    except Exception as error:  # the converter raises many kinds
        raise ValueError(str(error) or type(error).__name__) from error
    for part in tree.iter():
        if part.tag.removeprefix(NAMESPACE) not in MATH_TAGS or not part.tag.startswith(NAMESPACE):
            raise ValueError("it holds something that is not maths")
        if not set(part.attrib) <= MATH_ATTRIBUTES:
            raise ValueError("it holds something that is not maths")
        if "\\" in (part.text or "") or "\\" in (part.tail or ""):
            raise ValueError(f"{part.text} is not known")
    return result


def draw_formula(formula: str, options: dict) -> str:
    formula = formula.strip()
    try:
        return to_mathml(formula, options["display_mode"])
    except ValueError:
        return f'<span class="unreadable">Formula not readable: <code>{html.escape(formula)}</code></span>'


# --- Markdown

def make_markdown() -> MarkdownIt:
    # html=False shows typed HTML as text. Unsafe links are refused by the library.
    md = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")
    dollarmath_plugin(md, renderer=draw_formula, allow_labels=False, double_inline=True)

    def link_open(self, tokens, index, options, env):
        tokens[index].attrSet("rel", "noreferrer")
        return self.renderToken(tokens, index, options, env)

    md.add_render_rule("link_open", link_open)
    return md


MARKDOWN = make_markdown()


def to_html(text: str) -> str:
    """Safe to put into a page as it is."""
    return MARKDOWN.render(text)


def formula_problems(text: str) -> list[str]:
    """The formulas in this text that cannot be shown."""
    bad = []
    for token in MARKDOWN.parse(text):
        for part in (token, *(token.children or [])):
            if part.type.startswith("math"):
                formula = part.content.strip()
                try:
                    to_mathml(formula, part.type != "math_inline")
                except ValueError:
                    bad.append(formula)
    return bad


# --- The summary format

class Point(NamedTuple):
    kind: str  # "summary" or "formula"
    topic_id: str | None
    body: str
    file: str
    page: str


@dataclass
class Summary:
    points: list[Point] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # nothing is saved if there are any


CITATION = re.compile(r"\[([^\[\]\n]+?)\s+p\.?\s*(\d+(?:\s*[-–]\s*\d+)?)\]\s*$")
HEADINGS = {"summary": "summary", "formulas": "formula", "missing": "missing"}


def split_citation(text: str) -> tuple[str, str, str] | None:
    """'The mean. [notes.pdf p. 12]' -> ('The mean.', 'notes.pdf', '12')"""
    found = CITATION.search(text)
    if not found:
        return None
    return text[:found.start()].strip(), found[1].strip(), re.sub(r"\s", "", found[2]).replace("–", "-")


def read_summary(text: str, topics: list[tuple[str, str]]) -> Summary:
    """Read points, one block each, separated by empty lines. See docs/design.md."""
    result = Summary()
    by_name = {title.lower(): topic_id for topic_id, title in topics}
    by_name |= {topic_id.lower(): topic_id for topic_id, _ in topics}
    kind = topic = None
    block: list[str] = []
    block_line = 0

    def end_block() -> None:
        body = "\n".join(block)
        block.clear()
        if not body:
            return
        where = f"line {block_line}"
        if kind is None:
            result.problems.append(f"{where}: start with # Summary, # Formulas or # Missing")
            return
        cited = split_citation(body)
        if cited is None:
            result.problems.append(f"{where}: this point does not end in a source like [notes.pdf p. 12]")
            return
        words, file, page = cited
        if not words:
            result.problems.append(f"{where}: there is a source but no text")
        elif "/" in file or "\\" in file:
            result.problems.append(f"{where}: write only the file name in the source, without folders")
        elif re.search(r"!\[[^\]]*\]\(", words):
            result.problems.append(f"{where}: a picture cannot be part of a note. Add it as a file")
        else:
            result.points.append(Point(kind, topic, words, file, page))

    lines = text.removeprefix("\ufeff").replace("\r\n", "\n").split("\n")
    for number, line in enumerate(lines, 1):
        line = line.rstrip()
        heading = re.fullmatch(r"(##?) +(.+)", line)
        if heading or not line:
            end_block()
        if heading and heading[1] == "#":
            topic = None
            kind = HEADINGS.get(heading[2].strip().lower())
            if kind is None:
                result.problems.append(f"line {number}: {heading[2]} is not one of Summary, Formulas, Missing")
                kind = "unknown"
        elif heading:
            topic = by_name.get(heading[2].strip().lower())
            if topic is None:
                result.problems.append(f"line {number}: this unit has no topic {heading[2]}")
        elif line and kind == "missing":
            if re.match(r"[-*] +\S", line):
                result.missing.append(line[1:].strip())
            else:
                result.problems.append(f"line {number}: under # Missing, every line starts with -")
        elif line:
            if not block:
                block_line = number
            block.append(line)
    end_block()
    if not result.points and not result.missing and not result.problems:
        result.problems.append("The text is empty.")
    return result
