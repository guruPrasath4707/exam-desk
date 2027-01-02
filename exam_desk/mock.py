"""Building and marking a mock: sums only, no web and no database."""

from collections import Counter
from fractions import Fraction
from typing import NamedTuple


class Part(NamedTuple):
    name: str
    asked: int
    counted: int
    marks: int


class Candidate(NamedTuple):
    id: int
    marks: int
    topic: str | None


class Lack(NamedTuple):
    part: Part
    found: int


def maximum(parts: list[Part]) -> int:
    return sum(p.counted * p.marks for p in parts)


def build(parts: list[Part], bank: list[Candidate]) -> tuple[list[tuple[Part, Candidate]], list[Lack]]:
    """Questions for each part, spread over the topics, and the parts that lack some.

    The bank comes in the order to prefer: never tried, failed, oldest.
    """
    left, used, chosen, lacking = list(bank), Counter(), [], []
    for part in parts:
        found = []
        for _ in range(part.asked):
            fitting = [q for q in left if q.marks == part.marks]
            if not fitting:
                break
            best = min(fitting, key=lambda q: used[q.topic])  # the first of the least used topics
            left.remove(best)
            used[best.topic] += 1
            found.append((part, best))
        chosen += found
        if len(found) < part.asked:
            lacking.append(Lack(part, len(found)))
    return chosen, lacking


class Marked(NamedTuple):
    part: str
    counted: int
    marks: int
    topic: str | None
    score: Fraction | None  # None: not answered
    reason: str | None


NOT_ANSWERED = "not answered"


def problems(marked: list[Marked]) -> list[str]:
    found = []
    for name in dict.fromkeys(m.part for m in marked):
        own = [m for m in marked if m.part == name]
        answered = sum(m.score is not None for m in own)
        if answered > own[0].counted:
            found.append(f"{name}: only {own[0].counted} of {len(own)} questions count. Leave {answered - own[0].counted} empty.")
    for number, m in enumerate(marked, 1):
        if m.score is not None and m.score > m.marks:
            found.append(f"Question {number} is worth {m.marks}.")
        elif m.score is not None and m.score < m.marks and not m.reason:
            found.append(f"Question {number}: say where the marks went.")
    return found


def score(marked: list[Marked]) -> Fraction:
    return sum((m.score for m in marked if m.score is not None), Fraction(0))


def lost_by_reason(marked: list[Marked]) -> list[tuple[str, Fraction]]:
    """Most marks first. Questions that should have been answered count as not answered."""
    lost: dict[str, Fraction] = {}
    for m in marked:
        if m.score is not None and m.score < m.marks:
            lost[m.reason or ""] = lost.get(m.reason or "", Fraction(0)) + m.marks - m.score
    for name in dict.fromkeys(m.part for m in marked):
        own = [m for m in marked if m.part == name]
        open_ones = own[0].counted - sum(m.score is not None for m in own)
        if open_ones > 0:
            lost[NOT_ANSWERED] = lost.get(NOT_ANSWERED, Fraction(0)) + open_ones * own[0].marks
    return sorted(lost.items(), key=lambda item: -item[1])


def by_topic(marked: list[Marked]) -> list[tuple[str, Fraction, int]]:
    """Topic, marks got, marks possible, weakest first. Only what was answered."""
    got: dict[str, list] = {}
    for m in marked:
        if m.score is not None and m.topic:
            entry = got.setdefault(m.topic, [Fraction(0), 0])
            entry[0] += m.score
            entry[1] += m.marks
    return sorted(((t, s, m) for t, (s, m) in got.items()), key=lambda item: item[1] / item[2])


def rate(got: Fraction, possible: int) -> str:
    """One rating per topic, however many questions it had."""
    return "solid" if got == possible else "shaky" if got * 2 >= possible else "weak"


def result(got: Fraction, possible: int) -> str:
    return "full" if got == possible else "partial" if got else "failed"
