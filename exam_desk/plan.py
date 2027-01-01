"""The daily plan: sums only. No web and no database here.

Every topic is practised, then rated weak, shaky or solid. From that, the test
dates and the marks, this file works out what to do today and what to skip.
"""

import math
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from typing import NamedTuple

# How long one sitting takes, in minutes. An estimate. "new" means never practised.
MINUTES = {"new": 20, "weak": 20, "shaky": 15, "solid": 10}
# How much a sitting can still bring. A weak topic is partly known, a new one not at all.
WEAKNESS = {"new": Fraction(1), "weak": Fraction(3, 4), "shaky": Fraction(3, 5), "solid": Fraction(3, 10)}

# What it takes from here until a topic is solid and was revised once. A new topic
# is learned, repeated and revised, because few are solid at the first try.
UNTIL_READY = {"new": 45, "weak": 45, "shaky": 25}

# Days until a topic comes back. A solid one waits longer each time in a row.
AGAIN = {"weak": 1, "shaky": 2}
AGAIN_SOLID = (3, 7, 14, 30)

MOST_SITTINGS = 3  # more than this many do not lower the value of a topic further

VARIETY = Fraction(1, 4)

GUESSED_WEIGHT = Fraction(10)  # for a test whose weight is not known yet


class Check(NamedTuple):
    day: date
    result: str  # weak, shaky or solid


class Topic(NamedTuple):
    id: str
    title: str
    unit: str
    checks: list[Check]  # oldest first
    slipped: date | None = None  # when a test that covered it came in below the target


class Test(NamedTuple):
    __test__ = False  # tells pytest that this is not a test case

    name: str
    day: date  # its own day, or the first day of its window
    last: date | None  # after this day it is over; None if not known
    weight: Fraction | None  # marks out of 100; None if there is no scheme yet
    covers: frozenset[str] | None  # units; None if not set yet
    final: bool
    done: bool  # graded


class Course(NamedTuple):
    id: str
    units: list[str]  # in order
    started: frozenset[str]
    topics: list[Topic]
    tests: list[Test]
    need: Fraction  # 1, or more after a test below the target


class Task(NamedTuple):
    course: str
    topic: Topic
    state: str
    minutes: int
    test: Test
    marks: Fraction  # about what the topic is worth in that test, out of 100
    guessed: bool
    weakness: Fraction
    need: Fraction
    turn: int
    days: int

    @property
    def value(self) -> Fraction:
        """Decides the order."""
        return self.marks * self.weakness * self.need / self.turn / self.days


class Later(NamedTuple):
    course: str
    topic: Topic
    day: date


class Plan(NamedTuple):
    now: list[Task]
    waiting: list[Task]  # due, but no time today
    later: list[Later]  # not due yet
    skipped: dict[str, list[str]]  # course -> units that the next test does not cover


# --- One topic

def state(topic: Topic) -> str:
    if not topic.checks:
        return "new"
    last = topic.checks[-1]
    if last.result == "solid" and slipped_since(topic):
        return "shaky"
    return last.result


def by_day(checks: list[Check]) -> list[Check]:
    """One check per day, the last one. Two ratings on one day are not two steps."""
    return list({check.day: check for check in checks}.values())


def slipped_since(topic: Topic) -> bool:
    return topic.slipped is not None and topic.checks[-1].day <= topic.slipped


