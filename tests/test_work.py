"""Deadlines: a part with its date, steps and work. Today is 10 January 2030."""

import pytest

from exam_desk.pages.work import read_steps
from tests.test_pages import words
from tests.test_today import rate, run, scheme


@pytest.fixture
def project(owner, example, config):
    scheme(owner, "project")
    return {name: id for id, name in run(config, "SELECT id, name FROM mark_component")}["Project"]


def plan_it(owner, part, due="2030-01-20", steps="Choose a topic 20\nBuild it 2 h"):
    assert owner.post(f"/parts/{part}/due", data={"due": due}).status_code == 303
    assert owner.post(f"/parts/{part}/steps", data={"steps": steps}).status_code == 303


def log(owner, step=1, minutes="20", finished="yes", form="form-abc", **more):
    return owner.post(f"/steps/{step}/work", data={
        "minutes": minutes, "finished": finished, "form_id": form, **more})


@pytest.mark.parametrize("line, step", [
    ("Draw the ER diagram 60", ("Draw the ER diagram", 60)), ("Report - 1.5 h", ("Report", 90)),
    ("Chapter 2: 45 min", ("Chapter 2", 45))])
def test_a_line_is_a_step_with_its_minutes(line, step):
    assert read_steps(f"\n{line}\n") == [step]


@pytest.mark.parametrize("text", ["", "No minutes here", "Too short 2", "Too long 20 h"])
def test_lines_without_usable_minutes_are_refused(text):
    with pytest.raises(ValueError):
        read_steps(text)


def test_parts_without_a_date_are_listed_as_such(owner, project):
    page = words(owner.get("/"))
    assert "Project Theory of Tea, worth 60 marks. No steps yet No date yet" in page
    assert "Report and viva" in page and "Unit test 1" not in page.split("Deadlines")[1].split("Last seven")[0]


def test_steps_are_planned_beside_topics_and_explained(owner, project):
    plan_it(owner, project)
    page = owner.get("/")
    assert "Choose a topic" in words(page) and "Deadlines" in words(page)
    plan_it(owner, project, due="2030-01-12", steps="More 10 h")
    html = owner.get("/")
    assert "Work on now: Theory of Tea, Project Choose a topic" in words(html)
    assert "÷ spare days 1" in words(html) and "Project is worth 60 marks and due in 2 days" in words(html)


def test_work_counts_as_time_and_moves_to_the_next_step(owner, project, config):
    plan_it(owner, project, due="2030-01-12")
    response = log(owner)
    page = words(owner.get(response.headers["location"]))
    assert "Choose a topic: finished. 20 minutes saved" in page and "Done today: 1 sitting, 20 minutes" in page
    assert "Build it" in page and run(config, "SELECT done_on FROM step WHERE id = 1") == [("2030-01-10",)]


def test_unfinished_work_leaves_the_rest(owner, project):
    plan_it(owner, project, steps="Build it 60")
    log(owner, minutes="45", finished="no")
    assert "About 15 minutes left, 45 done" in words(owner.get(f"/parts/{project}"))
    log(owner, minutes="45", finished="no", form="form-two")  # the estimate was too low
    assert "About 10 minutes left, 90 done" in words(owner.get(f"/parts/{project}"))


def test_the_same_work_form_counts_once_and_can_be_taken_back(owner, project, config):
    plan_it(owner, project)
    log(owner), log(owner)
    assert run(config, "SELECT count(*) FROM step_work") == [(1,)]
    assert owner.post("/work/1/delete").status_code == 303
    assert run(config, "SELECT done_on FROM step WHERE id = 1") == [(None,)]


def test_a_step_with_work_cannot_be_removed(owner, project, config):
    plan_it(owner, project)
    log(owner, finished="no")
    assert owner.post("/steps/1/delete").status_code == 409
    assert owner.post("/steps/2/delete").status_code == 303
    assert run(config, "SELECT id FROM step") == [(1,)]


def test_a_graded_part_leaves_the_plan(owner, project, config):
    plan_it(owner, project)
    ids = [str(r[0]) for r in run(config, "SELECT id FROM mark_component ORDER BY position")]
    owner.post("/courses/ex1-tea/marks", data={"id": ids, "score": ["55" if i == str(project) else "" for i in ids]})
    assert "Choose a topic" not in words(owner.get("/")) and owner.get(f"/parts/{project}").status_code == 404


def test_tests_and_the_paper_are_no_deadlines(owner, example, config):
    scheme(owner)
    parts = dict(run(config, "SELECT name, id FROM mark_component"))
    assert owner.get(f"/parts/{parts['Unit test 1']}").status_code == 404
    assert owner.get(f"/parts/{parts['Semester paper']}").status_code == 404
    assert owner.get(f"/parts/{parts['CLA-2']}").status_code == 200


def test_wrong_input_saves_nothing(owner, project, config):
    assert owner.post(f"/parts/{project}/due", data={"due": "soon"}).status_code == 400
    assert owner.post(f"/parts/{project}/steps", data={"steps": "no minutes"}).status_code == 400
    assert owner.post("/steps/9/work", data={"minutes": "5", "finished": "yes", "form_id": "form-abc"}).status_code == 404
    assert run(config, "SELECT * FROM step") == run(config, "SELECT * FROM deadline") == []


def test_removing_a_part_from_the_scheme_removes_its_steps(owner, project, config):
    plan_it(owner, project)
    log(owner)
    rows = run(config, "SELECT id, name, part, weight, maximum FROM mark_component ORDER BY position")
    names = ["" if r[0] == project else r[1] for r in rows]
    response = owner.post("/courses/ex1-tea/scheme", data={
        "id": [str(r[0]) for r in rows], "name": names, "part": [r[2] for r in rows],
        "weight": [r[3] for r in rows], "maximum": [r[4] for r in rows], "source": ""})
    assert response.status_code == 303 and run(config, "SELECT * FROM step_work") == []


def test_the_week_counts_work_too(owner, project):
    plan_it(owner, project)
    rate(owner, "ex1-tea-u1-t01", minutes="15")
    log(owner, minutes="25", day="yesterday")
    page = words(owner.get("/"))
    assert "Last seven days 40 min" in page and "Done today: 1 sitting, 15 minutes" in page
