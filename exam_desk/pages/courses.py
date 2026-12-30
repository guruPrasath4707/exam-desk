"""Today, all courses, and one course."""

import sqlite3
from datetime import date

from fastapi import APIRouter, HTTPException, Request

from .. import db, overview
from ..render import page
from .marks import get_grades, summarise

router = APIRouter()

UNITS = """
    SELECT unit.*,
        (SELECT count(*) FROM topic WHERE unit_id = unit.id) AS topics,
        (SELECT count(*) FROM note_point WHERE unit_id = unit.id AND wrong_reason IS NULL) AS notes,
        (SELECT count(*) FROM material WHERE unit_id = unit.id AND wrong_reason IS NULL) AS materials,
        (SELECT count(*) FROM question WHERE unit_id = unit.id) AS questions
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
    """Everything the Today and Courses pages show for one semester."""
    courses = []
    for row in con.execute(COURSES + " WHERE semester_id = ? ORDER BY position", (semester["id"],)):
        units = get_units(con, row["id"])
        courses.append({
            "row": row, "units": units, "started": sum(u["started"] for u in units),
            "result": summarise(con, row["id"])})

    plain = [overview.Course(c["row"]["id"], c["row"]["credits"],
                             [overview.Unit(u["id"], bool(u["started"])) for u in c["units"]])
             for c in courses]
    study = []
    for item in overview.study_order(plain):
        course = next(c for c in courses if c["row"]["id"] == item.course)
        unit = next(u for u in course["units"] if u["id"] == item.unit)
        topics = con.execute("SELECT title FROM topic WHERE unit_id = ? ORDER BY position",
                             (item.unit,)).fetchall()
        study.append({"course": course["row"], "unit": unit, "left": item.left, "topics": topics})

    rows = con.execute("SELECT * FROM test_window WHERE semester_id = ?", (semester["id"],)).fetchall()
    windows = [overview.Window(
        w["name"], date.fromisoformat(w["starts_on"]),
        date.fromisoformat(w["ends_on"]) if w["ends_on"] else None) for w in rows]
    return {
        "row": semester, "courses": courses, "study": study,
        "progress": overview.progress(plain),
        "top": get_grades(con)[0],
        "width": max((u["number"] for c in courses for u in c["units"]), default=0),
        "countdown": overview.countdown(today, windows),
        "dates": overview.dates(today, windows),
        "dates_confirmed": all(w["confirmed"] for w in rows)}


def current_semesters(con: sqlite3.Connection, today: date) -> list[dict]:
    rows = con.execute(
        "SELECT * FROM semester WHERE status = 'current' ORDER BY number DESC").fetchall()
    return [semester_view(con, row, today) for row in rows]


@router.get("/")
def show_today(request: Request):
    state = request.app.state
    with db.open_db(state.config.db_path) as con:
        semesters = current_semesters(con, state.today())
    return page(request, "today.html", semesters=semesters)


@router.get("/courses")
def show_courses(request: Request):
    state = request.app.state
    with db.open_db(state.config.db_path) as con:
        semesters = current_semesters(con, state.today())
        rows = con.execute(
            "SELECT * FROM semester WHERE status != 'current' ORDER BY number DESC").fetchall()
        earlier = [(s, con.execute(COURSES + " WHERE semester_id = ? ORDER BY position",
                                   (s["id"],)).fetchall()) for s in rows]
    return page(request, "courses.html", semesters=semesters, earlier=earlier)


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
