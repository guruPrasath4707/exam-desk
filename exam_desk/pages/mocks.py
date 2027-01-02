"""Timed mocks from your own questions, in a pattern you copied from a real paper.

The server keeps the times. A mock rates topics, but never touches your marks.
"""

import re
import sqlite3
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, marks, mock
from ..render import page
from .attempts import REASONS, show_parts, start_attempt
from .courses import get_course, get_units
from .sheets import get_windows, read_sheet
from .sitting import save_check
from .units import get_row

router = APIRouter()

Text = Annotated[str, Form()]
Texts = Annotated[list[str], Form()]
ROWS = 6  # lines for parts on the pattern form
MOST_MINUTES = 600

# Multiple choice stays out of mocks: see CLAUDE.md, "Do not build".
BANK = """
    SELECT question.*, topic.title AS topic FROM question
    LEFT JOIN topic ON topic.id = question.topic_id
    LEFT JOIN attempt AS last ON last.id = (
        SELECT id FROM attempt WHERE question_id = question.id AND result IS NOT NULL
        ORDER BY started_at DESC, id DESC LIMIT 1)
    WHERE question.unit_id IN ({units}) AND wrong_reason IS NULL AND question.type IS NOT 'mcq'
    ORDER BY CASE WHEN last.id IS NULL THEN 0 WHEN last.result = 'failed' THEN 1 ELSE 2 END,
        last.started_at, question.id
"""


# --- Patterns

def get_parts(con: sqlite3.Connection, pattern_id: int) -> list[mock.Part]:
    return [mock.Part(p["name"], p["asked"], p["counted"], p["marks"]) for p in con.execute(
        "SELECT * FROM pattern_part WHERE pattern_id = ? ORDER BY position", (pattern_id,))]


def running_mock(con: sqlite3.Connection) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM mock WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1").fetchone()


def mocks_page(request: Request, status: int = 200, problem: str = "", typed=None):
    with db.open_db(request.app.state.config.db_path) as con:
        patterns = [(p, parts, mock.maximum(parts)) for p in con.execute("SELECT * FROM pattern ORDER BY name").fetchall()
                    if (parts := get_parts(con, p["id"]))]
        courses = con.execute("SELECT course.* FROM course JOIN semester ON semester.id = semester_id"
                              " WHERE status = 'current' AND EXISTS (SELECT 1 FROM unit WHERE course_id = course.id)"
                              " ORDER BY semester.number DESC, position").fetchall()
        past = [(m, get_course(con, m["course_id"]), mock.score(get_marked(con, m["id"]))) for m in con.execute(
            "SELECT * FROM mock ORDER BY id DESC").fetchall()]
    return page(request, "mocks.html", status, patterns=patterns, courses=courses, past=past, problem=problem,
                typed=typed or {}, rows=range(ROWS))


@router.get("/mocks")
def show_mocks(request: Request):
    return mocks_page(request)


def whole(text: str, low: int, high: int, what: str) -> int:
    text = text.strip()
    if not (text.isascii() and text.isdigit() and low <= int(text) <= high):
        raise ValueError(f"{what} must be a whole number from {low} to {high}.")
    return int(text)


