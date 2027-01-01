"""Today: the daily plan, one topic, and what a test covers.

The sums are in plan.py and marks.py. This file only reads the database for them.
"""

import sqlite3
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, marks, plan
from ..render import page
from .courses import semester_view
from .marks import get_grades
from .sheets import Sheet, get_checks, get_windows, is_test, read_sheet
from .units import get_materials, get_unit

router = APIRouter()

DAILY_MINUTES = 45
SHOW_RESULTS = 14  # days that a new test result stays on the Today page


# --- Reading

def daily_minutes(con: sqlite3.Connection) -> int:
    row = con.execute("SELECT value FROM setting WHERE key = 'daily_minutes'").fetchone()
    return int(row["value"]) if row else DAILY_MINUTES


def course_news(row: sqlite3.Row, sheet: Sheet, today: date, top) -> dict | None:
    """What the marks of one course say on the Today page."""
    result = sheet.result
    if result is None or result.problem or result.finished:
        return None
    # By the scheme, not by the calendar: a test may have no date yet.
    test = next((c for c in sheet.components
                 if c.score is None and (is_test(c) or c.part == "paper")), None)
    return {
        "course": row,
        "possible": sheet.aim and sheet.aim.letter == top["letter"],
        "aim": sheet.aim,
        "room": max(Fraction(0), 100 - result.lost - top["lowest"]),
        "part": test,
        "target": marks.target(sheet.aim.share, test.maximum) if test and sheet.aim else None,
        "fresh": [r for r in sheet.reviews if today - sheet.reviewed_on[r.name] <= timedelta(SHOW_RESULTS)],
        "ask": [w["name"] for (w, p), t in zip(sheet.windows, sheet.plan.tests)
                if p and p.score is None and t.last and t.last < today],
    }


def why_left_out(row: sqlite3.Row, course: plan.Course, today: date) -> str | None:
    if row["credits"] == 0:
        return "0 credits, so no grade points"
    if not course.topics:
        return "no topics in the semester file yet"
    if not course.tests:
        return "no test dates yet"
    if plan.next_test(course, today) is None:
        return "no test left"
    return None


def today_view(con: sqlite3.Connection, semester: sqlite3.Row, today: date) -> dict:
    view = semester_view(con, semester, today)
    minutes, top = daily_minutes(con), get_grades(con)[0]
    windows = get_windows(con, semester["id"])
    rows = {c["row"]["id"]: c["row"] for c in view["courses"]}
    sheets = {key: read_sheet(con, key, windows) for key in rows}
    left_out = {key: why_left_out(rows[key], s.plan, today) for key, s in sheets.items()}
    courses = [s.plan for key, s in sheets.items() if not left_out[key]]

    done, done_minutes = Counter(), 0
    for check in con.execute(
            "SELECT unit.course_id, topic_check.minutes FROM topic_check"
            " JOIN topic ON topic.id = topic_id JOIN unit ON unit.id = unit_id WHERE checked_on = ?",
            (today.isoformat(),)):
        done[check["course_id"]] += 1
        done_minutes += check["minutes"]
    news = [n for key, row in rows.items() if (n := course_news(row, sheets[key], today, top))]
    coming = next((w for w in windows if (w["ends_on"] or w["starts_on"]) >= today.isoformat()
                   or w["ends_on"] is None), None)
    return {
        **view, "minutes": minutes, "rows": rows, "news": news, "coming": coming,
        "units": {u["id"]: u for c in view["courses"] for u in c["units"]},
        "plan": plan.make(courses, today, minutes, done_minutes, done),
        "outlook": plan.outlook(courses, today, minutes, done_minutes),
        "tests": {c.id: plan.next_test(c, today) for c in courses},
        "left_out": {key: reason for key, reason in left_out.items() if reason},
        "done": sum(done.values()), "done_minutes": done_minutes,
        "full": min(100, round(done_minutes * 100 / minutes))}


# --- Today

@router.get("/")
def show_today(request: Request):
    state = request.app.state
    with db.open_db(state.config.db_path) as con:
        rows = con.execute("SELECT * FROM semester WHERE status = 'current' ORDER BY number DESC").fetchall()
        semesters = [today_view(con, row, state.today()) for row in rows]
    return page(request, "today.html", semesters=semesters, today=state.today(), lengths=(30, 45, 60))


@router.post("/plan/minutes")
def save_minutes(request: Request, minutes: Annotated[int, Form(ge=20, le=180)]):
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("INSERT INTO setting (key, value) VALUES ('daily_minutes', ?)"
                    " ON CONFLICT (key) DO UPDATE SET value = excluded.value", (str(minutes),))
    return RedirectResponse("/", 303)


# --- One topic

def get_topic(con: sqlite3.Connection, topic_id: str) -> sqlite3.Row:
    topic = con.execute("SELECT * FROM topic WHERE id = ?", (topic_id,)).fetchone()
    if topic is None:
        raise HTTPException(404)
    return topic


