"""The sums behind the home page, without web or database."""

from datetime import date
from fractions import Fraction as F

import pytest

from exam_desk import overview
from exam_desk.overview import Course, Unit, Window

FT1 = Window("FT-I", date(2030, 1, 25), date(2030, 2, 3))
FT2 = Window("FT-II", date(2030, 2, 22), date(2030, 3, 2))
EXAMS = Window("Exams", date(2030, 5, 12), None)
ALL = [FT1, FT2, EXAMS]


@pytest.mark.parametrize("today, state, window, days", [
    (date(2029, 12, 30), "ahead", FT1, 26),
    (date(2030, 1, 24), "ahead", FT1, 1),
    (date(2030, 1, 25), "now", FT1, 0),
    (date(2030, 2, 3), "now", FT1, 0),
    (date(2030, 2, 4), "ahead", FT2, 18),
    (date(2030, 5, 12), "now", EXAMS, 0),
    (date(2030, 6, 1), "now", EXAMS, 0),  # no end date is known, so do not claim it is over
])
def test_countdown(today, state, window, days):
    assert overview.countdown(today, ALL) == (state, window, days)


def test_countdown_when_all_is_over_or_unknown():
    assert overview.countdown(date(2030, 4, 1), [FT1, FT2]).state == "over"
    assert overview.countdown(date(2030, 4, 1), []).state == "unknown"


def test_the_order_of_the_dates_in_the_file_does_not_matter():
    assert overview.countdown(date(2030, 1, 1), [EXAMS, FT2, FT1]).window == FT1


def test_timeline_places_stops_by_date():
    line = overview.timeline(date(2030, 2, 10), date(2030, 1, 7), ALL)
    assert [s.name for s in line.stops] == ["Classes", "FT-I", "FT-II", "Exams"]
    assert [s.x for s in line.stops] == [0, 14.4, 36.8, 100]
    assert [s.past for s in line.stops] == [True, True, False, False]
    assert [s.next for s in line.stops] == [False, False, True, False]
    assert line.today == 27.2


def test_timeline_before_the_first_and_after_the_last_day():
    assert overview.timeline(date(2029, 12, 30), date(2030, 1, 7), ALL).today == 0
    assert overview.timeline(date(2031, 1, 1), date(2030, 1, 7), ALL).today == 100


def test_labels_that_would_touch_on_a_phone_are_marked():
    line = overview.timeline(date(2030, 1, 8), date(2030, 1, 7), ALL)
    assert [s.crowded for s in line.stops] == [True, False, False, False]


def test_no_timeline_from_a_single_day():
    assert overview.timeline(date(2030, 1, 25), None, [FT1]) is None
    assert overview.timeline(date(2030, 1, 1), date(2030, 1, 7), []) is None


def course(name, credits, started):
    """`started` like "110": two units started, one not."""
    return Course(name, credits, [Unit(f"{name}-u{n}", s == "1") for n, s in enumerate(started, 1)])


def test_study_next_takes_the_most_credits_not_started():
    courses = [course("a", 4, "11100"), course("b", 4, "11000"), course("c", 3, "00000")]
    # Not started: a 1.6, b 2.4, c 3 credits.
    assert overview.study_next(courses) == ("c", "c-u1", 5)


def test_study_next_takes_the_first_unit_not_started():
    assert overview.study_next([course("a", 4, "10110")]) == ("a", "a-u2", 2)


def test_study_next_prefers_the_earlier_course_when_equal():
    assert overview.study_next([course("a", 4, "00"), course("b", 4, "00000")]).course == "a"


def test_study_next_with_nothing_to_start():
    assert overview.study_next([course("a", 4, "11"), course("b", 3, "")]) is None


def test_study_next_still_works_without_credits():
    assert overview.study_next([course("a", None, "0")]).unit == "a-u1"


def test_progress_is_weighted_and_leaves_out_what_is_unknown():
    progress = overview.progress([
        course("a", 4, "11100"), course("b", 4, "11000"), course("c", 4, "11100"),
        course("d", 3, ""), course("e", 0, "")])
    assert (progress.started, progress.known, progress.unknown) == (F("6.4"), 12, 3)
    assert progress.percent == 53


def test_progress_reaches_100_only_when_all_is_started():
    assert overview.progress([course("a", 4, "1" * 199 + "0")]).percent == 99
    assert overview.progress([course("a", 4, "11")]).percent == 100


def test_progress_without_any_unit_list_is_missing_not_zero():
    assert overview.progress([course("a", 4, "")]).percent is None
