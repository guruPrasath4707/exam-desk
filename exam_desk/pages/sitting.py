"""One sitting on a topic: read, close, recall, compare.

The notes are only sent while reading and while comparing. The step is worked out
from the times in the database, so a reload or another device goes on where you were.
"""

import sqlite3
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, plan
from ..render import page
from .attempts import Keys, Reason, Said, Wish, judge, questions_on, show_parts, start_attempt
from .notes import files_by_name
from .sheets import get_times, get_windows, read_sheet
from .units import get_materials, get_row, get_unit

router = APIRouter()

LONGEST = 600  # minutes that one rating can hold


# --- Reading

def get_topic(con: sqlite3.Connection, topic_id: str) -> sqlite3.Row:
    topic = con.execute("SELECT * FROM topic WHERE id = ?", (topic_id,)).fetchone()
    if topic is None:
        raise HTTPException(404)
    return topic


def topic_state(con: sqlite3.Connection, topic_id: str, course: sqlite3.Row) -> str:
    sheet = read_sheet(con, course["id"], get_windows(con, course["semester_id"]))
    return plan.state(next(t for t in sheet.plan.topics if t.id == topic_id))


def get_points(con: sqlite3.Connection, topic_id: str) -> list[sqlite3.Row]:
    """The notes on a topic. What was missed in the last sitting comes first."""
    return con.execute("""
        SELECT note_point.*, missed_point.point_id IS NOT NULL AS missed FROM note_point
        LEFT JOIN missed_point ON point_id = note_point.id AND sitting_id =
            (SELECT max(id) FROM sitting WHERE topic_id = note_point.topic_id AND check_id IS NOT NULL)
        WHERE topic_id = ? AND wrong_reason IS NULL
        ORDER BY missed DESC, kind DESC, position""", (topic_id,)).fetchall()


def get_files(con: sqlite3.Connection, sources, topic: sqlite3.Row) -> list[dict]:
    return [m for m in get_materials(con, sources, topic["unit_id"])
            if m["wrong_reason"] is None and m["topic_id"] in (None, topic["id"])]


def open_sitting(con: sqlite3.Connection, today: str) -> sqlite3.Row | None:
    """The sitting that was started today and is not finished."""
    return con.execute(
        "SELECT sitting.*, topic.title, topic.unit_id FROM sitting JOIN topic ON topic.id = topic_id"
        " WHERE check_id IS NULL AND started_on = ? ORDER BY sitting.id DESC LIMIT 1", (today,)).fetchone()


def get_running(con: sqlite3.Connection, sitting_id: int) -> sqlite3.Row:
    sitting = get_row(con, "sitting", sitting_id)
    if sitting["check_id"] is not None:
        raise HTTPException(409)  # finished already, perhaps in another tab
    return sitting


def step_of(sitting: sqlite3.Row) -> str:
    if sitting["compared_at"]:
        return "compare"
    return "recall" if sitting["closed_at"] else "read"


def get_attempt(con: sqlite3.Connection, sitting_id: int) -> sqlite3.Row | None:
    """The question of this sitting, if its topic has one."""
    return con.execute("SELECT * FROM attempt WHERE sitting_id = ?", (sitting_id,)).fetchone()


def give_question(con: sqlite3.Connection, request: Request, sitting_id: int, topic_id: str) -> None:
    """Once per sitting, when the notes are closed."""
    if get_attempt(con, sitting_id) is None and (found := questions_on(con, topic_id)):
        start_attempt(con, request, found[0]["id"], sitting_id)


# --- The steps

@router.post("/topics/{topic_id}/start")
def start(request: Request, topic_id: str):
    today, now = request.app.state.today().isoformat(), request.app.state.now()
    with db.open_db(request.app.state.config.db_path) as con:
        topic = get_topic(con, topic_id)
        running = open_sitting(con, today)
        if running and running["topic_id"] == topic_id:
            sitting_id = running["id"]
        else:
            _, course = get_unit(con, topic["unit_id"])
            # What you knew before is recalled first. Reading first would only feel like knowing.
            known = topic_state(con, topic_id, course) in ("shaky", "solid")
            stamp = now.isoformat(timespec="seconds")
            sitting_id = con.execute(
                "INSERT INTO sitting (topic_id, started_on, started_at, closed_at) VALUES (?, ?, ?, ?)",
                (topic_id, today, stamp, stamp if known else None)).lastrowid
            if known:
                give_question(con, request, sitting_id, topic_id)
    return RedirectResponse(f"/sittings/{sitting_id}", 303)


@router.get("/sittings/{sitting_id}")
def show_sitting(request: Request, sitting_id: int):
    return sitting_page(request, sitting_id)


