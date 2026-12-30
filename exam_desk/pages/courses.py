"""Home, one course, one unit."""

import sqlite3
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, overview
from ..render import page
from .marks import get_grades, summarise

router = APIRouter()

UNITS = """
    SELECT unit.*,
        (SELECT count(*) FROM topic WHERE unit_id = unit.id) AS topics,
        (SELECT count(*) FROM note_point WHERE unit_id = unit.id) AS notes,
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
    """Everything the home page shows for one semester."""
    courses = []
    for row in con.execute(COURSES + " WHERE semester_id = ? ORDER BY position", (semester["id"],)):
        units = get_units(con, row["id"])
        courses.append({
            "row": row, "units": units, "started": sum(u["started"] for u in units),
            "result": summarise(con, row["id"])})

    plain = [overview.Course(c["row"]["id"], c["row"]["credits"],
                             [overview.Unit(u["id"], bool(u["started"])) for u in c["units"]])
             for c in courses]
    study = overview.study_next(plain)
    if study:
        course = next(c for c in courses if c["row"]["id"] == study.course)
        unit = next(u for u in course["units"] if u["id"] == study.unit)
        study = {"course": course["row"], "unit": unit, "left": study.left}

    rows = con.execute("SELECT * FROM test_window WHERE semester_id = ?", (semester["id"],)).fetchall()
    windows = [overview.Window(
        w["name"], date.fromisoformat(w["starts_on"]),
        date.fromisoformat(w["ends_on"]) if w["ends_on"] else None) for w in rows]
    starts = date.fromisoformat(semester["starts_on"]) if semester["starts_on"] else None
    return {
        "row": semester, "courses": courses, "study": study,
        "progress": overview.progress(plain),
        "total": sum(c["row"]["credits"] or 0 for c in courses),
        "countdown": overview.countdown(today, windows),
        "timeline": overview.timeline(today, starts, windows),
        "dates_confirmed": all(w["confirmed"] for w in rows)}


@router.get("/")
def home(request: Request):
    state = request.app.state
    with db.open_db(state.config.db_path) as con:
        semesters = con.execute("SELECT * FROM semester ORDER BY number DESC").fetchall()
        current = [semester_view(con, s, state.today()) for s in semesters if s["status"] == "current"]
        earlier = [(s, con.execute(COURSES + " WHERE semester_id = ? ORDER BY position",
                                   (s["id"],)).fetchall())
                   for s in semesters if s["status"] != "current"]
    return page(request, "home.html", current=current, earlier=earlier)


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


@router.get("/units/{unit_id}")
def show_unit(request: Request, unit_id: str):
    with db.open_db(request.app.state.config.db_path) as con:
        unit = con.execute(UNITS + " WHERE unit.id = ?", (unit_id,)).fetchone()
        if unit is None:
            raise HTTPException(404)
        course = get_course(con, unit["course_id"])
        topics = con.execute(
            "SELECT * FROM topic WHERE unit_id = ? ORDER BY position", (unit_id,)).fetchall()
    return page(request, "unit.html", unit=unit, course=course, topics=topics)


@router.post("/units/{unit_id}/started")
def switch_started(request: Request, unit_id: str, started: Annotated[Literal["yes", "no"], Form()]):
    with db.open_db(request.app.state.config.db_path) as con:
        changed = con.execute(
            "UPDATE unit SET started = ? WHERE id = ?", (started == "yes", unit_id)).rowcount
    if not changed:
        raise HTTPException(404)
    return RedirectResponse(f"/units/{unit_id}", 303)
