"""The recursion tree: right sums, and a prediction before every step."""

import re

import pytest

from exam_desk import recursion_tree as tree
from tests.test_pages import words

PATH = "/visuals/recursion-tree"


def brute(case, n):
    """The recurrence itself, without any tree."""
    return 1 if n == 1 else case.a * brute(case, n // case.b) + n ** case.k


@pytest.mark.parametrize("case", tree.CASES.values(), ids=lambda c: c.key)
def test_the_levels_add_up_to_the_recurrence(case):
    assert sum(l.total for l in tree.levels(case)) == brute(case, case.n)


def test_the_levels_of_merge_sort():
    assert [(l.nodes, l.size, l.total) for l in tree.levels(tree.CASES["merge"])] == [
        (1, 16, 16), (2, 8, 16), (4, 4, 16), (8, 2, 16), (16, 1, 16)]


@pytest.mark.parametrize("case", tree.CASES.values(), ids=lambda c: c.key)
def test_every_question_has_three_choices_with_the_right_one(case):
    found = tree.levels(case)
    for above, level in zip(found, found[1:]):
        options = tree.choices(level, above)
        assert len(set(options)) == 3 and level.total in options
    assert case.growth in tree.GROWTHS


def test_every_child_hangs_under_its_parent():
    rows = tree.draw(tree.CASES["three"], 4)
    assert [len(r) for r in rows] == [1, 3, 9, 27]
    assert [n.parent for n in rows[2]] == [0, 0, 0, 1, 1, 1, 2, 2, 2]


def test_a_level_is_asked_before_it_is_shown(owner):
    html = owner.get(PATH, params={"case": "square"}).text
    assert "Predict level 1" in html and html.count("<circle") == 1
    assert "= 64" in html and "= 32" not in html  # level 1 does 2 x 16 = 32
    html = owner.get(PATH, params={"case": "square", "step": 2, "guess": "64"}).text
    assert html.count("<circle") == 3 and "Not quite" in html and "You said 64. Level 1 has 2 nodes with 16 each: 32." in html
    assert "Right." in owner.get(PATH, params={"case": "square", "step": 2, "guess": "32"}).text


def test_the_end_says_what_decides(owner):
    page = owner.get(PATH, params={"case": "merge", "step": 5})
    assert "How does their sum grow" in words(page) and "What decides" not in words(page)
    page = owner.get(PATH, params={"case": "merge", "step": 6, "guess": "n \\log n"})
    assert "Right." in words(page) and "the sum is 80" in words(page) and "<math" in page.text


def test_the_table_has_the_same_numbers(owner):
    html = owner.get(PATH, params={"case": "merge", "step": 3}).text
    rows = re.findall(r"<tr><th scope=.row.>(\d)</th><td>(\d+)</td><td>(\d+)</td><td>(\d+)</td><td>(\d+)</td>", html)
    assert rows == [("0", "1", "16", "16", "16"), ("1", "2", "8", "8", "16"), ("2", "4", "4", "4", "16")]


@pytest.mark.parametrize("params", [{"case": "x"}, {"case": "merge", "step": 0}, {"case": "merge", "step": 9}])
def test_wrong_steps_are_not_found(owner, params):
    assert owner.get(PATH, params=params).status_code == 404


def test_typed_guesses_are_shown_as_text(owner):
    assert "<b>" not in owner.get(PATH, params={"case": "merge", "step": 2, "guess": "<b>9"}).text.split("<table")[0].split("said")[1]


@pytest.mark.parametrize("title, linked", [("Recurrence relations", True), ("Merge sort", True),
                                           ("Binary search trees", False), ("Kinds of leaf", False)])
def test_fitting_topics_link_to_it(owner, example, config, title, linked):
    from exam_desk import db

    with db.open_db(config.db_path) as con:
        con.execute("UPDATE topic SET title = ? WHERE id = 'ex1-tea-u1-t01'", (title,))
    assert (PATH in owner.get("/topics/ex1-tea-u1-t01").text) == linked
