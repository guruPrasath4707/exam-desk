"""The sums behind the home page. No web and no database here."""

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
    name: str
    day: date
    x: float  # place on the line, from 0 to 100
    past: bool
    next: bool  # the one the countdown is about
    crowded: bool  # its label would touch the following one on a phone


class Timeline(NamedTuple):
    stops: list[Stop]
    today: float


CROWDED = 15  # percent of the line


def timeline(today: date, classes_start: date | None, windows: list[Window]) -> Timeline | None:
    """The semester as a line. The distances are true to the dates."""
    if not windows:
        return None
    days = [(w.name, w.starts) for w in windows]
    if classes_start:
        days.append(("Classes", classes_start))
    days.sort(key=lambda d: d[1])
    first, last = days[0][1], days[-1][1]
    if first == last:
        return None

    def place(day: date) -> float:
        return round(min(max((day - first).days / (last - first).days, 0), 1) * 100, 2)

    coming = countdown(today, windows).window
    stops = []
    for number, (name, day) in enumerate(days):
        is_next = coming is not None and (name, day) == (coming.name, coming.starts)
        gap = place(days[number + 1][1]) - place(day) if number + 1 < len(days) else 100
        stops.append(Stop(name, day, place(day), day < today, is_next, gap < CROWDED and not is_next))
    return Timeline(stops, place(today))


# --- What to study next

class Next(NamedTuple):
    course: str
    unit: str
    left: int  # units of this course not started


def study_next(courses: list[Course]) -> Next | None:
    """The first unit not started, of the course with the most credits not started.

    A simple stand-in until the exam-date queue exists. When two courses are
    equal, the earlier one wins.
    """
    best, best_credits = None, Fraction(-1)
    for course in courses:
        waiting = [u for u in course.units if not u.started]
        if not waiting:
            continue
        credits = Fraction(course.credits or 0) * len(waiting) / len(course.units)
        if credits > best_credits:
            best, best_credits = Next(course.id, waiting[0].id, len(waiting)), credits
    return best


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