def due(topic: Topic, test: Test) -> date | None:
    """The day it comes back. None means at once."""
    if not topic.checks or slipped_since(topic):
        return None
    last = topic.checks[-1]
    if last.result == "solid":
        in_a_row = 0
        for check in reversed(by_day(topic.checks)):
            if check.result != "solid":
                break
            in_a_row += 1
        gap = AGAIN_SOLID[min(in_a_row, len(AGAIN_SOLID)) - 1]
    else:
        gap = AGAIN[last.result]
    half = max(1, (test.day - last.day).days // 2)
    return last.day + timedelta(days=min(gap, half))


def rate(had: int, points: int, solved: bool) -> str:
    """The rating after comparing. Knowing the notes is not enough for solid: a question decides."""
    if had == points and solved:
        return "solid"
    return "shaky" if solved or 2 * had >= points else "weak"


# --- One course

def next_test(course: Course, today: date) -> Test | None:
    coming = [t for t in course.tests if not t.done and (t.last is None or today <= t.last)]
    # The final covers everything, so it counts only once no unit test is left.
    coming = [t for t in coming if not t.final] or coming
    return min(coming, key=lambda t: t.day, default=None)


def covered(course: Course, test: Test) -> set[str]:
    if test.final:
        return set(course.units)
    if test.covers is not None:
        return set(test.covers)
    return set(course.started) or set(course.units[:1])


def days_to(test: Test, today: date) -> int:
    return max(1, (test.day - today).days)


def make_tasks(course: Course, today: date) -> list[Task]:
    """One task for every topic of the next test, due or not."""
    test = next_test(course, today)
    if test is None:
        return []
    units = covered(course, test)
    topics = [t for t in course.topics if t.unit in units]
    tasks = []
    for topic in topics:
        worth = (test.weight or GUESSED_WEIGHT) / len(topics)
        now = state(topic)
        # Each sitting brings less than the one before, so new topics get their turn.
        turn = 1 + min(len(by_day(topic.checks)), MOST_SITTINGS)
        tasks.append(Task(
            course.id, topic, now, MINUTES[now], test, worth, test.weight is None,
            WEAKNESS[now], course.need, turn, days_to(test, today)))
    return tasks


# --- Today

def make(courses: list[Course], today: date, minutes: int, done_minutes: int = 0,
         done: dict[str, int] | None = None) -> Plan:
    """`done` says how many topics of each course were already practised today."""
    waiting, later, skipped = [], [], {}
    for course in courses:
        test = next_test(course, today)
        if test is None:
            continue
        units = covered(course, test)
        if left := [u for u in course.units if u not in units]:
            skipped[course.id] = left
        for task in make_tasks(course, today):
            back = due(task.topic, task.test)
            if back is None or back <= today:
                waiting.append(task)
            else:
                later.append(Later(course.id, task.topic, back))

    # Take the best task again and again. Each one taken makes its course a little
    # less urgent for today. That mixes courses of about the same value, but is too
    # weak to put a repeat before a topic never touched.
    now, too_long, taken, free = [], [], Counter(done or {}), minutes - done_minutes
    while waiting:
        best = max(waiting, key=lambda t: t.value / (1 + VARIETY * taken[t.course]))
        waiting.remove(best)
        if best.minutes <= free:
            now.append(best)
            taken[best.course] += 1
            free -= best.minutes
        else:
            too_long.append(best)
    return Plan(now, too_long, sorted(later, key=lambda l: l.day), skipped)


# --- Is there enough time?

class Outlook(NamedTuple):
    name: str  # the test that is tightest
    day: date
    needed: int  # minutes
    have: int
    per_day: int  # minutes a day that would be enough
    short: bool
    left_out: int  # topics that will not fit
    partial: bool  # what a test covers is not set, so only started units are counted


def minutes_left(task: Task) -> int:
    if task.state != "solid":
        return UNTIL_READY[task.state]
    back = due(task.topic, task.test)
    return MINUTES["solid"] if back is None or back < task.test.day else 0


def outlook(courses: list[Course], today: date, minutes: int, done_minutes: int = 0) -> Outlook | None:
    """Adds up the work until each test, in order, and returns the tightest one."""
    tasks = [t for course in courses for t in make_tasks(course, today)]
    found = []
    for day in sorted({t.test.day for t in tasks}):
        until = [t for t in tasks if t.test.day <= day]
        test = next(t.test for t in until if t.test.day == day)
        days = days_to(test, today)
        needed = sum(minutes_left(t) for t in until)
        have = max(0, days * minutes - done_minutes)
        left_out, over = 0, needed - have
        for task in sorted(until, key=lambda t: t.value):
            if over <= 0:
                break
            if minutes_left(task):
                over -= minutes_left(task)
                left_out += 1
        found.append(Outlook(
            test.name, day, needed, have, math.ceil((needed + done_minutes) / days / 5) * 5,
            needed > have, left_out, any(t.test.covers is None and not t.test.final for t in until)))
    return max(found, key=lambda o: (o.short, o.per_day), default=None)


# --- The last seven days

class Week(NamedTuple):
    days: list[tuple[date, int]]  # each day with its minutes, oldest first
    minutes: int
    minutes_before: int  # the seven days before these
    solid: int  # topics that are solid now
    solid_before: int  # and seven days ago


def week(topics: list[Topic], minutes: dict[date, int], today: date) -> Week:
    def solid_on(day: date) -> int:
        seen = [[c for c in t.checks if c.day <= day] for t in topics]
        return sum(bool(checks) and checks[-1].result == "solid" for checks in seen)

    days = [(day, minutes.get(day, 0)) for day in (today - timedelta(days=n) for n in range(6, -1, -1))]
    before = sum(minutes.get(today - timedelta(days=n), 0) for n in range(7, 14))
    return Week(days, sum(m for _, m in days), before, solid_on(today), solid_on(today - timedelta(days=7)))