@router.get("/topics/{topic_id}")
def show_topic(request: Request, topic_id: str):
    config, today = request.app.state.config, request.app.state.today()
    with db.open_db(config.db_path) as con:
        topic = get_topic(con, topic_id)
        unit, course = get_unit(con, topic["unit_id"])
        windows = get_windows(con, course["semester_id"])
        sheet = read_sheet(con, course["id"], windows)
        now = plan.state(next(t for t in sheet.plan.topics if t.id == topic_id))
        files = [m for m in get_materials(con, config.sources_dir, unit["id"])
                 if m["wrong_reason"] is None and m["topic_id"] in (None, topic_id)]
        notes = con.execute("SELECT count(*) FROM note_point WHERE topic_id = ? AND wrong_reason IS NULL",
                            (topic_id,)).fetchone()[0]
        checks = get_checks(con, topic_id)
    return page(request, "topic.html", topic=topic, unit=unit, course=course, state=now, files=files,
                notes=notes, checks=checks, minutes=plan.MINUTES[now], today=today.isoformat())


@router.post("/topics/{topic_id}/check")
def rate_topic(request: Request, topic_id: str, minutes: Annotated[int, Form(ge=0, le=600)],
               result: Annotated[Literal["weak", "shaky", "solid"], Form()]):
    today = request.app.state.today().isoformat()
    with db.open_db(request.app.state.config.db_path) as con:
        topic = get_topic(con, topic_id)
        con.execute("INSERT INTO topic_check (topic_id, checked_on, result, minutes) VALUES (?, ?, ?, ?)",
                    (topic_id, today, result, minutes))
        con.execute("UPDATE unit SET started = 1 WHERE id = ?", (topic["unit_id"],))
    return RedirectResponse("/", 303)


@router.post("/checks/{check_id}/delete")
def take_back(request: Request, check_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        check = con.execute("SELECT * FROM topic_check WHERE id = ?", (check_id,)).fetchone()
        if check is None:
            raise HTTPException(404)
        con.execute("DELETE FROM topic_check WHERE id = ?", (check_id,))
    return RedirectResponse(f"/topics/{check['topic_id']}", 303)


# --- What a test covers

def test_page(request: Request, window_id: str, status: int = 200, problem: str = "", typed=None):
    with db.open_db(request.app.state.config.db_path) as con:
        window = con.execute("SELECT * FROM test_window WHERE id = ?", (window_id,)).fetchone()
        if window is None:
            raise HTTPException(404)
        others = get_windows(con, window["semester_id"])
        window = next(w for w in others if w["id"] == window_id)
        courses = con.execute("SELECT * FROM course WHERE semester_id = ? ORDER BY position",
                              (window["semester_id"],)).fetchall()
        units = {c["id"]: con.execute("SELECT * FROM unit WHERE course_id = ? ORDER BY number",
                                      (c["id"],)).fetchall() for c in courses}
        days = {r["course_id"]: r["held_on"] or "" for r in con.execute(
            "SELECT * FROM exam WHERE window_id = ?", (window_id,))}
        ticked = {r["unit_id"] for r in con.execute(
            "SELECT unit_id FROM exam_unit WHERE window_id = ?", (window_id,))}
    if typed:
        days, ticked = typed
    return page(request, "test.html", status, window=window, others=others, courses=courses,
                units=units, days=days, ticked=ticked, problem=problem)


@router.get("/tests/{window_id}")
def show_test(request: Request, window_id: str):
    return test_page(request, window_id)


@router.post("/tests/{window_id}")
async def save_test(request: Request, window_id: str):
    # The names of the day fields hold the course id, so the form is read as a whole.
    form = await request.form()
    ticked = {str(u) for u in form.getlist("units")}
    days = {key.removeprefix("day-"): str(value).strip() for key, value in form.items()
            if key.startswith("day-")}
    with db.open_db(request.app.state.config.db_path) as con:
        window = con.execute("SELECT * FROM test_window WHERE id = ?", (window_id,)).fetchone()
        if window is None:
            raise HTTPException(404)
        units = {r["id"]: r["course_id"] for r in con.execute(
            "SELECT unit.id, course_id FROM unit JOIN course ON course.id = course_id"
            " WHERE semester_id = ?", (window["semester_id"],))}
        courses = [r["id"] for r in con.execute(
            "SELECT id FROM course WHERE semester_id = ?", (window["semester_id"],))]
        if not ticked <= set(units) or not set(days) <= set(courses):
            raise HTTPException(409)  # the semester file was loaded again in between
        try:
            for day in days.values():
                if day:
                    date.fromisoformat(day)
        except ValueError:
            problem = "A day must be a date like 2027-01-27. Nothing was saved."
        else:
            problem = ""
            con.execute("DELETE FROM exam_unit WHERE window_id = ?", (window_id,))
            con.execute("DELETE FROM exam WHERE window_id = ?", (window_id,))
            for course in courses:
                if days.get(course) or any(units[u] == course for u in ticked):
                    con.execute("INSERT INTO exam (course_id, window_id, held_on) VALUES (?, ?, ?)",
                                (course, window_id, days.get(course) or None))
            con.executemany("INSERT INTO exam_unit (window_id, unit_id) VALUES (?, ?)",
                            [(window_id, unit) for unit in sorted(ticked)])
    if problem:
        return test_page(request, window_id, 400, problem, (days, ticked))
    return RedirectResponse("/", 303)
