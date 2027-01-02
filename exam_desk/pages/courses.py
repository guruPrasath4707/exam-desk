"""All courses, and one course."""

import sqlite3
from collections import Counter
from datetime import date

from fastapi import APIRouter, HTTPException, Request

from .. import db, overview, plan
from ..render import page
from .marks import get_grades, summarise
from .sheets import get_windows, read_sheet

router = APIRouter()

# Questions whose last try was not full, in the current semesters.
MISTAKES = """
    SELECT last.*, last.id AS attempt_id, question.body, question.marks, question.unit_id, unit.number,
        unit.course_id, topic.title AS topic
    FROM question JOIN unit ON unit.id = question.unit_id
    JOIN course ON course.id = unit.course_id JOIN semester ON semester.id = course.semester_id
    LEFT JOIN topic ON topic.id = question.topic_id
    JOIN attempt AS last ON last.id = (
        SELECT id FROM attempt WHERE question_id = question.id AND result IS NOT NULL
        ORDER BY started_at DESC, id DESC LIMIT 1)
    WHERE last.result != 'full' AND question.wrong_reason IS NULL AND semester.status = 'current'
    ORDER BY course.position, last.started_at DESC
"""


def get_mistakes(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute(MISTAKES).fetchall()

UNITS = """
    SELECT unit.*,
        (SELECT count(*) FROM topic WHERE unit_id = unit.id) AS topics,
        (SELECT count(*) FROM note_point WHERE unit_id = unit.id AND wrong_reason IS NULL) AS notes,
        (SELECT count(*) FROM material WHERE unit_id = unit.id AND wrong_reason IS NULL) AS materials,
        (SELECT count(*) FROM question WHERE unit_id = unit.id AND wrong_reason IS NULL) AS questions
    FROM unit
"""
COURSES = """
    SELECT course.*, semester.name AS semester_name
    FROM course JOIN semester ON semester.id = course.semester_id
"""


def get_course(con: sqlite3.Connection, course_id: str) -> sqlite3.Row:
    course = con.execute(COURSES + " WHERE course.id = ?", (course_id,)).fetchone()
    if course is None:
        raise HTTPException(404)
    return course


def get_units(con: sqlite3.Connection, course_id: str) -> list[sqlite3.Row]:
    return con.execute(UNITS + " WHERE course_id = ? ORDER BY number", (course_id,)).fetchall()


def semester_view(con: sqlite3.Connection, semester: sqlite3.Row, today: date) -> dict:
    """What the Today and Courses pages both show for one semester."""
    courses = []
    for row in con.execute(COURSES + " WHERE semester_id = ? ORDER BY position", (semester["id"],)):
        units = get_units(con, row["id"])
        courses.append({
            "row": row, "units": units, "started": sum(u["started"] for u in units),
            "result": summarise(con, row["id"])})

    plain = [overview.Course(c["row"]["id"], c["row"]["credits"],
                             [overview.Unit(u["id"], bool(u["started"])) for u in c["units"]])
             for c in courses]
    rows = con.execute("SELECT * FROM test_window WHERE semester_id = ?", (semester["id"],)).fetchall()
    windows = [overview.Window(
        w["name"], date.fromisoformat(w["starts_on"]),
        date.fromisoformat(w["ends_on"]) if w["ends_on"] else None) for w in rows]
    return {
        "row": semester, "courses": courses,
        "progress": overview.progress(plain),
        "top": get_grades(con)[0],
        "width": max((u["number"] for c in courses for u in c["units"]), default=0),
        "countdown": overview.countdown(today, windows),
        "dates": overview.dates(today, windows),
        "dates_confirmed": all(w["confirmed"] for w in rows)}


def count_states(con: sqlite3.Connection, view: dict) -> dict[str, Counter]:
    """For each unit, how many topics are new, weak, shaky, solid by your own word, and tested."""
    windows = get_windows(con, view["row"]["id"])
    states: dict[str, Counter] = {}
    for course in view["courses"]:
        for topic in read_sheet(con, course["row"]["id"], windows).plan.topics:
            states.setdefault(topic.unit, Counter())["tested" if plan.tested(topic) else plan.state(topic)] += 1
    return states


@router.get("/courses")
def show_courses(request: Request):
    state = request.app.state
    with db.open_db(state.config.db_path) as con:
        semesters = [semester_view(con, row, state.today()) for row in con.execute(
            "SELECT * FROM semester WHERE status = 'current' ORDER BY number DESC").fetchall()]
        for view in semesters:
            view["states"] = count_states(con, view)
        again = len(get_mistakes(con))
        rows = con.execute(
            "SELECT * FROM semester WHERE status != 'current' ORDER BY number DESC").fetchall()
        earlier = [(s, con.execute(COURSES + " WHERE semester_id = ? ORDER BY position",
                                   (s["id"],)).fetchall()) for s in rows]
    return page(request, "courses.html", semesters=semesters, earlier=earlier, again=again)


@router.get("/courses/{course_id}")
def show_course(request: Request, course_id: str):
    with db.open_db(request.app.state.config.db_path) as con:
        course = get_course(con, course_id)
        units = get_units(con, course_id)
        result = summarise(con, course_id)
        top = get_grades(con)[0]
    upcoming = next((u["id"] for u in units if not u["started"]), None)
    return page(request, "course.html", course=course, units=units, upcoming=upcoming,
                result=result, top=top)
