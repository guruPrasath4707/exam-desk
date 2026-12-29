"""Courses, one course, one unit."""

from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db
from ..render import page

router = APIRouter()

UNITS = """
    SELECT unit.*,
        (SELECT count(*) FROM note_point WHERE unit_id = unit.id) AS notes,
        (SELECT count(*) FROM question WHERE unit_id = unit.id) AS questions
    FROM unit
"""
COURSES = """
    SELECT course.*, semester.name AS semester_name
    FROM course JOIN semester ON semester.id = course.semester_id
"""


@router.get("/")
def home(request: Request):
    with db.open_db(request.app.state.config.db_path) as con:
        semesters = con.execute("SELECT * FROM semester ORDER BY number DESC").fetchall()
        by_semester = {s["id"]: [] for s in semesters}
        for course in con.execute(COURSES + " ORDER BY course.position"):
            by_semester[course["semester_id"]].append(course)
    return page(
        request, "home.html", courses=by_semester,
        current=[s for s in semesters if s["status"] == "current"],
        earlier=[s for s in semesters if s["status"] != "current"])


@router.get("/courses/{course_id}")
def show_course(request: Request, course_id: str):
    with db.open_db(request.app.state.config.db_path) as con:
        course = con.execute(COURSES + " WHERE course.id = ?", (course_id,)).fetchone()
        if course is None:
            raise HTTPException(404)
        units = con.execute(
            UNITS + " WHERE course_id = ? ORDER BY number", (course_id,)).fetchall()
    return page(request, "course.html", course=course, units=units)


@router.get("/units/{unit_id}")
def show_unit(request: Request, unit_id: str):
    with db.open_db(request.app.state.config.db_path) as con:
        unit = con.execute(UNITS + " WHERE unit.id = ?", (unit_id,)).fetchone()
        if unit is None:
            raise HTTPException(404)
        course = con.execute(
            COURSES + " WHERE course.id = ?", (unit["course_id"],)).fetchone()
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
