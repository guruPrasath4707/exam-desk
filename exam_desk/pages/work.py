"""One part of the marks with a deadline: its date, its steps, and the work on them."""

import re
import sqlite3
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db
from ..render import page
from .courses import get_course
from .sheets import get_work
from .units import get_row

router = APIRouter()

Text = Annotated[str, Form()]


def read_steps(text: str) -> list[tuple[str, int]]:
    """One step per line, ending in its minutes: 'Draw the ER diagram 60' or '... 1.5 h'."""
    steps = []
    for line in text.splitlines():
        if not line.strip():
            continue
        found = re.fullmatch(r"(.*\S)[\s,:-]+(\d{1,3}(?:\.\d)?)\s*(h|hours?|min|minutes?|m)?", line.strip(), re.I)
        minutes = round(float(found[2]) * (60 if (found[3] or "").lower().startswith("h") else 1)) if found else 0
        if not 5 <= minutes <= 600:
            raise ValueError(f"End each line with its minutes, from 5 to 600: {line.strip()}")
        steps.append((found[1].rstrip(" ,:-"), minutes))
    if not steps:
        raise ValueError("Write at least one step.")
    return steps


def get_part(con: sqlite3.Connection, part_id: int) -> tuple[dict, sqlite3.Row]:
    """Only parts that can have a deadline: not graded, not a test, not the paper."""
    row = get_row(con, "mark_component", part_id)
    part = next((w for w in get_work(con, row["course_id"]) if w["id"] == part_id), None)
    if part is None:
        raise HTTPException(404)
    return part, get_course(con, row["course_id"])


def part_page(request: Request, part_id: int, status: int = 200, problem: str = "", typed: str = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        part, course = get_part(con, part_id)
        log = con.execute(
            "SELECT step_work.*, step.title FROM step_work JOIN step ON step.id = step_id"
            " WHERE component_id = ? ORDER BY worked_on DESC, step_work.id DESC", (part_id,)).fetchall()
    first = next((s for s in part["steps"] if s["left"]), None)
    return page(request, "part.html", status, part=part, course=course, first=first, log=log,
                today=request.app.state.today(), problem=problem, typed=typed)


@router.get("/parts/{part_id}")
def show_part(request: Request, part_id: int):
    return part_page(request, part_id)


@router.post("/parts/{part_id}/due")
def save_due(request: Request, part_id: int, due: Text = ""):
    try:
        day = date.fromisoformat(due.strip()).isoformat() if due.strip() else None
    except ValueError:
        return part_page(request, part_id, 400, "The date must look like 2027-04-12.")
    with db.open_db(request.app.state.config.db_path) as con:
        get_part(con, part_id)
        con.execute("DELETE FROM deadline WHERE component_id = ?", (part_id,))
        if day:
            con.execute("INSERT INTO deadline (component_id, due_on) VALUES (?, ?)", (part_id, day))
    return RedirectResponse(f"/parts/{part_id}", 303)


@router.post("/parts/{part_id}/steps")
def add_steps(request: Request, part_id: int, steps: Text = ""):
    try:
        read = read_steps(steps)
    except ValueError as error:
        return part_page(request, part_id, 400, str(error), steps)
    with db.open_db(request.app.state.config.db_path) as con:
        get_part(con, part_id)
        last = con.execute("SELECT coalesce(max(position), 0) FROM step WHERE component_id = ?",
                           (part_id,)).fetchone()[0]
        con.executemany("INSERT INTO step (component_id, position, title, minutes) VALUES (?, ?, ?, ?)",
                        [(part_id, n, title, minutes) for n, (title, minutes) in enumerate(read, last + 1)])
    return RedirectResponse(f"/parts/{part_id}", 303)


@router.post("/steps/{step_id}/delete")
def delete_step(request: Request, step_id: int):
    """Only a step nobody worked on, so no minutes get lost."""
    with db.open_db(request.app.state.config.db_path) as con:
        step = get_row(con, "step", step_id)
        if con.execute("SELECT 1 FROM step_work WHERE step_id = ?", (step_id,)).fetchone():
            raise HTTPException(409)
        con.execute("DELETE FROM step WHERE id = ?", (step_id,))
    return RedirectResponse(f"/parts/{step['component_id']}", 303)


@router.post("/steps/{step_id}/work")
def log_work(request: Request, step_id: int, minutes: Annotated[int, Form(ge=0, le=600)],
             finished: Annotated[Literal["yes", "no"], Form()],
             form_id: Annotated[str, Form(min_length=8, max_length=64, pattern="^[A-Za-z0-9_-]+$")],
             day: Annotated[Literal["today", "yesterday"], Form()] = "today"):
    on = (request.app.state.today() - timedelta(days=day == "yesterday")).isoformat()
    with db.open_db(request.app.state.config.db_path) as con:
        get_row(con, "step", step_id)
        con.execute(
            "INSERT INTO step_work (step_id, worked_on, minutes, finished, form_id) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (form_id) DO UPDATE SET minutes = excluded.minutes, finished = excluded.finished"
            " WHERE step_id = excluded.step_id", (step_id, on, minutes, finished == "yes", form_id))
        set_done(con, step_id)
        work_id = con.execute("SELECT id FROM step_work WHERE form_id = ?", (form_id,)).fetchone()["id"]
    return RedirectResponse(f"/?worked={work_id}", 303)


@router.post("/work/{work_id}/delete")
def take_back(request: Request, work_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        work = get_row(con, "step_work", work_id)
        con.execute("DELETE FROM step_work WHERE id = ?", (work_id,))
        set_done(con, work["step_id"])
        part = get_row(con, "step", work["step_id"])["component_id"]
    return RedirectResponse(f"/parts/{part}", 303)


def set_done(con: sqlite3.Connection, step_id: int) -> None:
    """A step is done if the last work on it says so."""
    con.execute("UPDATE step SET done_on = (SELECT iif(finished, worked_on, NULL) FROM step_work"
                " WHERE step_id = step.id ORDER BY worked_on DESC, id DESC LIMIT 1) WHERE id = ?", (step_id,))
