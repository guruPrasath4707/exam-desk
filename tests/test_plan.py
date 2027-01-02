"""The daily plan, without web or database."""

from datetime import date, timedelta
from fractions import Fraction as F

import pytest

from exam_desk import plan
from exam_desk.plan import Check, Course, Test, Topic

TODAY = date(2030, 1, 10)


def on(days):
    return TODAY + timedelta(days=days)


def topic(name, unit="u1", *checks, slipped=None):
    """checks like (-3, "solid"): three days ago."""
    return Topic(name, name.title(), unit, [Check(on(d), r) for d, r in checks], slipped)


def test_(name="T1", day=20, weight=12, covers=("u1",), last=None, final=False, done=False):
    return Test(name, on(day), on(day if last is None else last), None if weight is None else F(weight),
                None if covers is None else frozenset(covers), final, done)


test_.__test__ = False


def course(name, topics, tests, started=("u1",), need=1, parts=()):
    units = list(dict.fromkeys(t.unit for t in topics))
    return Course(name, units, frozenset(started), topics, tests, F(need), parts)


def names(tasks):
    return [t.topic.id for t in tasks]


def make(courses, minutes=60, **done):
    return plan.make(courses, TODAY, minutes, **done)


# --- When a topic comes back

@pytest.mark.parametrize("checks, days", [
    ([(0, "weak")], 1), ([(0, "shaky")], 2), ([(0, "solid")], 3),
    ([(-5, "solid"), (0, "solid")], 7), ([(-9, "solid"), (-5, "solid"), (0, "solid")], 14),
    ([(-d, "solid") for d in (40, 35, 30, 20, 9)], 21),  # 30 days after the last one
    ([(0, "solid"), (0, "solid")], 3),  # twice on one day is one step
    ([(-5, "solid"), (-5, "weak"), (0, "solid")], 3),  # the last one of a day counts
    ([(-9, "solid"), (-5, "weak"), (0, "solid")], 3)])  # a slip starts the count again
def test_gaps_grow_only_while_it_stays_solid(checks, days):
    assert plan.due(topic("a", "u1", *checks), test_(day=200)) == on(days)


def test_before_a_test_a_topic_comes_back_after_half_the_days_left():
    solid = topic("a", "u1", (-20, "solid"), (-10, "solid"), (0, "solid"))
    assert plan.due(solid, test_(day=9)) == on(4)
    assert plan.due(solid, test_(day=1)) == on(1)


def test_a_topic_never_practised_is_due_at_once():
    assert plan.due(topic("a"), test_()) is None


def test_a_solid_topic_is_shaky_and_due_after_a_test_below_target():
    slipped = topic("a", "u1", (-5, "solid"), slipped=on(-1))
    assert plan.state(slipped) == "shaky" and plan.due(slipped, test_()) is None
    again = topic("a", "u1", (-5, "solid"), (0, "solid"), slipped=on(-1))
    assert plan.state(again) == "solid"


# --- Which test counts

def test_the_next_test_that_is_not_over_counts():
    tests = [test_("T1", -9, last=-2), test_("T2", 5), test_("T3", 30), test_("Final", 60, final=True)]
    assert plan.next_test(course("a", [topic("x")], tests), TODAY).name == "T2"


def test_a_graded_test_is_over_even_inside_its_days():
    tests = [test_("T1", -1, last=5, done=True), test_("T2", 20)]
    assert plan.next_test(course("a", [topic("x")], tests), TODAY).name == "T2"


def test_the_final_counts_only_when_no_unit_test_is_left():
    final = test_("Final", 4, final=True, covers=None)
    assert plan.next_test(course("a", [topic("x")], [final, test_("T4", 9)]), TODAY).name == "T4"
    assert plan.next_test(course("a", [topic("x")], [final]), TODAY).name == "Final"


def test_no_test_left():
    assert plan.next_test(course("a", [topic("x")], [test_(day=-3)]), TODAY) is None


def test_what_a_test_covers():
    both = [topic("x", "u1"), topic("y", "u2"), topic("z", "u3")]
    def covered(test, started):
        return plan.covered(course("a", both, [test], started=started), test)
    assert covered(test_(covers=("u2",)), ("u1",)) == {"u2"}
    assert covered(test_(covers=None), ("u1", "u2")) == {"u1", "u2"}  # not set: what is started
    assert covered(test_(covers=None), ()) == {"u1"}  # nothing started: begin with the first
    assert covered(test_(covers=None, final=True), ()) == {"u1", "u2", "u3"}


# --- The order

def test_a_nearer_test_comes_first():
    a, b = course("a", [topic("x")], [test_(day=20)]), course("b", [topic("y")], [test_(day=5)])
    assert names(make([a, b]).now) == ["y", "x"]


