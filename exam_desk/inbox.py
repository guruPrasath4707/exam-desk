"""Guesses where a new file belongs, from its name and its headings.

Sums only: no web, no database, no files. A guess is shown with its reason and
does nothing until the owner confirms it.
"""

import re
from typing import NamedTuple

ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}
NUMBER = re.compile(r"\b(?:units?|u|modules?|mod|chapters?|chap|ch)\s*0*(\d{1,2}|iii|ii|iv|vi|v|i)\b")
# Words that say nothing about the subject.
COMMON = {"and", "the", "for", "with", "from", "into", "unit", "units", "notes", "note", "module",
          "chapter", "lecture", "summary", "formulas", "missing", "theory", "introduction", "basic",
          "basics", "using", "types", "problem", "problems", "question", "questions", "answer", "answers",
          "solved", "example", "examples", "paper", "important", "application", "applications"}


class Unit(NamedTuple):
    id: str
    number: int
    title: str
    topics: list[tuple[str, str]]  # id, title


class Course(NamedTuple):
    id: str
    code: str
    name: str
    units: list[Unit]


class Guess(NamedTuple):
    unit: str | None
    topic: str | None
    why: str  # shown to the owner
    sure: bool = False  # the name gives the course and nothing disagrees, so it is ticked at first


# The first one that fits wins: "syllabus notes" is a syllabus, "test 1 slides" are slides.
SORTS = [("syllabus", r"\bsyllabus\b"), ("slides", r"\b(slides?|pptx?|lecture|lec)\b"),
         ("paper", r"\b(qps?|questions?|papers?|pyqs?|previous|exam|cla|(ct|ft|cat|test) ?(\d|i+v?)?)\b"),
         ("book", r"\b(book|textbook|edition)\b"), ("notes", r"\b(notes?|handwritten|summary|handout)\b")]


def guess_sort(path: str) -> str:
    """What kind of file the name says it is. Empty if it does not say."""
    text = " ".join(words(path))
    return next((sort for sort, pattern in SORTS if re.search(pattern, text)), "")


def words(text: str) -> list[str]:
    """'DAA_Unit-3(Greedy).pdf' -> daa, unit, 3, greedy, pdf"""
    text = re.sub(r"([a-z])([A-Z0-9])", r"\1 \2", text)
    return re.findall(r"[a-z]+|\d+", text.lower())


def telling(text: str) -> set[str]:
    return {w.removesuffix("s") for w in words(text) if len(w) > 3 and w not in COMMON}


def short_names(course: Course) -> set[str]:
    """What people call a course: the initials of its name, and the word in its id."""
    parts = [w for w in re.findall(r"[a-z]+", course.name.lower()) if w not in {"and", "of", "the", "to", "for", "in"}]
    initials = "".join(w[0] for w in parts)
    last = course.id.lower().split("-")[-1]
    return {n for n in (initials, last) if len(n) > 1 and n.isalpha()}


def find_course(text: str, courses: list[Course]) -> tuple[Course | None, str]:
    plain, found = re.sub(r"[^a-z0-9]", "", text.lower()), set(words(text))
    for course in courses:
        if course.code and re.sub(r"[^a-z0-9]", "", course.code.lower()) in plain:
            return course, course.code
    named = [(c, n) for c in courses for n in sorted(short_names(c) & found)]
    if len({c.id for c, _ in named}) == 1:
        return named[0][0], named[0][1].upper()
    scores = {c.id: len(telling(c.name) & telling(text)) for c in courses}
    best = max(scores.values(), default=0)
    winners = [c for c in courses if scores[c.id] == best]
    if best and len(winners) == 1:
        return winners[0], winners[0].name
    return None, ""


def find_by_title(text: str, units: list[Unit]) -> tuple[Unit | None, str | None, str]:
    """The unit, and the topic if one fits, whose title shares the most words with the text."""
    have, scores = telling(text), []
    for unit in units:
        for topic, title in ((None, unit.title), *unit.topics):
            if want := telling(title):
                hits = len(want & have)
                # One word is enough if it is the whole title.
                if hits and (hits > 1 or hits == len(want)):
                    scores.append((hits, hits / len(want), unit, topic, title))
    if not scores:
        return None, None, ""
    top = max(s[:2] for s in scores)
    best = [s for s in scores if s[:2] == top]
    if len({s[2].id for s in best}) > 1:
        return None, None, ""  # two units fit equally well, so neither is named
    _, _, unit, topic, title = best[0]
    return unit, topic if len(best) == 1 else None, title


def guess(path: str, headings: str, courses: list[Course]) -> Guess:
    """`path` is inside the inbox, so a folder name helps too. `headings` is for texts."""
    name = path.rsplit(".", 1)[0]
    course, by = find_course(name, courses)
    text = f"{name} {headings}"
    if course is None:
        unit, topic, title = find_by_title(text, [u for c in courses for u in c.units])
        return Guess(unit.id, topic, f"Only a guess: it says {title}") if unit else Guess(None, None, "")
    if not course.units:
        return Guess(None, None, f"It says {by}, but that course has no unit list yet")
    unit, topic, title = find_by_title(text, course.units)
    found = NUMBER.search(" ".join(words(name)))
    if found:
        number = ROMAN.get(found[1]) or int(found[1])
        numbered = next((u for u in course.units if u.number == number), None)
        if numbered is None:
            return Guess(None, None, f"It says {by}, but that course has no unit {number}")
        if unit is not None and unit.id != numbered.id:
            return Guess(numbered.id, None, f"It says {by} and unit {number}, but {title} is in unit {unit.number}")
        return Guess(numbered.id, topic, f"It says {by} and unit {number}", True)
    if unit:
        return Guess(unit.id, topic, f"It says {by} and {title}", True)
    return Guess(None, None, f"It says {by}, but not which unit")
