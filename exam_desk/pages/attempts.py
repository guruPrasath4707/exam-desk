"""Trying a question: first the question, then your answer, and only then the right one.

An attempt is either on its own, on the pages here, or part of a sitting, which
shows the same pieces. The answer and its pictures are not sent before submitted_at is set.
"""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, NamedTuple

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, plan
from ..render import page
from .questions import draw, draw_question, get_key_points, send_picture
from .units import get_row, get_unit

router = APIRouter()

LONGEST = 600
REASONS = {"not known": "Did not know it", "forgot a step": "Forgot a step", "careless slip": "Careless slip",
           "out of time": "Ran out of time", "misread": "Misread the question"}

Said = Annotated[Literal["full", "partial", "failed"] | None, Form()]
Reason = Annotated[Literal["not known", "forgot a step", "careless slip", "out of time", "misread"] | None, Form()]
Keys = Annotated[list[int], Form()]
Wish = Annotated[Literal["weak", "shaky", "solid"] | None, Form()]


# --- Choosing and starting

NEXT = """
    SELECT question.*, last.result AS last_result FROM question
    LEFT JOIN attempt AS last ON last.id = (
        SELECT id FROM attempt WHERE question_id = question.id AND result IS NOT NULL
        ORDER BY started_at DESC, id DESC LIMIT 1)
    WHERE topic_id = ? AND wrong_reason IS NULL
    ORDER BY CASE WHEN last.id IS NULL THEN 0 WHEN last.result = 'failed' THEN 1 ELSE 2 END,
        last.started_at, question.id
"""


def questions_on(con: sqlite3.Connection, topic_id: str) -> list[sqlite3.Row]:
    """The next one to try comes first: never tried, then failed, then the oldest."""
    return con.execute(NEXT, (topic_id,)).fetchall()


def start_attempt(con: sqlite3.Connection, request: Request, question_id: int, sitting_id: int | None = None) -> int:
    state = request.app.state
    return con.execute(
        "INSERT INTO attempt (question_id, sitting_id, started_on, started_at) VALUES (?, ?, ?, ?)",
        (question_id, sitting_id, state.today().isoformat(), state.now().isoformat(timespec="seconds"))).lastrowid


# --- Showing and judging, also used by a sitting

def show_parts(con: sqlite3.Connection, sources: Path, attempt: sqlite3.Row) -> dict:
    """What the page may show. Before submitting there is no trace of the answer in it."""
    question = get_row(con, "question", attempt["question_id"])
    shown = {"attempt": attempt, "question": {k: question[k] for k in question.keys() if k != "answer"},
             "question_html": draw_question(con, sources, question), "reasons": REASONS}
    if attempt["submitted_at"]:
        had = {r["key_point_id"] for r in con.execute(
            "SELECT key_point_id FROM attempt_point WHERE attempt_id = ?", (attempt["id"],))}
        shown |= {
            "answer_html": draw(con, sources, question, "answer", f"/attempts/{attempt['id']}/images")
            if question["answer"] else None,
            "key_points": get_key_points(con, question["id"]), "had_keys": had}
    return shown


class Judged(NamedTuple):
    result: str | None
    problem: str


def judge(con: sqlite3.Connection, attempt: sqlite3.Row, said: str | None, keys: list[int], reason: str | None) -> Judged:
    """Save the result of a submitted attempt, or say what is missing."""
    if attempt["submitted_at"] is None:
        raise HTTPException(409)
    points = {p["id"] for p in get_key_points(con, attempt["question_id"])}
    if not set(keys) <= points:
        raise HTTPException(409)  # the question was edited in between
    if said is None:
        return Judged(None, "Say how much of the question you had.")
    result = plan.judge(said, len(set(keys)), len(points))
    if result != "full" and reason is None:
        less = " Not every key point is ticked, so this is not full." if said == "full" else ""
        return Judged(None, f"Say where the marks went.{less}")
    con.execute("UPDATE attempt SET result = ?, reason = ? WHERE id = ?",
                (result, None if result == "full" else reason, attempt["id"]))
    con.execute("DELETE FROM attempt_point WHERE attempt_id = ?", (attempt["id"],))
    con.executemany("INSERT INTO attempt_point (attempt_id, key_point_id) VALUES (?, ?)",
                    [(attempt["id"], key) for key in sorted(set(keys))])
    return Judged(result, "")


@router.get("/attempts/{attempt_id}/images/{image_id}")
def show_answer_picture(request: Request, attempt_id: int, image_id: int):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        attempt, picture = get_row(con, "attempt", attempt_id), get_row(con, "question_image", image_id)
        if picture["question_id"] != attempt["question_id"] or picture["side"] != "answer" or not attempt["submitted_at"]:
            raise HTTPException(404)
        return send_picture(con, config.sources_dir, picture)