def sitting_page(request: Request, sitting_id: int, status: int = 200, problem: str = "", typed=None):
    config, now = request.app.state.config, request.app.state.now()
    with db.open_db(config.db_path) as con:
        sitting = get_row(con, "sitting", sitting_id)
        topic = get_topic(con, sitting["topic_id"])
        if sitting["check_id"] is not None:
            return RedirectResponse(f"/topics/{topic['id']}", 303)
        unit, course = get_unit(con, topic["unit_id"])
        state = topic_state(con, topic["id"], course)
        points = get_points(con, topic["id"])
        files = get_files(con, config.sources_dir, topic)
        names = files_by_name(con, request, unit, course)
        times, own = get_times(con)
        attempt = get_attempt(con, sitting_id)
        shown = show_parts(con, config.sources_dir, attempt) if attempt else {"attempt": None}
    step, started = step_of(sitting), datetime.fromisoformat(sitting["started_at"])
    elapsed, planned = max(0, int((now - started).total_seconds())), times[state]
    return page(
        request, "sitting.html", status, problem=problem, typed=typed or {}, **shown, sitting=sitting, topic=topic, unit=unit, course=course, state=state,
        step=step, files=files, names=names, number=len(points),
        points=points if step != "recall" else [],  # the recall page must not hold them
        planned=planned, estimate=state not in own, elapsed=elapsed, started=started, until=started + timedelta(minutes=planned),
        minutes=min(LONGEST, max(1, round(elapsed / 60))))


@router.post("/sittings/{sitting_id}/step")
def move(request: Request, sitting_id: int, to: Annotated[Literal["read", "recall", "compare"], Form()],
         recalled: Annotated[str | None, Form()] = None):
    now = request.app.state.now().isoformat(timespec="seconds")
    times = {"read": (None, None), "recall": (now, None), "compare": (now, now)}[to]
    with db.open_db(request.app.state.config.db_path) as con:
        sitting = get_running(con, sitting_id)
        if to == "recall":
            give_question(con, request, sitting_id, sitting["topic_id"])
        elif to == "compare":
            con.execute("UPDATE attempt SET submitted_at = ? WHERE sitting_id = ? AND submitted_at IS NULL",
                        (now, sitting_id))
        con.execute("UPDATE sitting SET closed_at = ?, compared_at = ?, recalled = coalesce(?, recalled)"
                    " WHERE id = ?", (*times, recalled and recalled.strip(), sitting_id))
    return RedirectResponse(f"/sittings/{sitting_id}", 303)


@router.post("/sittings/{sitting_id}/finish")
def finish(request: Request, sitting_id: int, minutes: Annotated[int, Form(ge=0, le=LONGEST)],
           result: Annotated[Literal["weak", "shaky", "solid"] | None, Form()] = None,
           had: Annotated[list[int], Form()] = [], solved: Annotated[bool, Form()] = False,
           said: Said = None, reason: Reason = None, key: Keys = [], wish: Wish = None):
    """With a question, its result gives the rating. Without one, the ticks at the notes do.
    Without notes too, you choose it."""
    problem = ""
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("BEGIN IMMEDIATE")  # a second tap waits here until the first one is saved
        sitting = get_row(con, "sitting", sitting_id)
        if sitting["check_id"] is not None:
            return RedirectResponse(f"/?saved={sitting['check_id']}", 303)
        points = {p["id"] for p in get_points(con, sitting["topic_id"])}
        attempt = get_attempt(con, sitting_id)
        if step_of(sitting) != "compare" or not set(had) <= points:
            raise HTTPException(409)
        if attempt:
            answered, problem = judge(con, attempt, said, key, reason)
            result = answered and plan.rate_question(answered, wish)
        elif points:
            result = plan.rate(len(set(had)), len(points), solved)
        elif result is None:
            raise HTTPException(409)
        if not problem:
            check_id = save_sitting(con, request, sitting, result, minutes, points - set(had))
    if problem:
        return sitting_page(request, sitting_id, 400, problem, {
            "said": said, "reason": reason, "key": key, "wish": wish, "had": had, "minutes": minutes})
    return RedirectResponse(f"/?saved={check_id}", 303)


def save_sitting(con: sqlite3.Connection, request: Request, sitting: sqlite3.Row, result: str, minutes: int,
                 missed: set[int]) -> int:
    check_id = save_check(con, request.app.state.today(), sitting["topic_id"], result, minutes,
                          f"sitting-{sitting['id']}")
    con.execute("UPDATE sitting SET check_id = ? WHERE id = ?", (check_id, sitting["id"]))
    con.execute("UPDATE attempt SET check_id = ?, minutes = ?, written = ? WHERE sitting_id = ?",
                (check_id, minutes, sitting["recalled"], sitting["id"]))
    con.executemany("INSERT INTO missed_point (sitting_id, point_id) VALUES (?, ?)",
                    [(sitting["id"], point) for point in sorted(missed)])
    return check_id


@router.post("/sittings/{sitting_id}/stop")
def stop(request: Request, sitting_id: int):
    """Leave without a rating. Nothing is counted."""
    with db.open_db(request.app.state.config.db_path) as con:
        get_running(con, sitting_id)
        con.execute("DELETE FROM sitting WHERE id = ?", (sitting_id,))
    return RedirectResponse("/", 303)


def save_check(con: sqlite3.Connection, day: date, topic_id: str, result: str, minutes: int,
               form_id: str) -> int:
    """The same form sent again corrects its rating instead of adding one."""
    con.execute("UPDATE unit SET started = 1 WHERE id = (SELECT unit_id FROM topic WHERE id = ?)", (topic_id,))
    con.execute(
        "INSERT INTO topic_check (topic_id, checked_on, result, minutes, form_id) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (form_id) DO UPDATE SET result = excluded.result, minutes = excluded.minutes"
        " WHERE topic_id = excluded.topic_id",
        (topic_id, day.isoformat(), result, minutes, form_id))
    return con.execute("SELECT id FROM topic_check WHERE form_id = ?", (form_id,)).fetchone()["id"]
