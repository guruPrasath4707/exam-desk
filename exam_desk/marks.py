"""The marks sums. No web and no database here, so it can be read and tested alone.

Fraction keeps every number exact. 50 marks split over 3 tests is 50/3 each,
which a decimal number can only come close to.
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import NamedTuple


class Component(NamedTuple):
    """One thing that gives marks, like a unit test."""
    name: str
    part: str  # "internal" or "paper"
    weight: Fraction  # how much of the 100 it is worth
    maximum: Fraction  # what it is marked out of
    score: Fraction | None  # None means not graded yet


class Grade(NamedTuple):
    letter: str
    lowest: int


@dataclass
class Summary:
    earned: Fraction
    lost: Fraction  # marks gone on graded parts; ungraded parts are not lost
    internal: Fraction  # how much of the 100 is internal
    reachable: Fraction  # internal marks still possible
    highest_total: Fraction
    grade: str | None  # the grade that highest_total gives
    finished: bool  # everything is graded
    has_paper: bool
    paper_maximum: Fraction | None = None
    # For each grade the paper mark it needs, or None if out of reach.
    # Empty when there is no paper, or when it is graded already.
    paper_marks: list[tuple[str, int | None]] = field(default_factory=list)
    target: tuple[str, int] | None = None  # the highest grade still reachable
    problem: str | None = None


def summary(components: list[Component], grades: list[Grade]) -> Summary | None:
    """Everything the marks page shows for one course. Grades go from high to low."""
    if not components:
        return None

    graded = [c for c in components if c.score is not None]
    internal = [c for c in components if c.part == "internal"]
    paper = next((c for c in components if c.part == "paper"), None)

    earned = sum((c.weight * c.score / c.maximum for c in graded), Fraction(0))
    lost = sum((lost_on(c) for c in components), Fraction(0))
    internal_weight = sum((c.weight for c in internal), Fraction(0))
    reachable = internal_weight - sum((lost_on(c) for c in internal), Fraction(0))
    result = Summary(
        earned=earned, lost=lost, internal=internal_weight, reachable=reachable,
        highest_total=100 - lost, grade=grade_for(100 - lost, grades),
        finished=len(graded) == len(components), has_paper=paper is not None)

    total_weight = sum((c.weight for c in components), Fraction(0))
    if total_weight != 100:
        result.problem = f"The weights add up to {show(total_weight)}, not 100."
        return result

    if paper and paper.score is None:
        result.paper_maximum = paper.maximum
        for grade in grades:
            missing = grade.lowest - reachable
            mark = max(0, math.ceil(missing * paper.maximum / paper.weight))
            result.paper_marks.append((grade.letter, mark if mark <= paper.maximum else None))
        result.target = next(((g, m) for g, m in result.paper_marks if m is not None), None)
    return result


def lost_on(component: Component) -> Fraction:
    if component.score is None:
        return Fraction(0)
    return component.weight * (component.maximum - component.score) / component.maximum


def grade_for(total: Fraction, grades: list[Grade]) -> str | None:
    """The highest grade whose lowest mark is reached. 90.99 is not yet 91."""
    return next((g.letter for g in grades if total >= g.lowest), None)


# --- Targets: what each test needs so that the best grade stays possible

class Aim(NamedTuple):
    letter: str
    share: Fraction  # of everything not graded yet, from 0 to 1


class Review(NamedTuple):
    name: str
    score: Fraction
    maximum: Fraction
    target: int
    letter: str
    gap: Fraction  # how far below the target, as a share; 0 if reached


def aim(components: list[Component], grades: list[Grade]) -> Aim | None:
    """The best grade still possible, and the share of the open marks it needs.

    The room to lose marks is spread evenly over everything still open.
    """
    result = summary(components, grades)
    if result is None or result.problem or result.finished:
        return None
    still_open = 100 - result.lost - result.earned
    for grade in grades:
        share = (grade.lowest - result.earned) / still_open
        if share <= 1:
            return Aim(grade.letter, max(share, Fraction(0)))
    return None


def target(share: Fraction, maximum: Fraction) -> int:
    return math.ceil(share * maximum)


def review(components: list[Component], grades: list[Grade]) -> list[Review]:
    """Every graded part beside the target it had, going by the parts before it."""
    reviews = []
    for number, part in enumerate(components):
        if part.score is None:
            continue
        before = components[:number] + [c._replace(score=None) for c in components[number:]]
        goal = aim(before, grades)
        if goal:
            reviews.append(Review(
                part.name, part.score, part.maximum, target(goal.share, part.maximum), goal.letter,
                max(goal.share - part.score / part.maximum, Fraction(0))))
    return reviews


# --- Reading and showing numbers

def read_number(text: str) -> Fraction:
    text = text.strip()
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4})?", text):
        raise ValueError("must be a number like 41 or 41.5")
    return Fraction(text)


def read_weight(text: str) -> Fraction:
    """A weight may also be a fraction: 50 marks over 3 tests is 50/3 each."""
    top, slash, bottom = text.partition("/")
    try:
        weight = read_number(top) / (read_number(bottom) if slash else 1)
    except (ValueError, ZeroDivisionError):
        raise ValueError("must be a number like 12.5 or a fraction like 50/3") from None
    if not 0 < weight <= 100:
        raise ValueError("must be more than 0 and at most 100")
    return weight


def show(value: Fraction) -> str:
    """At most 2 decimals. Only for showing: never calculate with the result."""
    rounded = (Decimal(value.numerator) / value.denominator).quantize(
        Decimal("0.01"), ROUND_HALF_UP)
    return f"{rounded:f}".rstrip("0").rstrip(".")


def show_weight(value: Fraction) -> str:
    """Exact: 12.5 stays 12.5, and 16.666... becomes 50/3."""
    exact = Decimal(value.numerator) / value.denominator
    if Fraction(exact) == value:
        return f"{exact.normalize():f}"
    return f"{value.numerator}/{value.denominator}"


# --- Starting points for a marking scheme

SCHEMES = {
    "theory": ("Theory: 60 internal, 40 paper", 50, [
        ("CLA-2", "internal", "10", "10"), ("Semester paper", "paper", "40", "75")]),
    "practical": ("Theory with practical: 45 tests, 15 practical, 40 paper", 45, [
        ("Practical", "internal", "15", "15"), ("Semester paper", "paper", "40", "75")]),
    "project": ("Project: 20 tests, 60 project, 20 report and viva", 20, [
        ("Project", "internal", "60", "60"), ("Report and viva", "internal", "20", "20")]),
}


def starting_scheme(kind: str, tests: int, maximum: str) -> list[dict]:
    """The rows of a scheme, with the weight of the unit tests shared equally."""
    _, for_tests, others = SCHEMES[kind]
    each = show_weight(Fraction(for_tests, tests))
    rows = [(f"Unit test {n}", "internal", each, maximum) for n in range(1, tests + 1)]
    return [dict(zip(("name", "part", "weight", "maximum"), row)) for row in rows + others]


# --- CGPA and attendance

def cgpa(results: Iterable[tuple[Fraction, Fraction]]) -> str | None:
    """Regulation R 8.6: the SGPAs weighed by credits, rounded to 2 decimals."""
    results = list(results)
    credits = sum(c for _, c in results)
    if not credits:
        return None
    exact = sum(s * c for s, c in results) / credits
    return str((Decimal(exact.numerator) / exact.denominator).quantize(
        Decimal("0.01"), ROUND_HALF_UP))


ATTENDANCE_NEEDED = 75


def attendance(held: int, attended: int) -> tuple[str | None, bool | None]:
    """The percentage, rounded down so 74.96 never shows as 75, and if it is enough."""
    if not held:
        return None, None
    tenths = attended * 1000 // held
    return show(Fraction(tenths, 10)), attended * 100 >= ATTENDANCE_NEEDED * held
