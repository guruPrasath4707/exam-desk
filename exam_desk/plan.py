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

WORK_AT_ONCE = 30  # minutes on a step before something else may have its turn
SHORTEST_WORK = 15  # a smaller rest of the day is not worth opening a project for

GUESSED_WEIGHT = Fraction(10)  # for a test whose weight is not known yet


class Check(NamedTuple):
    day: date
    result: str  # weak, shaky or solid
    tested: bool = False  # a question was answered fully for it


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


class Step(NamedTuple):
    id: int
    title: str
    left: int  # minutes


class Part(NamedTuple):
    """Something that gives marks by a date, like a project."""
    id: int
    name: str
    weight: Fraction  # marks out of 100
    due: date
    total: int  # minutes of all its steps, done ones too
    steps: list[Step]  # the open ones, in order


class Course(NamedTuple):
    id: str
    units: list[str]  # in order
    started: frozenset[str]
    topics: list[Topic]
    tests: list[Test]
    need: Fraction  # 1, or more after a test below the target
    parts: tuple[Part, ...] = ()


class Task(NamedTuple):
    kind = "topic"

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


class Work(NamedTuple):
    """Some minutes on one step."""
    kind = "step"

    course: str
    part: Part
    step: Step
    minutes: int
    need: Fraction
    until: int  # days until it is due
    days: int  # of those, the spare ones after the work itself

    @property
    def marks(self) -> Fraction:
        """The part's marks, by its share of the minutes."""
        return self.part.weight * self.minutes / self.part.total

    @property
    def value(self) -> Fraction:
        return self.marks * self.need / self.days


class Later(NamedTuple):
    course: str
    topic: Topic
    day: date


