"""Today: the daily plan, one topic, and what a test covers.

The sums are in plan.py and marks.py. This file only reads the database for them.
"""

import re
import sqlite3
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, library, marks, plan
from ..render import page
from .courses import semester_view
from .marks import get_grades
from .mocks import running_mock
from .sheets import Sheet, get_budget, get_checks, get_times, get_windows, is_test, read_sheet
from .attempts import questions_on
from .sitting import get_files, get_points, get_topic, open_sitting, save_check, step_of
from .units import get_unit

router = APIRouter()

# Topics that the recursion tree helps with, by words of their title.
TREE_TOPICS = re.compile(
    r"recurren|recursion|recursive|divide and conquer|merge ?sort|master.{0,3} theorem|binary search\b(?! tree)", re.I)
SHOW_RESULTS = 14  # days that a new test result stays on the Today page


# --- Reading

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
    if course.parts:
        return None
    if not course.topics:
        return "no topics in the semester file yet"
    if not course.tests:
        return "no test dates yet"
    if plan.next_test(course, today) is None:
        return "no test left"
    return None


# Everything that took minutes: sittings on topics, and work on steps.
DONE = """
    SELECT done.*, course.semester_id FROM (
        SELECT checked_on AS day, minutes, course_id FROM topic_check
            JOIN topic ON topic.id = topic_id JOIN unit ON unit.id = unit_id
        UNION ALL
        SELECT worked_on, step_work.minutes, course_id FROM step_work
            JOIN step ON step.id = step_id JOIN mark_component ON mark_component.id = component_id
        UNION ALL  -- questions without a topic give no rating, but they took time
        SELECT started_on, attempt.minutes, course_id FROM attempt
            JOIN question ON question.id = question_id JOIN unit ON unit.id = question.unit_id
            WHERE attempt.result IS NOT NULL AND attempt.check_id IS NULL AND attempt.minutes IS NOT NULL
    ) AS done JOIN course ON course.id = done.course_id
"""


def today_view(con: sqlite3.Connection, semester: sqlite3.Row, today: date) -> dict:
    view = semester_view(con, semester, today)
    budget, (times, own), top = get_budget(con), get_times(con), get_grades(con)[0]
    minutes = budget.on(today)
    windows = get_windows(con, semester["id"])
    rows = {c["row"]["id"]: c["row"] for c in view["courses"]}
    sheets = {key: read_sheet(con, key, windows) for key in rows}
    left_out = {key: why_left_out(rows[key], s.plan, today) for key, s in sheets.items()}
    courses = [s.plan for key, s in sheets.items() if not left_out[key]]

    spent: dict[date, int] = {}
    for row in con.execute(
            DONE + " WHERE semester_id = ?", (semester["id"],)):
        day = date.fromisoformat(row["day"])
        spent[day] = spent.get(day, 0) + row["minutes"]

    done, done_minutes = Counter(), 0
    for row in con.execute(DONE + " WHERE day = ?", (today.isoformat(),)):
        done[row["course_id"]] += 1
        done_minutes += row["minutes"]
    news = [n for key, row in rows.items() if (n := course_news(row, sheets[key], today, top))]
    coming = next((w for w in windows if (w["ends_on"] or w["starts_on"]) >= today.isoformat()
                   or w["ends_on"] is None), None)
    return {
        **view, "minutes": minutes, "rows": rows, "news": news, "coming": coming,
        "units": {u["id"]: u for c in view["courses"] for u in c["units"]},
        "plan": plan.make(courses, today, minutes, done_minutes, done, times, budget),
        "outlook": plan.outlook(courses, today, budget, done_minutes, times),
        "tests": {c.id: plan.next_test(c, today) for c in courses},
        "week": plan.week([t for s in sheets.values() for t in s.plan.topics], spent, today),
        "left_out": {key: reason for key, reason in left_out.items() if reason},
        "done": sum(done.values()), "done_minutes": done_minutes,
        "full": min(100, round(done_minutes * 100 / minutes)) if minutes else 100 * bool(done_minutes),
        "usual": budget.usual, "own_times": own,
        "work": [(rows[key], part) for key, s in sheets.items() for part in s.work],
        # Only then do the three buttons decide about today.
        "as_usual": today not in budget.days and today.weekday() not in budget.weekdays}


# --- Today

def what_waits(con: sqlite3.Connection, sources, topic_id: str) -> dict:
    """What the first sitting of the day can use."""
    topic = get_topic(con, topic_id)
    return {"points": len(get_points(con, topic_id)), "files": len(get_files(con, sources, topic)),
            "question": next(iter(questions_on(con, topic_id)), None)}


def just_saved(con: sqlite3.Connection, check_id: int, since: str) -> sqlite3.Row | None:
    return con.execute(
        "SELECT topic_check.*, topic.title, (SELECT count(*) FROM missed_point JOIN sitting"
        " ON sitting.id = sitting_id WHERE check_id = topic_check.id) AS missed"
        " FROM topic_check JOIN topic ON topic.id = topic_id WHERE topic_check.id = ? AND checked_on >= ?",
        (check_id, since)).fetchone()