def test_more_marks_per_topic_come_first():
    a, b = course("a", [topic("x")], [test_(weight=5)]), course("b", [topic("y")], [test_(weight=12)])
    assert names(make([a, b]).now) == ["y", "x"]


def test_weaker_topics_come_first():
    topics = [topic("solid", "u1", (-9, "solid")), topic("shaky", "u1", (-9, "shaky")),
              topic("weak", "u1", (-9, "weak"))]
    assert names(make([course("a", topics, [test_()])]).now) == ["weak", "shaky", "solid"]


def test_each_sitting_on_a_topic_is_worth_less_than_the_one_before():
    """Otherwise a few weak topics with many marks crowd out topics never touched."""
    a = course("a", [topic("often", "u1", (-3, "weak"), (-1, "weak"))], [test_(weight=20)])
    b = course("b", [topic("never")], [test_(weight=10)])
    assert names(make([a, b]).now) == ["never", "often"]


def test_before_a_test_everything_is_touched_once_before_repeats_pile_up():
    """Two topics a day for 8 days, everything is rated weak: time for all 12 topics."""
    rich = [topic(f"r{n}") for n in range(4)]
    poor = [topic(f"p{n}") for n in range(8)]
    for day in range(8):
        now = on(day)
        courses = [course("r", rich, [test_(day=9)]), course("p", poor, [test_(day=9)])]
        for task in plan.make(courses, now, 45).now:
            task.topic.checks.append(Check(now, "weak"))
    assert all(t.checks for t in rich + poor)


def test_a_course_that_fell_short_comes_first():
    a, b = (course(n, [topic(t)], [test_()], need=k) for n, t, k in (("a", "x", 1), ("b", "y", F(6, 5))))
    assert names(make([a, b]).now) == ["y", "x"]


def test_one_course_does_not_fill_the_day():
    a = course("a", [topic("a1"), topic("a2"), topic("a3")], [test_(weight=12)])
    b = course("b", [topic("b1"), topic("b2"), topic("b3")], [test_(weight=10)])
    assert names(make([a, b]).now) == ["a1", "b1", "a2"]


def test_an_unknown_weight_is_marked_as_a_guess():
    task = make([course("a", [topic("x")], [test_(weight=None)])]).now[0]
    assert task.guessed and task.marks == plan.GUESSED_WEIGHT


# --- What fits, what waits

def test_the_plan_stays_inside_the_minutes_and_says_what_waits():
    result = make([course("a", [topic(n) for n in "wxyz"], [test_()])], minutes=45)
    assert names(result.now) == ["w", "x"] and names(result.waiting) == ["y", "z"]
    assert sum(t.minutes for t in result.now) == 40


def test_a_short_task_may_fill_the_rest():
    topics = [topic("x"), topic("y"), topic("old", "u1", (-9, "solid"))]
    assert names(make([course("a", topics, [test_()])], minutes=30).now) == ["x", "old"]


def test_what_is_done_today_uses_up_minutes_and_turns():
    a = course("a", [topic("a1", "u1", (0, "solid")), topic("a2")], [test_()])
    b = course("b", [topic("b1")], [test_(weight=10)])
    assert names(make([a, b], 45, done_minutes=20, done={"a": 1}).now) == ["b1"]
    assert make([a, b], 45, done_minutes=45, done={"a": 1}).now == []


def test_topics_not_due_are_listed_with_their_day():
    result = make([course("a", [topic("x", "u1", (0, "solid"))], [test_()])])
    assert result.now == [] and [(l.topic.id, l.day) for l in result.later] == [("x", on(3))]


def test_units_outside_the_next_test_are_skipped():
    result = make([course("a", [topic("x", "u1"), topic("y", "u2")], [test_()])])
    assert names(result.now) == ["x"] and result.skipped == {"a": ["u2"]}


def test_a_course_without_a_coming_test_has_no_tasks():
    assert make([course("a", [topic("x")], [])]).now == []


# --- Is there enough time?

def test_enough_time():
    look = plan.outlook([course("a", [topic("x"), topic("y")], [test_(day=10)])], TODAY, plan.Budget(45))
    # Two new topics, each 20 to learn, 15 to repeat and 10 to revise.
    assert (look.needed, look.have, look.per_day, look.short) == (90, 450, 10, False)


def test_too_little_time_says_how_much_a_day_would_do():
    topics = [topic(f"t{n}") for n in range(20)]
    look = plan.outlook([course("a", topics, [test_(day=8)])], TODAY, plan.Budget(45))
    assert (look.needed, look.have, look.per_day, look.short) == (900, 360, 115, True)
    assert look.left_out == 12  # 540 minutes too many, 45 for each topic


