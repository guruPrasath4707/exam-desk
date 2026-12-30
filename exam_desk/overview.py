"""The sums behind the Today and Courses pages. No web and no database here."""

from datetime import date
from fractions import Fraction
from typing import NamedTuple


class Window(NamedTuple):
    """Some days on which tests are held."""
    name: str
    starts: date
    ends: date | None  # None means the last day is not known


class Unit(NamedTuple):
    id: str
    started: bool


class Course(NamedTuple):
    id: str
    credits: float | None
    units: list[Unit]


# --- Countdown

class Countdown(NamedTuple):
    state: str  # "ahead", "now", "over", or "unknown" when there are no dates
    window: Window | None = None
    days: int = 0


def countdown(today: date, windows: list[Window]) -> Countdown:
    if not windows:
        return Countdown("unknown")
    for window in sorted(windows, key=lambda w: w.starts):
        if today < window.starts:
            return Countdown("ahead", window, (window.starts - today).days)
        if window.ends is None or today <= window.ends:
            return Countdown("now", window)
    return Countdown("over")


class Stop(NamedTuple):
    window: Window
    past: bool
    next: bool  # the one the countdown is about


def dates(today: date, windows: list[Window]) -> list[Stop]:
    """All test dates in order."""
    coming = countdown(today, windows).window
    return [Stop(w, w.ends is not None and w.ends < today, w == coming)
            for w in sorted(windows, key=lambda w: w.starts)]


# --- What to study next

class Next(NamedTuple):
    course: str
    unit: str
    left: int  # units of this course not started


def study_order(courses: list[Course]) -> list[Next]:
    """The first unit not started of each course. Most credits not started comes first.

    A simple stand-in until the exam-date queue exists. sorted() keeps the order
    of the file when two courses are equal.
    """
    def credits_waiting(course: Course) -> Fraction:
        waiting = sum(not u.started for u in course.units)
        return Fraction(course.credits or 0) * waiting / len(course.units)

    unfinished = [c for c in courses if any(not u.started for u in c.units)]
    order = []
    for course in sorted(unfinished, key=credits_waiting, reverse=True):
        waiting = [u for u in course.units if not u.started]
        order.append(Next(course.id, waiting[0].id, len(waiting)))
    return order


# --- Progress

class Progress(NamedTuple):
    started: Fraction  # credits, counting a course by the share of its units started
    known: Fraction  # credits of courses that have a unit list
    unknown: Fraction  # credits left out because the unit list is missing
    percent: int | None  # rounded down, so 100 means all; None means nothing is known


def progress(courses: list[Course]) -> Progress:
    started = known = unknown = Fraction(0)
    for course in courses:
        credits = Fraction(course.credits or 0)
        if not course.units:
            unknown += credits
            continue
        known += credits
        started += credits * sum(u.started for u in course.units) / len(course.units)
    return Progress(started, known, unknown, int(started * 100 / known) if known else None)
