"""The sums, without web or database."""

from fractions import Fraction as F

import pytest

from exam_desk import marks
from exam_desk.marks import Component, Grade

GRADES = [Grade("O", 91), Grade("A+", 81), Grade("A", 71),
          Grade("B+", 61), Grade("B", 56), Grade("C", 50)]


def theory(lost=None, paper=None):
    """60 internal and a paper of 75 worth 40. `lost` counts from the internal part."""
    score = None if lost is None else 60 - F(lost)
    return [Component("Internal", "internal", F(60), F(60), score),
            Component("Paper", "paper", F(40), F(75), paper)]


@pytest.mark.parametrize("lost, mark", [
    (None, 59), (0, 59), (2, 62), (4, 66), (6, 70), (9, 75), (10, None)])
def test_paper_mark_needed_for_o(lost, mark):
    result = marks.summary(theory(lost), GRADES)
    assert result.paper_marks[0] == ("O", mark)


@pytest.mark.parametrize("lost, letter, mark", [
    (0, "O", 59), (9, "O", 75), (10, "A+", 59), (12, "A+", 62), (19, "A+", 75), (20, "A", 59),
    (30, "B+", 59), (40, "B", 68), (45, "C", 66), (50, "C", 75)])
def test_target_is_the_highest_grade_still_reachable(lost, letter, mark):
    assert marks.summary(theory(lost), GRADES).target == (letter, mark)


def test_no_passing_grade_left():
    result = marks.summary(theory(51), GRADES)
    assert result.target is None
    assert all(mark is None for _, mark in result.paper_marks)


def test_a_part_of_a_mark_can_decide():
    # 51 reachable is just enough. A hair less is not.
    assert marks.summary(theory(9), GRADES).target == ("O", 75)
    assert marks.summary(theory("9.01"), GRADES).target == ("A+", 57)


def test_ungraded_parts_are_not_lost():
    parts = [Component("FT-I", "internal", F(25), F(50), F(40)),
             Component("FT-II", "internal", F(25), F(50), None),
             Component("CLA-2", "internal", F(10), F(10), None),
             Component("Paper", "paper", F(40), F(75), None)]
    result = marks.summary(parts, GRADES)
    assert (result.earned, result.lost, result.reachable, result.internal) == (20, 5, 55, 60)


def test_thirds_stay_exact():
    # 50 marks over 3 tests. Losing 9 in all must still allow an O with 75.
    parts = [Component(f"FT-{n}", "internal", F(50, 3), F(50), F(41)) for n in range(3)]
    parts += [Component("CLA-2", "internal", F(10), F(10), F(10)),
              Component("Paper", "paper", F(40), F(75), None)]
    result = marks.summary(parts, GRADES)
    assert result.lost == 9 and result.target == ("O", 75)


def test_a_course_without_a_paper_shows_the_highest_total():
    parts = [Component("Tests", "internal", F(20), F(20), F(17)),
             Component("Project", "internal", F(60), F(60), None),
             Component("Viva", "internal", F(20), F(20), None)]
    result = marks.summary(parts, GRADES)
    assert not result.has_paper and result.paper_marks == []
    assert (result.highest_total, result.grade, result.finished) == (97, "O", False)


def test_when_everything_is_graded_there_is_a_total():
    result = marks.summary(theory(4, F(66)), GRADES)
    assert result.finished and result.highest_total == F("91.2") and result.grade == "O"
    assert result.earned + result.lost == 100


def test_a_graded_paper_with_an_open_internal_part_is_not_a_final_total():
    result = marks.summary(theory(None, F(60)), GRADES)
    assert not result.finished and result.highest_total == 92 and result.target is None


@pytest.mark.parametrize("total, letter", [
    ("91", "O"), ("90.99", "A+"), ("81", "A+"), ("60.5", "B"), ("50", "C"), ("49.99", None)])
def test_a_total_between_two_grades_gets_the_lower_one(total, letter):
    assert marks.grade_for(F(total), GRADES) == letter


def test_weights_that_do_not_add_up_give_no_result():
    parts = theory()[:1]
    result = marks.summary(parts, GRADES)
    assert "60" in result.problem and "100" in result.problem
    assert result.target is None and result.paper_marks == []


def test_no_parts_yet():
    assert marks.summary([], GRADES) is None


@pytest.mark.parametrize("text, value", [
    ("41", F(41)), (" 41.5 ", F(83, 2)), ("0", F(0)), ("0.125", F(1, 8))])
def test_reading_a_number(text, value):
    assert marks.read_number(text) == value