@router.post("/mocks/patterns")
def add_pattern(request: Request, name: Text = "", minutes: Text = "", source: Text = "", part: Texts = [],
                asked: Texts = [], counted: Texts = [], each: Texts = []):
    typed = {"name": name, "minutes": minutes, "source": source, "part": part, "asked": asked,
             "counted": counted, "each": each}
    try:
        if len({len(part), len(asked), len(counted), len(each)}) != 1:
            raise HTTPException(422)
        if not name.strip():
            raise ValueError("Give the pattern a name, like FT-I.")
        if not source.strip():
            raise ValueError("Which real paper is it from? Without one the pattern would be a guess.")
        time = whole(minutes, 5, 300, "The minutes")
        parts = []
        for title, a, c, m in zip(part, asked, counted, each):
            if not any(x.strip() for x in (title, a, c, m)):
                continue
            title = title.strip() or f"Part {len(parts) + 1}"
            count = whole(a, 1, 60, f"{title}: the questions")
            parts.append(mock.Part(title, count, whole(c, 1, count, f"{title}: the questions to answer") if c.strip() else count,
                                   whole(m, 1, 100, f"{title}: the marks")))
        if not parts:
            raise ValueError("Fill in at least one part.")
        if len({p.name for p in parts}) < len(parts):
            raise ValueError("Each part needs its own name.")
    except ValueError as error:
        return mocks_page(request, 400, str(error), typed)
    with db.open_db(request.app.state.config.db_path) as con:
        pattern_id = con.execute("INSERT INTO pattern (name, minutes, source) VALUES (?, ?, ?)",
                                 (name.strip(), time, source.strip())).lastrowid
        con.executemany("INSERT INTO pattern_part (pattern_id, position, name, asked, counted, marks)"
                        " VALUES (?, ?, ?, ?, ?, ?)", [(pattern_id, n, *p) for n, p in enumerate(parts, 1)])
    return RedirectResponse("/mocks", 303)