class Plan(NamedTuple):
    now: list[Task | Work]
    waiting: list[Task | Work]  # due, but no time today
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
    # Never below half the estimate: a few hasty ratings must not promise time that is not there.
    own = {state: min(90, max(math.ceil(MINUTES[state] / 10) * 5, round(median(m) / 5) * 5))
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


STUCK_AFTER = 3  # weak days in a row


def stuck(topic: Topic) -> bool:
    """Weak again and again: more of the same will not help."""
    last = by_day(topic.checks)[-STUCK_AFTER:]
    return len(last) == STUCK_AFTER and all(c.result == "weak" for c in last)


def tested(topic: Topic) -> bool:
    """Solid, and proven on a question since it became solid. Otherwise it is only your own word."""
    if state(topic) != "solid":
        return False
    for check in reversed(topic.checks):
        if check.result != "solid":
            return False
        if check.tested:
            return True
    return False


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


# What a try at a question says about its topic. You may rate lower, never higher.
FROM_RESULT = {"full": "solid", "partial": "shaky", "failed": "weak"}
LOW_TO_HIGH = ("weak", "shaky", "solid")


def rate_question(result: str, wish: str | None = None) -> str:
    suggested = FROM_RESULT[result]
    return min(suggested, wish or suggested, key=LOW_TO_HIGH.index)


def judge(said: str, had: int, points: int) -> str:
    """The result of a try: what you said, but no better than the key points you ticked."""
    if not points:
        return said
    ticked = "full" if had == points else "partial" if had else "failed"
    return max(said, ticked, key=("full", "partial", "failed").index)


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


# --- Steps towards a deadline

def spare_days(part: Part, today: date, budget: Budget) -> int:
    """Days until it is due, without the days that its own work takes. At least 1.

    So a big project moves up long before its last week, and a small one later.
    """
    until, work = max(1, (part.due - today).days), sum(s.left for s in part.steps)
    for n in range(until):
        work -= budget.on(today + timedelta(days=n))
        if work <= 0:
            return max(1, until - n - 1)
    return 1


def next_work(course: Course, part: Part, today: date, budget: Budget, taken: int = 0) -> Work | None:
    """The next sitting on this part, after `taken` minutes were planned already."""
    for step in part.steps:
        if taken >= step.left:
            taken -= step.left
            continue
        left = step.left - taken
        minutes = left if left < WORK_AT_ONCE + 10 else WORK_AT_ONCE
        return Work(course.id, part, step, minutes, course.need, (part.due - today).days,
                    spare_days(part, today, budget))
    return None


# --- Today

def make(courses: list[Course], today: date, minutes: int, done_minutes: int = 0,
         done: dict[str, int] | None = None, times: dict[str, int] = MINUTES,
         budget: Budget | None = None) -> Plan:
    """`done` says how many topics of each course were already practised today."""
    waiting, later, skipped = [], [], {}
    budget, by_id = budget or Budget(minutes), {course.id: course for course in courses}
    for course in courses:
        waiting += [w for part in course.parts if (w := next_work(course, part, today, budget))]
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
    worked: Counter[int] = Counter()  # minutes planned today for each part
    while waiting:
        best = max(waiting, key=lambda t: t.value / (1 + VARIETY * taken[t.course]))
        waiting.remove(best)
        if best.kind == "step" and best.minutes > free >= SHORTEST_WORK:
            best = best._replace(minutes=free)
        if best.minutes <= free:
            taken[best.course] += 1
            free -= best.minutes
            if best.kind == "topic":
                now.append(best)
                continue
            worked[best.part.id] += best.minutes
            same = next((t for t in now if t.kind == "step" and t.step.id == best.step.id), None)
            if same:  # more of the same step is one longer sitting
                now[now.index(same)] = same._replace(minutes=same.minutes + best.minutes)
            else:
                now.append(best)
            if more := next_work(by_id[best.course], best.part, today, budget, worked[best.part.id]):
                waiting.append(more)
        else:
            too_long.append(best)
    # A step that got some minutes today is not also listed as having no time.
    steps = {t.step.id for t in now if t.kind == "step"}
    too_long = [t for t in too_long if t.kind == "topic" or t.step.id not in steps]
    return Plan(now, too_long, sorted(later, key=lambda l: l.day), skipped)


# --- Is there enough time?

class Load(NamedTuple):
    """Work that must be over by a day."""
    day: date
    name: str
    minutes: int
    value: Fraction
    step: bool
    partial: bool


class Outlook(NamedTuple):
    name: str  # the test or deadline that is tightest
    day: date
    needed: int  # minutes
    have: int
    per_day: int | None  # minutes on each study day that would be enough; None without study days
    short: bool
    left_out: int  # topics and steps that will not fit
    partial: bool  # what a test covers is not set, so only started units are counted
    days_off: int  # until that test
    even: bool  # every day until then has the same minutes
    steps: bool  # steps towards a deadline are in the sum


def minutes_left(task: Task, times: dict[str, int]) -> int:
    if task.state != "solid":
        return until_ready(task.state, times)
    back = due(task.topic, task.test)
    return times["solid"] if back is None or back < task.test.day else 0


def outlook(courses: list[Course], today: date, budget: Budget, done_minutes: int = 0,
            times: dict[str, int] = MINUTES) -> Outlook | None:
    """Adds up the work until each test and deadline, in order, and returns the tightest one."""
    loads = [Load(t.test.day, t.test.name, minutes_left(t, times), t.value, False,
                  t.test.covers is None and not t.test.final)
             for course in courses for t in make_tasks(course, today, times)]
    for course in courses:
        for part in course.parts:
            spare = spare_days(part, today, budget)
            loads += [Load(part.due, part.name, step.left,
                           part.weight * step.left / part.total * course.need / spare, True, False)
                      for step in part.steps]
    found = []
    for day in sorted({load.day for load in loads}):
        until = [load for load in loads if load.day <= day]
        days = [budget.on(today + timedelta(days=n)) for n in range(max(1, (day - today).days))]
        study_days = sum(m > 0 for m in days)
        needed = sum(load.minutes for load in until)
        have = max(0, sum(days) - done_minutes)
        left_out, over = 0, needed - have
        for load in sorted(until, key=lambda l: l.value):
            if over <= 0:
                break
            if load.minutes:
                over -= load.minutes
                left_out += 1
        found.append(Outlook(
            next(load.name for load in until if load.day == day), day, needed, have,
            math.ceil((needed + done_minutes) / study_days / 5) * 5 if study_days else None,
            needed > have, left_out, any(load.partial for load in until),
            len(days) - study_days, len(set(days)) == 1, any(load.step for load in until)))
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
