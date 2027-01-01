"""The daily plan: sums only. No web and no database here.

Every topic is practised, then rated weak, shaky or solid. From that, the test
dates and the marks, this file works out what to do today and what to skip.
"""

import math
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from statistics import median
from typing import NamedTuple

# How long one sitting takes, in minutes. An estimate, used until there are enough own times. "new" means never practised.
MINUTES = {"new": 20, "weak": 20, "shaky": 15, "solid": 10}
# How much a sitting can still bring. A weak topic is partly known, a new one not at all.
WEAKNESS = {"new": Fraction(1), "weak": Fraction(3, 4), "shaky": Fraction(3, 5), "solid": Fraction(3, 10)}

ENOUGH_TIMES = 5  # sittings of one kind before your own minutes replace the estimate

# Days until a topic comes back. A solid one waits longer each time in a row.
AGAIN = {"weak": 1, "shaky": 2}
AGAIN_SOLID = (3, 7, 14, 30)

MOST_SITTINGS = 3  # more than this many do not lower the value of a topic further

VARIETY = Fraction(1, 4)

GUESSED_WEIGHT = Fraction(10)  # for a test whose weight is not known yet


class Check(NamedTuple):
    day: date
    result: str  # weak, shaky or solid


class Budget(NamedTuple):
    """How many minutes each day has."""
    usual: int
    weekdays: dict[int, int] = {}  # Monday is 0; a missing one is as usual
    days: dict[date, int] = {}  # single days; 0 is a day off

    def on(self, day: date) -> int:
        return self.days.get(day, self.weekdays.get(day.weekday(), self.usual))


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


# --- How long a sitting takes

def own_times(histories: list[list[tuple[str, int]]]) -> tuple[dict[str, int], set[str]]:
    """Minutes per state, and for which states they are your own.

    A history is one topic's ratings with their minutes, oldest first. A sitting
    counts for the state the topic had before it.
    """
    seen: dict[str, list[int]] = {state: [] for state in MINUTES}
    for history in histories:
        before = "new"
        for result, minutes in history:
            if minutes:
                seen[before].append(minutes)
            before = result
    own = {state: min(90, max(5, round(median(m) / 5) * 5))
           for state, m in seen.items() if len(m) >= ENOUGH_TIMES}
    return {**MINUTES, **own}, set(own)


def until_ready(state: str, times: dict[str, int]) -> int:
    """From here until a topic is solid and was revised once. A new topic is learned,
    repeated and revised, because few are solid at the first try."""
    repeat = times["shaky"] + times["solid"]
    return repeat if state == "shaky" else times[state] + repeat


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


def make_tasks(course: Course, today: date, times: dict[str, int] = MINUTES) -> list[Task]:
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
            course.id, topic, now, times[now], test, worth, test.weight is None,
            WEAKNESS[now], course.need, turn, days_to(test, today)))
    return tasks


# --- Today

def make(courses: list[Course], today: date, minutes: int, done_minutes: int = 0,
         done: dict[str, int] | None = None, times: dict[str, int] = MINUTES) -> Plan:
    """`done` says how many topics of each course were already practised today."""
    waiting, later, skipped = [], [], {}
    for course in courses:
        test = next_test(course, today)
        if test is None:
            continue
        units = covered(course, test)
        if left := [u for u in course.units if u not in units]:
            skipped[course.id] = left
        for task in make_tasks(course, today, times):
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
    per_day: int | None  # minutes on each study day that would be enough; None without study days
    short: bool
    left_out: int  # topics that will not fit
    partial: bool  # what a test covers is not set, so only started units are counted
    days_off: int  # until that test
    even: bool  # every day until then has the same minutes


def minutes_left(task: Task, times: dict[str, int]) -> int:
    if task.state != "solid":
        return until_ready(task.state, times)
    back = due(task.topic, task.test)
    return times["solid"] if back is None or back < task.test.day else 0


def outlook(courses: list[Course], today: date, budget: Budget, done_minutes: int = 0,
            times: dict[str, int] = MINUTES) -> Outlook | None:
    """Adds up the work until each test, in order, and returns the tightest one."""
    tasks = [t for course in courses for t in make_tasks(course, today, times)]
    found = []
    for day in sorted({t.test.day for t in tasks}):
        until = [t for t in tasks if t.test.day <= day]
        test = next(t.test for t in until if t.test.day == day)
        days = [budget.on(today + timedelta(days=n)) for n in range(days_to(test, today))]
        study_days = sum(m > 0 for m in days)
        needed = sum(minutes_left(t, times) for t in until)
        have = max(0, sum(days) - done_minutes)
        left_out, over = 0, needed - have
        for task in sorted(until, key=lambda t: t.value):
            if over <= 0:
                break
            if minutes_left(task, times):
                over -= minutes_left(task, times)
                left_out += 1
        found.append(Outlook(
            test.name, day, needed, have, 
            math.ceil((needed + done_minutes) / study_days / 5) * 5 if study_days else None,
            needed > have, left_out, any(t.test.covers is None and not t.test.final for t in until),
            len(days) - study_days, len(set(days)) == 1))
    return max(found, key=lambda o: (o.short, o.per_day or math.inf), default=None)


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