def test_solid_topics_need_time_only_if_they_come_back_before_the_test():
    def needed(day, checks):
        return plan.outlook([course("a", [topic("x", "u1", checks)], [test_(day=day)])], TODAY, plan.Budget(45)).needed
    assert needed(20, (0, "solid")) == 10
    assert needed(1, (0, "solid")) == 0
    assert needed(20, (0, "shaky")) == 25


def test_the_tightest_test_decides():
    soon = course("a", [topic(f"a{n}") for n in range(6)], [test_("Soon", 2)])
    late = course("b", [topic("b")], [test_("Late", 40)])
    look = plan.outlook([late, soon], TODAY, plan.Budget(45))
    assert look.name == "Soon" and look.short and look.needed == 270


def test_outlook_says_when_it_only_counts_started_units():
    assert plan.outlook([course("a", [topic("x")], [test_(covers=None)])], TODAY, plan.Budget(45)).partial
    assert not plan.outlook([course("a", [topic("x")], [test_()])], TODAY, plan.Budget(45)).partial


def test_no_outlook_without_tests():
    assert plan.outlook([course("a", [topic("x")], [])], TODAY, plan.Budget(45)) is None


# --- The working behind a task

def test_a_task_carries_its_working_and_it_adds_up():
    a = course("a", [topic("x", "u1", (-9, "weak"), (-5, "shaky")), topic("y")], [test_(day=8, weight=12)], need=F(6, 5))
    task = next(t for t in make([a]).now if t.topic.id == "x")
    assert (task.marks, task.weakness, task.need, task.turn, task.days) == (6, F(3, 5), F(6, 5), 3, 8)
    assert task.value == task.marks * task.weakness * task.need / task.turn / task.days


# --- Honest time

def test_a_budget_knows_weekdays_and_single_days():
    budget = plan.Budget(45, {TODAY.weekday(): 90}, {on(7): 0})
    assert [budget.on(on(n)) for n in (0, 1, 7, 14)] == [90, 45, 0, 90]


def test_days_off_make_the_time_shorter():
    topics = [topic(f"t{n}") for n in range(8)]  # 360 minutes
    a = course("a", topics, [test_(day=10)])
    free = plan.outlook([a], TODAY, plan.Budget(45))
    assert (free.have, free.short, free.days_off, free.even) == (450, False, 0, True)
    off = plan.outlook([a], TODAY, plan.Budget(45, {}, {on(n): 0 for n in range(2, 7)}))
    # Five study days are left: 225 minutes, and 360 / 5 = 72 a day, rounded up to 75.
    assert (off.have, off.short, off.days_off, off.even, off.per_day) == (225, True, 5, False, 75)


def test_without_study_days_no_number_of_minutes_is_enough():
    look = plan.outlook([course("a", [topic("x")], [test_(day=3)])], TODAY, plan.Budget(0))
    assert look.short and look.per_day is None


def test_own_times_replace_the_estimate_after_five_sittings():
    four = [[("weak", 31)]] * 4
    assert plan.own_times(four) == (plan.MINUTES, set())
    times, own = plan.own_times(four + [[("weak", 200), ("solid", 12)]])  # the median ignores the odd one
    assert times == {**plan.MINUTES, "new": 30} and own == {"new"}
    assert plan.own_times([[("weak", 2)]] * 9)[0]["new"] == 10  # hasty ratings: never below half
    assert plan.own_times([[("weak", 0)]] * 9)[1] == set()  # 0 minutes says nothing
    assert plan.until_ready("new", times) == 30 + 15 + 10 and plan.until_ready("shaky", times) == 25


def test_own_times_reach_the_plan():
    times = {**plan.MINUTES, "new": 35}
    a = course("a", [topic("x"), topic("y")], [test_()])
    assert [t.minutes for t in plan.make([a], TODAY, 45, times=times).now] == [35]
    assert plan.outlook([a], TODAY, plan.Budget(45), 0, times).needed == 120


# --- Steps towards a deadline

def part(*left, due=20, weight=60, done=0, name="Project"):
    steps = [plan.Step(n, f"s{n}", minutes) for n, minutes in enumerate(left, 1)]
    return plan.Part(1, name, F(weight), on(due), sum(left) + done, steps)


def work(tasks):
    return [(t.step.id, t.minutes) for t in tasks if t.kind == "step"]


def test_steps_stand_beside_topics_inside_the_same_minutes():
    a = course("a", [topic("x")], [test_(weight=12, day=20)])
    b = course("b", [], [], parts=(part(120, 120, due=15),))
    now = make([a, b], 50).now
    assert sum(t.minutes for t in now) <= 50 and {t.kind for t in now} == {"topic", "step"}


