"""The question bank: a unit's questions, adding, editing and importing them.

No page here shows an answer next to a question you could still try, except the
edit page and the import preview, where you are working on the answer itself.
"""

import sqlite3
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from markupsafe import Markup

from .. import db, library, questions
from ..questions import Question
from ..render import page
from .notes import same_text
from .units import STATUSES, folder_of, get_row, get_topics, get_unit

router = APIRouter()

Text = Annotated[str, Form()]


# --- Reading

def topics_by_unit(con: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Unit id -> the titles and ids of its topics in lowercase -> topic id."""
    units: dict[str, dict[str, str]] = {u["id"]: {} for u in con.execute("SELECT id FROM unit")}
    for topic in con.execute("SELECT * FROM topic"):
        units[topic["unit_id"]] |= {topic["title"].lower(): topic["id"], topic["id"].lower(): topic["id"]}
    return units


def get_key_points(con: sqlite3.Connection, question_id: int) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM key_point WHERE question_id = ? ORDER BY position", (question_id,)).fetchall()


def get_pictures(con: sqlite3.Connection, question_id: int, side: str) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM question_image WHERE question_id = ? AND side = ? ORDER BY position",
                       (question_id, side)).fetchall()


def picture_file(con: sqlite3.Connection, sources: Path, picture: sqlite3.Row) -> Path | None:
    question = get_row(con, "question", picture["question_id"])
    folder = folder_of(*get_unit(con, question["unit_id"]))
    return library.find(sources, f"{folder}/{picture['file']}") if folder else None


def draw(con: sqlite3.Connection, sources: Path, question: sqlite3.Row, side: str, prefix: str) -> Markup:
    """The question or the answer as HTML. `prefix` is where its pictures are served."""
    pictures = get_pictures(con, question["id"], side)

    def address(number: int) -> str | None:
        picture = pictures[number] if number < len(pictures) else None
        return f"{prefix}/{picture['id']}" if picture and picture_file(con, sources, picture) else None

    text = question["body"] if side == "question" else question["answer"] or ""
    return Markup(questions.to_html(text, address))  # holds only safe HTML


def draw_question(con: sqlite3.Connection, sources: Path, question: sqlite3.Row) -> Markup:
    return draw(con, sources, question, "question", "/questions/images")


def send_picture(con: sqlite3.Connection, sources: Path, picture: sqlite3.Row) -> FileResponse:
    file = picture_file(con, sources, picture)
    kind, inline = library.how_to_serve(picture["file"])
    if file is None or not inline:
        raise HTTPException(404)
    return FileResponse(file, media_type=kind)


@router.get("/questions/images/{image_id}")
def show_picture(request: Request, image_id: int):
    """Pictures of the question only. Those of the answer are under the attempt."""
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        picture = get_row(con, "question_image", image_id)
        if picture["side"] != "question":
            raise HTTPException(404)
        return send_picture(con, config.sources_dir, picture)


LIST = """
    SELECT question.*, topic.title AS topic, (answer IS NOT NULL) AS answered,
        (SELECT count(*) FROM key_point WHERE question_id = question.id) AS key_points,
        (SELECT result FROM attempt WHERE question_id = question.id AND result IS NOT NULL
            ORDER BY started_at DESC, id DESC LIMIT 1) AS last_result
    FROM question LEFT JOIN topic ON topic.id = question.topic_id
"""


@router.get("/units/{unit_id}/questions")
def show_questions(request: Request, unit_id: str):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        rows = con.execute(LIST + " WHERE question.unit_id = ? ORDER BY topic.position, question.id",
                           (unit_id,)).fetchall()
        drawn = {q["id"]: draw_question(con, config.sources_dir, q) for q in rows}
    return page(request, "questions.html", unit=unit, course=course, drawn=drawn,
                questions=[q for q in rows if q["wrong_reason"] is None],
                wrong=[q for q in rows if q["wrong_reason"] is not None])


# --- Saving

def missing_pictures(con: sqlite3.Connection, sources: Path, question: Question) -> list[str]:
    folder = folder_of(*get_unit(con, question.unit_id))
    return [f"{p.file} is not in sources-private/{folder}/" if folder else f"{p.file} has no folder: the course has no code"
            for p in question.pictures if folder is None or library.find(sources, f"{folder}/{p.file}") is None]


def split_new(con: sqlite3.Connection, sources: Path,
              found: list[Question]) -> tuple[list[Question], list[tuple[Question, str]], int]:
    """Questions to save, those whose picture is missing, and how many are there already."""
    seen: dict[str, set[str]] = {}
    new, lacking, known = [], [], 0
    for question in found:
        if question.unit_id not in seen:
            seen[question.unit_id] = {same_text(q["body"]) for q in con.execute(
                "SELECT body FROM question WHERE unit_id = ?", (question.unit_id,))}
        if same_text(question.body) in seen[question.unit_id]:
            known += 1
        elif gone := missing_pictures(con, sources, question):
            lacking.append((question, "; ".join(gone)))
        else:
            seen[question.unit_id].add(same_text(question.body))
            new.append(question)
    return new, lacking, known


COLUMNS = ("unit_id", "topic_id", "type", "marks", "exam", "year", "source", "file", "page", "body", "answer")


def save_question(con: sqlite3.Connection, question: Question, question_id: int | None = None) -> int:
    values = {name: getattr(question, name) for name in COLUMNS}
    if question_id is None:
        question_id = con.execute(
            f"INSERT INTO question ({', '.join(values)}) VALUES ({', '.join(':' + v for v in values)})",
            values).lastrowid
    else:
        con.execute(f"UPDATE question SET {', '.join(f'{v} = :{v}' for v in values)} WHERE id = :id",
                    {**values, "id": question_id})
    save_key_points(con, question_id, question.key_points)
    con.execute("DELETE FROM question_image WHERE question_id = ?", (question_id,))
    for side in ("question", "answer"):
        con.executemany(
            "INSERT INTO question_image (question_id, side, position, file, description) VALUES (?, ?, ?, ?, ?)",
            [(question_id, side, n, p.file, p.description)
             for n, p in enumerate((p for p in question.pictures if p.side == side), 1)])
    return question_id


def save_key_points(con: sqlite3.Connection, question_id: int, points: tuple[str, ...]) -> None:
    """Points that stay the same keep their id, so past attempts still know them."""
    old = {p["body"]: p["id"] for p in get_key_points(con, question_id)}
    for body, point_id in old.items():
        if body not in points:
            con.execute("DELETE FROM key_point WHERE id = ?", (point_id,))
    for position, body in enumerate(dict.fromkeys(points), 1):
        if body in old:
            con.execute("UPDATE key_point SET position = ? WHERE id = ?", (position, old[body]))
        else:
            con.execute("INSERT INTO key_point (question_id, position, body) VALUES (?, ?, ?)",
                        (question_id, position, body))


# --- One question

def typed_of(question: sqlite3.Row, points: list[sqlite3.Row]) -> dict:
    return {**{k: "" if question[k] is None else question[k] for k in question.keys()},
            "topic": question["topic_id"] or "", "key_points": "\n".join(p["body"] for p in points)}


def question_page(request: Request, unit_id: str, question_id: int | None, status: int = 200, problems=(), typed=None):
    with db.open_db(request.app.state.config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        topics = get_topics(con, unit_id)
        if typed is None:
            typed = typed_of(get_row(con, "question", question_id), get_key_points(con, question_id)) if question_id else {}
    return page(request, "question.html", status, unit=unit, course=course, topics=topics, question_id=question_id,
                types=questions.TYPES, statuses=STATUSES, problems=problems, typed=typed, folder=folder_of(unit, course))


async def read_form(request: Request) -> dict[str, str]:
    return {key: str(value).replace("\r\n", "\n") for key, value in (await request.form()).items()}


def check_form(con: sqlite3.Connection, sources: Path, unit_id: str, typed: dict) -> tuple[Question | None, list[str]]:
    topics = {unit_id: {t["id"].lower(): t["id"] for t in get_topics(con, unit_id)}}
    question, problems = questions.make(
        {**typed, "unit": unit_id}, typed.get("body", ""), typed.get("answer", ""),
        typed.get("key_points", "").split("\n"), topics)
    if question:
        problems = missing_pictures(con, sources, question)
    if typed.get("status", STATUSES[0]) not in STATUSES:
        problems = [*problems, "choose a status"]
    return question, problems


@router.get("/units/{unit_id}/questions/new")
def new_question(request: Request, unit_id: str):
    return question_page(request, unit_id, None)


@router.post("/units/{unit_id}/questions/new")
async def add_question(request: Request, unit_id: str):
    return save_form(request, unit_id, None, await read_form(request))


@router.get("/questions/{question_id:int}")
def show_question(request: Request, question_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        unit_id = get_row(con, "question", question_id)["unit_id"]
    return question_page(request, unit_id, question_id)


@router.post("/questions/{question_id:int}")
async def change_question(request: Request, question_id: int):
    typed = await read_form(request)
    with db.open_db(request.app.state.config.db_path) as con:
        unit_id = get_row(con, "question", question_id)["unit_id"]
    return save_form(request, unit_id, question_id, typed)


def save_form(request: Request, unit_id: str, question_id: int | None, typed: dict):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        get_unit(con, unit_id)
        question, problems = check_form(con, config.sources_dir, unit_id, typed)
        if not problems and question_id is None and not split_new(con, config.sources_dir, [question])[0]:
            problems = ["this question is there already"]
        if not problems:
            question_id = save_question(con, question, question_id)
            con.execute("UPDATE question SET status = ?, wrong_reason = ? WHERE id = ?",
                        (typed.get("status", STATUSES[0]), typed.get("wrong_reason", "").strip() or None, question_id))
    if problems:
        return question_page(request, unit_id, question_id, 400, problems, typed)
    return RedirectResponse(f"/units/{unit_id}/questions#question-{question_id}", 303)


@router.post("/questions/{question_id:int}/delete")
def delete_question(request: Request, question_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        question = get_row(con, "question", question_id)
        con.execute("DELETE FROM question WHERE id = ?", (question_id,))
    return RedirectResponse(f"/units/{question['unit_id']}/questions", 303)


# --- Importing

def import_page(request: Request, status: int = 200, text: str = "", problems=(), saved: int = 0):
    return page(request, "questions_import.html", status, text=text, problems=problems, saved=saved,
                types=questions.TYPES)


@router.get("/questions/import")
def show_import(request: Request, saved: int = 0):
    return import_page(request, saved=saved)


@router.post("/questions/import/preview")
def preview_import(request: Request, text: Text = ""):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        bank = questions.read_bank(text, topics_by_unit(con))
        if not bank.problems:
            new, lacking, known = split_new(con, config.sources_dir, bank.questions)
            places = {u: get_unit(con, u) for u in {q.unit_id for q in bank.questions}}
            titles = {t["id"]: t["title"] for t in con.execute("SELECT id, title FROM topic")}
    if bank.problems:
        return import_page(request, 400, text, bank.problems)
    return page(request, "questions_preview.html", text=text, new=new, lacking=lacking, known=known,
                places=places, titles=titles, bad=[f for q in new for f in questions.formula_problems(q)])


@router.post("/questions/import")
def save_import(request: Request, text: Text = ""):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        bank = questions.read_bank(text, topics_by_unit(con))
        if not bank.problems:
            new, _, _ = split_new(con, config.sources_dir, bank.questions)
            for question in new:
                save_question(con, question)
    if bank.problems:
        return import_page(request, 400, text, bank.problems)
    return RedirectResponse(f"/questions/import?saved={len(new)}", 303)