@pytest.mark.parametrize("text", ["", "-1", "1e3", "4,5", "nan", "inf", "1/2", "٣", "12345", "1.23456"])
def test_refusing_a_number(text):
    with pytest.raises(ValueError):
        marks.read_number(text)


def test_a_weight_may_be_a_fraction():
    assert marks.read_weight("50/3") == F(50, 3) and marks.read_weight("12.5") == F(25, 2)
    for wrong in ("0", "1/0", "50/", "/3", "101", "1/2/3"):
        with pytest.raises(ValueError):
            marks.read_weight(wrong)


@pytest.mark.parametrize("value, text", [
    (F(4), "4"), (F("12.50"), "12.5"), (F(50, 3), "16.67"), (F(0), "0"), (F(100), "100")])
def test_showing_a_number(value, text):
    assert marks.show(value) == text


@pytest.mark.parametrize("kind, tests, names, weights", [
    ("theory", 4, ["Unit test 1", "Unit test 2", "Unit test 3", "Unit test 4", "CLA-2", "Semester paper"],
     ["12.5", "12.5", "12.5", "12.5", "10", "40"]),
    ("practical", 1, ["Unit test 1", "Practical", "Semester paper"], ["45", "15", "40"]),
    ("project", 3, ["Unit test 1", "Unit test 2", "Unit test 3", "Project", "Report and viva"],
     ["20/3", "20/3", "20/3", "60", "20"]),
])
def test_starting_schemes_add_up_to_100(kind, tests, names, weights):
    rows = marks.starting_scheme(kind, tests, "50")
    assert [r["name"] for r in rows] == names
    assert [r["weight"] for r in rows] == weights
    assert sum(marks.read_weight(r["weight"]) for r in rows) == 100
    assert rows[0]["maximum"] == "50"


def test_cgpa_weighs_by_credits_and_rounds_to_two_places():
    assert marks.cgpa([(F("9.00"), F(20)), (F("8.00"), F(10))]) == "8.67"
    assert marks.cgpa([(F("7.005"), F(1))]) == "7.01"
    assert marks.cgpa([]) is None


@pytest.mark.parametrize("held, attended, text, enough", [
    (40, 30, "75", True), (1000, 749, "74.9", False), (3000, 2249, "74.9", False), (0, 0, None, None)])
def test_attendance_never_rounds_up(held, attended, text, enough):
    assert marks.attendance(held, attended) == (text, enough)


# --- Targets: what each test needs so that the top grade stays possible

SOME_GRADES = [marks.Grade("O", 91), marks.Grade("A+", 81), marks.Grade("C", 50)]


def four_tests(*scores):
    rows = marks.starting_scheme("theory", 4, "50")
    scores = list(scores) + [None] * (len(rows) - len(scores))
    return [marks.Component(r["name"], r["part"], marks.read_weight(r["weight"]), F(r["maximum"]),
                            None if s is None else F(s)) for r, s in zip(rows, scores)]


def test_at_the_start_every_part_needs_91_percent():
    assert marks.aim(four_tests(), SOME_GRADES) == ("O", F(91, 100))


def test_a_good_test_leaves_more_room_and_a_bad_one_less():
    assert marks.aim(four_tests(50), SOME_GRADES).share == F(785, 875)
    assert marks.aim(four_tests(40), SOME_GRADES).share == F(81, 1) / F("87.5")


def test_the_aim_falls_to_the_next_grade_when_o_is_gone():
    assert marks.aim(four_tests(10), SOME_GRADES).letter == "A+"


def test_no_aim_when_all_is_graded_or_the_weights_are_wrong():
    assert marks.aim(four_tests(50, 50, 50, 50, 10, 75), SOME_GRADES) is None
    assert marks.aim(four_tests()[:3], SOME_GRADES) is None
    assert marks.aim([], SOME_GRADES) is None


def test_a_review_compares_each_score_with_the_target_of_that_time():
    first, second = marks.review(four_tests(44, 38), SOME_GRADES)
    assert (first.name, first.score, first.target, first.letter) == ("Unit test 1", 44, 46, "O")
    # After 44 of 50: 80 more of the 87.5 left, so 45.7 of 50.
    assert (second.target, second.score) == (46, 38)
    assert second.gap == F(80, 1) / F("87.5") - F(38, 50)
    assert first.gap > 0 and marks.review(four_tests(50), SOME_GRADES)[0].gap == 0


def test_a_review_leaves_out_what_is_not_graded():
    assert marks.review(four_tests(), SOME_GRADES) == []
    assert [r.name for r in marks.review(four_tests(None, 40), SOME_GRADES)] == ["Unit test 2"]