# --- One question on its own

@router.post("/questions/{question_id:int}/try")
def try_question(request: Request, question_id: int):
    today = request.app.state.today().isoformat()
    with db.open_db(request.app.state.config.db_path) as con:
        get_row(con, "question", question_id)
        running = con.execute(
            "SELECT id FROM attempt WHERE question_id = ? AND sitting_id IS NULL AND mock_id IS NULL AND result IS NULL AND started_on = ?",
            (question_id, today)).fetchone()
        attempt_id = running["id"] if running else start_attempt(con, request, question_id)
    return RedirectResponse(f"/attempts/{attempt_id}", 303)


def get_own(con: sqlite3.Connection, attempt_id: int) -> sqlite3.Row:
    """An attempt that is not part of a sitting or a mock."""
    attempt = get_row(con, "attempt", attempt_id)
    if attempt["sitting_id"] is not None or attempt["mock_id"] is not None:
        raise HTTPException(409)
    return attempt


def attempt_page(request: Request, attempt_id: int, status: int = 200, problem: str = "", typed=None):
    config, now = request.app.state.config, request.app.state.now()
    with db.open_db(config.db_path) as con:
        attempt = get_row(con, "attempt", attempt_id)
        if attempt["sitting_id"] is not None and attempt["result"] is None:
            return RedirectResponse(f"/sittings/{attempt['sitting_id']}", 303)
        if attempt["mock_id"] is not None and attempt["result"] is None:
            return RedirectResponse(f"/mocks/{attempt['mock_id']}", 303)
        shown = show_parts(con, config.sources_dir, attempt)
        unit, course = get_unit(con, shown["question"]["unit_id"])
        topic = con.execute("SELECT * FROM topic WHERE id = ?", (shown["question"]["topic_id"],)).fetchone()
    elapsed = (now - datetime.fromisoformat(attempt["started_at"])).total_seconds()
    return page(request, "attempt.html", status, unit=unit, course=course, topic=topic, problem=problem,
                typed=typed or {}, minutes=min(LONGEST, max(1, round(elapsed / 60))), **shown)


@router.get("/attempts/{attempt_id:int}")
def show_attempt(request: Request, attempt_id: int):
    return attempt_page(request, attempt_id)


@router.post("/attempts/{attempt_id:int}/submit")
def submit(request: Request, attempt_id: int, written: Annotated[str, Form()] = ""):
    """From now on the answer is open, and what you wrote stays as it is."""
    with db.open_db(request.app.state.config.db_path) as con:
        get_own(con, attempt_id)
        con.execute("UPDATE attempt SET submitted_at = ?, written = ? WHERE id = ? AND submitted_at IS NULL",
                    (request.app.state.now().isoformat(timespec="seconds"), written.strip(), attempt_id))
    return RedirectResponse(f"/attempts/{attempt_id}", 303)


@router.post("/attempts/{attempt_id:int}/finish")
def finish(request: Request, attempt_id: int, minutes: Annotated[int, Form(ge=0, le=LONGEST)],
           said: Said = None, reason: Reason = None, key: Keys = [], wish: Wish = None):
    from .sitting import save_check  # a sitting uses this file too

    problem, check_id = "", None
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        attempt = get_own(con, attempt_id)
        if attempt["result"] is None:
            result, problem = judge(con, attempt, said, key, reason)
            if result:
                topic_id = get_row(con, "question", attempt["question_id"])["topic_id"]
                if topic_id:
                    check_id = save_check(con, request.app.state.today(), topic_id, plan.rate_question(result, wish),
                                          minutes, f"attempt-{attempt_id}")
                con.execute("UPDATE attempt SET minutes = ?, check_id = ? WHERE id = ?", (minutes, check_id, attempt_id))
        else:
            check_id = attempt["check_id"]  # a second tap
    if problem:
        return attempt_page(request, attempt_id, 400, problem,
                            {"said": said, "reason": reason, "key": key, "wish": wish, "minutes": minutes})
    return RedirectResponse(f"/?saved={check_id}" if check_id else f"/attempts/{attempt_id}", 303)


@router.post("/attempts/{attempt_id:int}/stop")
def stop(request: Request, attempt_id: int):
    """Leave without a result. Nothing is counted."""
    with db.open_db(request.app.state.config.db_path) as con:
        attempt = get_own(con, attempt_id)
        if attempt["result"] is not None:
            raise HTTPException(409)
        unit = get_row(con, "question", attempt["question_id"])["unit_id"]
        con.execute("DELETE FROM attempt WHERE id = ?", (attempt_id,))
    return RedirectResponse(f"/units/{unit}/questions", 303)