def test_only_the_first_open_step_is_planned_then_the_next():
    a = course("a", [], [], parts=(part(20, 25, 60, due=3),))
    assert work(make([a], 45).now) == [(1, 20), (2, 25)]


def test_a_long_step_is_shared_over_days_and_shown_once():
    a = course("a", [], [], parts=(part(200, due=9),))
    assert work(make([a], 45).now) == [(1, 45)]
    assert make([a], 45).waiting == []


def test_a_step_is_not_squeezed_into_a_few_minutes():
    a = course("a", [], [], parts=(part(60, due=9),))
    assert work(make([a], 45, done_minutes=35).now) == []
    assert [t.step.id for t in make([a], 45, done_minutes=35).waiting] == [1]


def test_big_work_moves_up_long_before_its_last_week():
    budget = plan.Budget(45)
    small, big = part(45, due=30), part(*[60] * 18, due=30)  # 1 and 24 days of work
    assert plan.spare_days(small, TODAY, budget) == 29
    assert plan.spare_days(big, TODAY, budget) == 6
    assert plan.spare_days(part(*[60] * 40, due=30), TODAY, budget) == 1  # more than fits


def test_days_off_eat_up_spare_days():
    off = plan.Budget(45, {}, {on(n): 0 for n in range(5)})
    assert plan.spare_days(part(45, due=10), TODAY, off) == 4


def test_the_working_of_a_step_adds_up():
    a = course("a", [], [], need=F(6, 5), parts=(part(30, 70, due=12, weight=20),))
    task = make([a], 30).now[0]
    # 30 of 100 minutes of 20 marks; 12 days, of which the work takes 4 at 30 a day.
    assert (task.marks, task.need, task.days) == (6, F(6, 5), 8)
    assert task.value == F(6) * F(6, 5) / 8


def test_the_time_check_counts_steps():
    a = course("a", [topic("x")], [test_(day=10)], parts=(part(300, 300, due=10),))
    look = plan.outlook([a], TODAY, plan.Budget(45))
    assert (look.needed, look.have, look.short, look.steps) == (645, 450, True, True)
    alone = plan.outlook([course("b", [], [], parts=(part(30, due=4),))], TODAY, plan.Budget(45))
    assert alone.name == "Project" and not alone.short


def test_overdue_steps_stay_in_the_plan():
    a = course("a", [], [], parts=(part(30, due=-2),))
    assert work(make([a], 45).now) == [(1, 30)]
    assert plan.outlook([a], TODAY, plan.Budget(45)).needed == 30


def test_living_with_a_project_and_tests_serves_both():
    """Twenty days at 45 minutes: a project of 5 hours, and 6 new topics."""
    topics = [topic(f"t{n}") for n in range(6)]
    left = [60] * 5
    for day in range(20):
        now = on(day)
        steps = [plan.Step(n, f"s{n}", m) for n, m in enumerate(left) if m]
        parts = (plan.Part(1, "Project", F(60), on(20), 300, steps),) if steps else ()
        courses = [course("a", topics, [test_(day=20)]), course("b", [], [], parts=parts)]
        for task in plan.make(courses, now, 45).now:
            if task.kind == "step":
                left[task.step.id] -= task.minutes
            else:
                task.topic.checks.append(Check(now, "shaky"))
    assert not any(left) and all(t.checks for t in topics)


# --- Tested or only self-rated

@pytest.mark.parametrize("checks, tested", [
    ([(-3, "solid", False)], False), ([(-3, "solid", True)], True),
    ([(-9, "solid", True), (-3, "solid", False)], True),  # proven, then revised
    ([(-9, "solid", True), (-5, "weak", False), (-3, "solid", False)], False),  # proven before the slip
    ([(-3, "shaky", True)], False), ([], False)])
def test_solid_is_tested_only_after_a_full_answer(checks, tested):
    assert plan.tested(Topic("a", "A", "u1", [Check(on(d), r, t) for d, r, t in checks])) == tested


@pytest.mark.parametrize("checks, stuck", [
    ([(-3, "weak"), (-2, "weak"), (-1, "weak")], True), ([(-2, "weak"), (-1, "weak")], False),
    ([(-1, "weak"), (-1, "weak"), (-1, "weak")], False),  # one bad day is not three
    ([(-3, "weak"), (-2, "weak"), (-1, "shaky")], False), ([(-5, "solid"), (-3, "weak"), (-2, "weak"), (-1, "weak")], True)])
def test_a_topic_is_stuck_after_three_weak_days(checks, stuck):
    assert plan.stuck(topic("a", "u1", *checks)) == stuck