@router.post("/mocks/patterns/{pattern_id}/delete")
def delete_pattern(request: Request, pattern_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        get_row(con, "pattern", pattern_id)
        con.execute("DELETE FROM pattern WHERE id = ?", (pattern_id,))
    return RedirectResponse("/mocks", 303)


# --- Starting

def get_bank(con: sqlite3.Connection, units: list[str]) -> list[mock.Candidate]:
    rows = con.execute(BANK.format(units=", ".join("?" * len(units))), units)
    return [mock.Candidate(q["id"], q["marks"], q["topic"]) for q in rows]


def setup_page(request: Request, pattern_id: int, course_id: str, units: list[str] | None, status: int = 200):
    """What the mock would hold, and what is missing for it."""
    with db.open_db(request.app.state.config.db_path) as con:
        pattern, course = get_row(con, "pattern", pattern_id), get_course(con, course_id)
        parts, all_units = get_parts(con, pattern_id), get_units(con, course_id)
        if units is None:  # as the next test covers it, if that is set
            sheet = read_sheet(con, course_id, get_windows(con, course["semester_id"]))
            today = request.app.state.today()
            coming = [t for t in sheet.plan.tests if not t.done and t.covers and (t.last is None or t.last >= today)]
            units = sorted(min(coming, key=lambda t: t.day).covers) if coming else [u["id"] for u in all_units if u["started"]]
        units = [u["id"] for u in all_units if u["id"] in units]
        _, lacking = mock.build(parts, get_bank(con, units))
        choice = con.execute("SELECT count(*) FROM question WHERE type = 'mcq' AND wrong_reason IS NULL AND unit_id IN"
                             f" ({', '.join('?' * len(units))})", units).fetchone()[0]
    return page(request, "mock_new.html", status, pattern=pattern, course=course, parts=parts, units=all_units,
                ticked=units, lacking=lacking, maximum=mock.maximum(parts), choice=choice)


@router.get("/mocks/new")
def new_mock(request: Request, pattern: int, course: str, unit: str = ""):
    return setup_page(request, pattern, course, unit.split(",") if unit else None)


@router.post("/mocks/check")
def check_units(pattern: Annotated[int, Form()], course: Text, units: Texts = []):
    """Look again with other units, without starting."""
    if not re.fullmatch(r"[\w-]+", course) or not all(re.fullmatch(r"[\w-]+", u) for u in units):
        raise HTTPException(404)
    return RedirectResponse(f"/mocks/new?pattern={pattern}&course={course}&unit={','.join(units) or '-'}", 303)


@router.post("/mocks/start")
def start(request: Request, pattern: Annotated[int, Form()], course: Text, units: Texts = [],
          form_id: Annotated[str, Form(min_length=8, max_length=64, pattern="^[A-Za-z0-9_-]+$")] = ...):
    state = request.app.state
    now = state.now()
    with db.open_db(state.config.db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        same = con.execute("SELECT id FROM mock WHERE form_id = ?", (form_id,)).fetchone()
        if same:
            return RedirectResponse(f"/mocks/{same['id']}", 303)  # a second tap
        row, course_row = get_row(con, "pattern", pattern), get_course(con, course)
        parts = get_parts(con, pattern)
        own = {u["id"] for u in get_units(con, course)}
        if not set(units) <= own:
            raise HTTPException(409)
        chosen, lacking = mock.build(parts, get_bank(con, units))
        if not lacking:
            aim = read_sheet(con, course, get_windows(con, course_row["semester_id"])).aim
            maximum = mock.maximum(parts)
            mock_id = con.execute(
                "INSERT INTO mock (course_id, name, source, maximum, target, started_on, started_at, ends_at, form_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (course, row["name"], row["source"], maximum,
                 marks.target(aim.share, Fraction(maximum)) if aim else None, state.today().isoformat(),
                 now.isoformat(timespec="seconds"), (now + timedelta(minutes=row["minutes"])).isoformat(timespec="seconds"),
                 form_id)).lastrowid
            for position, (part, question) in enumerate(chosen, 1):
                attempt_id = start_attempt(con, request, question.id)
                con.execute("UPDATE attempt SET mock_id = ? WHERE id = ?", (mock_id, attempt_id))
                con.execute("INSERT INTO mock_question (mock_id, question_id, attempt_id, position, part, counted, marks, topic)"
                            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (mock_id, question.id, attempt_id, position, part.name, part.counted, part.marks, question.topic))
    if lacking:
        return setup_page(request, pattern, course, units, 400)
    return RedirectResponse(f"/mocks/{mock_id}", 303)


# --- Sitting and marking

def get_marked(con: sqlite3.Connection, mock_id: int) -> list[mock.Marked]:
    return [mock.Marked(q["part"], q["counted"], q["marks"], q["topic"],
                        None if q["score"] is None else marks.read_number(q["score"]), q["reason"])
            for q in con.execute("SELECT * FROM mock_question WHERE mock_id = ? ORDER BY position", (mock_id,))]


def mock_page(request: Request, mock_id: int, status: int = 200, problems=(), typed=None):
    config, now = request.app.state.config, request.app.state.now()
    with db.open_db(config.db_path) as con:
        row = get_row(con, "mock", mock_id)
        course, marked = get_course(con, row["course_id"]), get_marked(con, mock_id)
        rows = con.execute("SELECT * FROM mock_question WHERE mock_id = ? ORDER BY position", (mock_id,)).fetchall()
        items = []
        if row["marked_at"] is None:
            for q in rows:
                attempt = con.execute("SELECT * FROM attempt WHERE id = ?", (q["attempt_id"],)).fetchone()
                # show_parts leaves the answer out until the mock is handed in
                items.append({"row": q, **(show_parts(con, config.sources_dir, attempt) if attempt else {"attempt": None})})
    ends = datetime.fromisoformat(row["ends_at"])
    started = datetime.fromisoformat(row["started_at"])
    left = max(0, int((ends - now).total_seconds()))
    context = {"mock": row, "course": course, "items": items, "ends": ends, "left": left, "over": left == 0,
               "length": int((ends - started).total_seconds()), "reasons": {**REASONS, mock.NOT_ANSWERED: "Not answered"}}
    if row["marked_at"]:
        return page(request, "mock_result.html", status, rows=rows, score=mock.score(marked),
                    lost=mock.lost_by_reason(marked), topics=mock.by_topic(marked), **context)
    return page(request, "mock.html", status, problems=problems, typed=typed or {}, **context)


@router.get("/mocks/{mock_id:int}")
def show_mock(request: Request, mock_id: int):
    return mock_page(request, mock_id)


@router.post("/mocks/{mock_id:int}/hand-in")
def hand_in(request: Request, mock_id: int):
    now = request.app.state.now().isoformat(timespec="seconds")
    with db.open_db(request.app.state.config.db_path) as con:
        get_row(con, "mock", mock_id)
        con.execute("UPDATE mock SET ended_at = ? WHERE id = ? AND ended_at IS NULL", (now, mock_id))
        con.execute("UPDATE attempt SET submitted_at = ? WHERE mock_id = ? AND submitted_at IS NULL", (now, mock_id))
    return RedirectResponse(f"/mocks/{mock_id}", 303)


@router.post("/mocks/{mock_id:int}/stop")
def stop(request: Request, mock_id: int):
    """Give it up before marking. Nothing is counted."""
    with db.open_db(request.app.state.config.db_path) as con:
        if get_row(con, "mock", mock_id)["marked_at"]:
            raise HTTPException(409)
        con.execute("DELETE FROM mock WHERE id = ?", (mock_id,))
    return RedirectResponse("/mocks", 303)


@router.post("/mocks/{mock_id:int}/mark")
async def save_marks(request: Request, mock_id: int):
    form = await request.form()  # every question has its own fields
    return mark_all(request, mock_id, {k: str(v).strip() for k, v in form.items()})


def mark_all(request: Request, mock_id: int, typed: dict[str, str]):
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        row = get_row(con, "mock", mock_id)
        if row["marked_at"]:
            return RedirectResponse(f"/mocks/{mock_id}", 303)
        if row["ended_at"] is None:
            raise HTTPException(409)
        rows = con.execute("SELECT * FROM mock_question WHERE mock_id = ? ORDER BY position", (mock_id,)).fetchall()
        marked, problems = [], []
        for q in rows:
            text, reason = typed.get(f"score-{q['id']}", ""), typed.get(f"reason-{q['id']}", "")
            try:
                got = marks.read_number(text) if text else None
            except ValueError as error:
                problems.append(f"Question {q['position']} {error}.")
                got = None
            if reason and reason not in REASONS:
                raise HTTPException(422)
            marked.append(mock.Marked(q["part"], q["counted"], q["marks"], q["topic"], got, reason or None))
        problems += mock.problems(marked)
        if not problems:
            save_results(con, request, row, rows, marked, typed)
    if problems:
        return mock_page(request, mock_id, 400, problems, typed)
    return RedirectResponse(f"/mocks/{mock_id}", 303)


def save_results(con: sqlite3.Connection, request: Request, row: sqlite3.Row, rows, marked, typed) -> None:
    """Each answered question gets its result, and each topic one rating with its share of the time."""
    state = request.app.state
    started, ended = (datetime.fromisoformat(row[k]) for k in ("started_at", "ended_at"))
    ended = min(ended, datetime.fromisoformat(row["ends_at"]))  # forgotten to hand in is not studying
    minutes = min(MOST_MINUTES, max(1, round((ended - started).total_seconds() / 60)))
    total = sum(m.marks for m in marked if m.score is not None) or 1
    topics: dict[str, list] = {}
    for q, m in zip(rows, marked):
        con.execute("UPDATE mock_question SET score = ?, reason = ? WHERE id = ?",
                    (typed.get(f"score-{q['id']}") or None, None if m.score in (None, m.marks) else m.reason, q["id"]))
        if m.score is None or q["attempt_id"] is None:
            continue
        con.execute("UPDATE attempt SET result = ?, reason = ?, minutes = ? WHERE id = ?",
                    (mock.result(m.score, m.marks), None if m.score == m.marks else m.reason,
                     round(minutes * m.marks / total), q["attempt_id"]))
        question = con.execute("SELECT topic_id FROM question WHERE id = ?", (q["question_id"],)).fetchone()
        if question and question["topic_id"]:
            topics.setdefault(question["topic_id"], []).append((q["attempt_id"], m))
    for topic_id, found in topics.items():
        got, possible = sum(m.score for _, m in found), sum(m.marks for _, m in found)
        check_id = save_check(con, state.today(), topic_id, mock.rate(Fraction(got), possible),
                              round(minutes * possible / total), f"mock-{row['id']}-{topic_id}")
        con.executemany("UPDATE attempt SET check_id = ? WHERE id = ?", [(check_id, a) for a, _ in found])
    con.execute("UPDATE mock SET marked_at = ? WHERE id = ?",
                (state.now().isoformat(timespec="seconds"), row["id"]))