@router.get("/")
def show_today(request: Request, saved: int = 0, worked: int = 0):
    state = request.app.state
    day, sources = state.today().isoformat(), state.config.sources_dir
    with db.open_db(state.config.db_path) as con:
        rows = con.execute("SELECT * FROM semester WHERE status = 'current' ORDER BY number DESC").fetchall()
        semesters = [today_view(con, row, state.today()) for row in rows]
        for view in semesters:
            if view["plan"].now and view["plan"].now[0].kind == "topic":
                view["holds"] = what_waits(con, sources, view["plan"].now[0].topic.id)
        stuck = {t.topic.id for view in semesters for t in view["plan"].now if t.kind == "topic" and plan.stuck(t.topic)}
        running, mock = open_sitting(con, day), running_mock(con)
        work = con.execute("SELECT step_work.*, step.title FROM step_work JOIN step ON step.id = step_id"
                           " WHERE step_work.id = ?", (worked,)).fetchone()
        check = just_saved(con, saved, (state.today() - timedelta(days=1)).isoformat())
    return page(request, "today.html", semesters=semesters, today=state.today(), lengths=(30, 45, 60),
                running=running, mock=mock, stuck=stuck, step=running and step_of(running), saved=check, worked=work,
                in_inbox=len(library.waiting(sources)))


@router.post("/plan/minutes")
def save_minutes(request: Request, minutes: Annotated[int, Form(ge=20, le=180)]):
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("INSERT INTO setting (key, value) VALUES ('daily_minutes', ?)"
                    " ON CONFLICT (key) DO UPDATE SET value = excluded.value", (str(minutes),))
    return RedirectResponse("/", 303)


@router.post("/plan/more")
def one_more(request: Request):
    """Room for one more topic today. Tomorrow is as usual."""
    today = request.app.state.today()
    with db.open_db(request.app.state.config.db_path) as con:
        for row in con.execute("SELECT * FROM semester WHERE status = 'current' ORDER BY number DESC").fetchall():
            view = today_view(con, row, today)
            if view["plan"].waiting and not view["plan"].now:
                minutes = min(600, view["done_minutes"] + view["plan"].waiting[0].minutes)
                con.execute("INSERT INTO day_plan (day, minutes) VALUES (?, ?)"
                            " ON CONFLICT (day) DO UPDATE SET minutes = excluded.minutes",
                            (today.isoformat(), minutes))
                break
    return RedirectResponse("/", 303)


# --- One topic

@router.get("/topics/{topic_id}")
def show_topic(request: Request, topic_id: str):
    config, today = request.app.state.config, request.app.state.today()
    with db.open_db(config.db_path) as con:
        topic = get_topic(con, topic_id)
        unit, course = get_unit(con, topic["unit_id"])
        windows = get_windows(con, course["semester_id"])
        sheet = read_sheet(con, course["id"], windows)
        note = con.execute("SELECT * FROM topic_note WHERE topic_id = ?", (topic_id,)).fetchone()
        known = next(t for t in sheet.plan.topics if t.id == topic_id)
        now = plan.state(known)
        files = get_files(con, config.sources_dir, topic)
        points, questions = get_points(con, topic_id), questions_on(con, topic_id)
        checks = get_checks(con, topic_id)
        times, own = get_times(con)
        task = next((t for t in plan.make_tasks(sheet.plan, today) if t.topic.id == topic_id), None)
        news = course_news(course, sheet, today, get_grades(con)[0])
    return page(request, "topic.html", task=task, news=news, topic=topic, unit=unit, course=course, state=now, tested=plan.tested(known), stuck=plan.stuck(known), note=note, tree=bool(TREE_TOPICS.search(topic["title"])), files=files,
                questions=questions, notes=len(points), missed=sum(p["missed"] for p in points), checks=checks, minutes=times[now], estimate=now not in own)


@router.post("/topics/{topic_id}/note")
def save_note(request: Request, topic_id: str, body: Annotated[str, Form()] = ""):
    """What you will try. An empty text removes it."""
    with db.open_db(request.app.state.config.db_path) as con:
        get_topic(con, topic_id)
        con.execute("DELETE FROM topic_note WHERE topic_id = ?", (topic_id,))
        if body.strip():
            con.execute("INSERT INTO topic_note (topic_id, body, written_on) VALUES (?, ?, ?)",
                        (topic_id, body.strip(), request.app.state.today().isoformat()))
    return RedirectResponse(f"/topics/{topic_id}", 303)


@router.post("/topics/{topic_id}/check")
def rate_topic(request: Request, topic_id: str, minutes: Annotated[int, Form(ge=0, le=600)],
               result: Annotated[Literal["weak", "shaky", "solid"], Form()],
               form_id: Annotated[str, Form(min_length=8, max_length=64, pattern="^[A-Za-z0-9_-]+$")],
               day: Annotated[Literal["today", "yesterday"], Form()] = "today"):
    """Without a sitting, for practice you did somewhere else."""
    with db.open_db(request.app.state.config.db_path) as con:
        get_topic(con, topic_id)
        on = request.app.state.today() - timedelta(days=day == "yesterday")
        check_id = save_check(con, on, topic_id, result, minutes, form_id)
    return RedirectResponse(f"/?saved={check_id}", 303)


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
