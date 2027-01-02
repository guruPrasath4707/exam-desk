"""The text format for questions, and pictures inside them. No web, no database."""

import html
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import NamedTuple

from . import notes

TYPES = ("mcq", "short", "problem", "derivation", "trace", "design")
FIELDS = ("unit", "topic", "type", "marks", "exam", "year", "source", "file", "page")
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif")  # no SVG: it can carry scripts
IMAGE = re.compile(r"!\[([^\]\n]*)\]\(([^)\n]*)\)")


class Picture(NamedTuple):
    side: str  # question or answer
    file: str
    description: str


class Question(NamedTuple):
    unit_id: str
    topic_id: str | None
    type: str | None
    marks: int
    exam: str | None
    year: int | None
    source: str | None
    file: str | None
    page: str | None
    body: str
    answer: str | None
    key_points: tuple[str, ...]

    @property
    def pictures(self) -> list[Picture]:
        return [Picture(side, file.strip(), text.strip())
                for side, words in (("question", self.body), ("answer", self.answer or ""))
                for text, file in IMAGE.findall(words)]


@dataclass
class Bank:
    questions: list[Question] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # nothing is saved if there are any


def make(values: dict[str, str], body: str, answer: str, key_points: list[str],
         topics: dict[str, dict[str, str]]) -> tuple[Question | None, list[str]]:
    """Check one question. `topics` is unit id -> lowercase title or id -> topic id."""
    values = {name: (values.get(name) or "").strip() for name in FIELDS}
    body, answer = body.strip(), answer.strip()
    problems = []
    unit = values["unit"]
    if not unit:
        problems.append("the unit is missing")
    elif unit not in topics:
        problems.append(f"there is no unit {unit}")
    topic = None
    if values["topic"] and unit in topics:
        topic = topics[unit].get(values["topic"].lower())
        if topic is None:
            problems.append(f"{values['topic']} is not a topic of {unit}")
    if values["type"] and values["type"] not in TYPES:
        problems.append(f"the type {values['type']} is not one of {', '.join(TYPES)}")
    marks = values["marks"]
    if not (marks.isascii() and marks.isdigit() and 1 <= int(marks) <= 100):
        problems.append("the marks must be a whole number from 1 to 100" if marks else "the marks are missing")
    year = values["year"]
    if year and not re.fullmatch(r"(19|20)\d\d", year):
        problems.append("the year must look like 2026")
    if values["page"] and not re.fullmatch(r"\d+(\s*[-–]\s*\d+)?", values["page"]):
        problems.append("the page must look like 12 or 12-13")
    if "/" in values["file"] or "\\" in values["file"]:
        problems.append("write only the file name, without folders")
    if not body:
        problems.append("the question text is missing")
    for text, file in IMAGE.findall(f"{body}\n{answer}\n" + "\n".join(key_points)):
        name = file.strip()
        if not text.strip():
            problems.append(f"the picture {name} needs a description in the square brackets")
        if "/" in name or "\\" in name or PurePosixPath(name).suffix.lower() not in PICTURES:
            problems.append(f"{name or 'a picture'} must be a png, jpg, webp or gif in the unit's folder")
    if any(IMAGE.search(point) for point in key_points):
        problems.append("a key point cannot hold a picture")
    if problems:
        return None, problems
    return Question(
        unit, topic, values["type"] or None, int(marks), values["exam"] or None, int(year) if year else None,
        values["source"] or None, values["file"] or None,
        re.sub(r"\s", "", values["page"]).replace("–", "-") or None, body, answer or None,
        tuple(p.strip() for p in key_points if p.strip())), []


def is_bank(text: str) -> bool:
    first = next((line.strip().lower() for line in text.removeprefix("\ufeff").splitlines() if line.strip()), "")
    return first == "## question"


def read_bank(text: str, topics: dict[str, dict[str, str]]) -> Bank:
    """Read questions, each starting with '## Question'. See docs/design.md."""
    bank = Bank()
    lines = text.removeprefix("\ufeff").replace("\r\n", "\n").split("\n")
    starts = [n for n, line in enumerate(lines) if re.fullmatch(r"##\s+question\s*", line, re.I)]
    if not starts or any(line.strip() for line in lines[:starts[0]]):
        bank.problems.append("Every question starts with a line ## Question, and nothing comes before the first one")
        return bank
    for start, end in zip(starts, starts[1:] + [len(lines)]):
        values, parts, part, problems = {}, {"body": [], "answer": [], "key points": []}, None, []
        for line in lines[start + 1:end]:
            heading = re.fullmatch(r"###\s+(.+?)\s*", line)
            if heading:
                part = heading[1].lower()
                if part not in ("answer", "key points"):
                    problems.append(f"### {heading[1]} is not one of Answer, Key points")
                    part = "body"
            elif part is None:  # the fields, until the first empty line
                found = re.fullmatch(r"(\w+):\s*(.*)", line)
                if found and found[1].lower() in FIELDS:
                    values[found[1].lower()] = found[2]
                elif not line.strip():
                    part = "body" if values else None
                elif found:
                    problems.append(f"{found[1]} is not a field. Use {', '.join(FIELDS)}")
                else:
                    problems.append("an empty line must come between the fields and the question")
                    part = "body"
                    parts["body"].append(line)
            else:
                parts[part].append(line)
        points = []
        for line in parts["key points"]:
            if re.match(r"[-*]\s+\S", line):
                points.append(line[1:].strip())
            elif line.strip():
                problems.append("under ### Key points, every line starts with -")
        question, more = make(values, "\n".join(parts["body"]), "\n".join(parts["answer"]), points, topics)
        bank.problems += [f"question at line {start + 1}: {p}" for p in problems + more]
        if question and not problems:
            bank.questions.append(question)
    return bank


def to_html(text: str, address: Callable[[int], str | None]) -> str:
    """The text with its pictures. `address` gives the n-th picture's address, or None if its file is gone."""
    done, last = [], 0
    for number, found in enumerate(IMAGE.finditer(text)):
        done.append(notes.to_html(text[last:found.start()]))
        words, url = html.escape(found[1].strip()), address(number)
        done.append(f'<p class="picture"><img src="{html.escape(url)}" alt="{words}"></p>' if url
                    else f'<p class="picture"><strong>Picture not found:</strong> {words}</p>')
        last = found.end()
    return "".join(done) + notes.to_html(text[last:])


def formula_problems(question: Question) -> list[str]:
    return [f for text in (question.body, question.answer or "", *question.key_points)
            for f in notes.formula_problems(IMAGE.sub("", text))]
