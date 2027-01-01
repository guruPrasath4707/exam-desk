"""A unit's summary and formula sheet: reading, checking and importing them."""

import sqlite3
from pathlib import PurePosixPath
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, library, notes
from ..render import page
from .units import (STATUSES, check_topic, folder_of, get_materials, get_row, get_topics, get_unit,
                    look_in_folder)

router = APIRouter()

Text = Annotated[str, Form()]

POINTS = """
    SELECT note_point.*, topic.title AS topic FROM note_point
    LEFT JOIN topic ON topic.id = note_point.topic_id
    WHERE note_point.unit_id = ? ORDER BY topic.position, note_point.position
"""


def files_by_name(con: sqlite3.Connection, request: Request, unit, course) -> dict[str, int | None]:
    """Names of the files a point can cite. The value is the listed file's id, if listed."""
    sources = request.app.state.config.sources_dir
    new, _ = look_in_folder(con, sources, unit, course)
    names = {PurePosixPath(path).name: None for path in new}
    for m in get_materials(con, sources, unit["id"]):
        if m["kind"] == "file" and m["found"]:
            names[PurePosixPath(m["path"]).name] = m["id"]
    return names


# --- Reading and checking

@router.get("/units/{unit_id}/notes")
def show_notes(request: Request, unit_id: str, show: str = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        points = con.execute(POINTS, (unit_id,)).fetchall()
        files = files_by_name(con, request, unit, course)
    good = [p for p in points if p["wrong_reason"] is None]
    checked = [p for p in good if p["status"] != "unchecked"]
    return page(
        request, "notes.html", unit=unit, course=course, files=files, only_checked=show == "checked",
        points=checked if show == "checked" else good, total=len(good), checked=len(checked),
        wrong=[p for p in points if p["wrong_reason"] is not None])


@router.post("/points/{point_id}/check")
def check_point(request: Request, point_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        point = get_row(con, "note_point", point_id)
        con.execute("UPDATE note_point SET status = 'checked by me' WHERE id = ? AND status = 'unchecked'",
                    (point_id,))
    return RedirectResponse(f"/units/{point['unit_id']}/notes#point-{point_id}", 303)


def point_page(request: Request, point_id: int, status: int = 200, problem: str = "", typed=None):
    with db.open_db(request.app.state.config.db_path) as con:
        point = get_row(con, "note_point", point_id)
        unit, course = get_unit(con, point["unit_id"])
        topics = get_topics(con, unit["id"])
    return page(request, "point.html", status, point=point, unit=unit, course=course, topics=topics,
                statuses=STATUSES, problem=problem, typed=typed or dict(point))


@router.get("/points/{point_id}")
def show_point(request: Request, point_id: int):
    return point_page(request, point_id)


@router.post("/points/{point_id}")
def save_point(
        request: Request, point_id: int, body: Text = "", file: Text = "",
        source_page: Annotated[str, Form(alias="page")] = "", topic_id: Text = "",
        status: Text = "", wrong_reason: Text = ""):
    typed = {"body": body, "file": file, "page": source_page, "topic_id": topic_id, "status": status,
             "wrong_reason": wrong_reason}
    problem = ""
    with db.open_db(request.app.state.config.db_path) as con:
        point = get_row(con, "note_point", point_id)
        # Read it the same way as an import, so both follow the same rules.
        text = f"# Summary\n{one_block(body)} [{file.strip()} p. {source_page.strip()}]"
        read = notes.read_summary(text, [])
        try:
            if status not in STATUSES:
                raise library.LibraryError("Choose a status.")
            topic = check_topic(con, point["unit_id"], topic_id)
            if read.problems or len(read.points) != 1:
                raise library.LibraryError(
                    "A point needs text, a file name without folders, and a page like 12 or 12-13. "
                    "Pictures cannot be part of it.")
        except library.LibraryError as error:
            problem = str(error)
        else:
            new = read.points[0]
            con.execute(
                "UPDATE note_point SET body = ?, file = ?, page = ?, topic_id = ?, status = ?,"
                " wrong_reason = ? WHERE id = ?",
                (new.body, new.file, new.page, topic, status, wrong_reason.strip() or None, point_id))
    if problem:
        return point_page(request, point_id, 400, problem, typed)
    return RedirectResponse(f"/units/{point['unit_id']}/notes#point-{point_id}", 303)


def one_block(text: str) -> str:
    """Without empty lines, because an empty line ends a point."""
    return "\n".join(line for line in text.replace("\r\n", "\n").split("\n") if line.strip())


@router.post("/points/{point_id}/delete")
def delete_point(request: Request, point_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        point = get_row(con, "note_point", point_id)
        con.execute("DELETE FROM note_point WHERE id = ?", (point_id,))
    return RedirectResponse(f"/units/{point['unit_id']}/notes", 303)


# --- Importing

def same_text(text: str) -> str:
    """Two points are the same if only capitals and spacing differ."""
    return " ".join(text.lower().split())


def read_new(con: sqlite3.Connection, unit_id: str, text: str) -> tuple[notes.Summary, int]:
    """The points and missing items that are not there yet, and how many were left out."""
    topics = [(t["id"], t["title"]) for t in get_topics(con, unit_id)]
    read = notes.read_summary(text, topics)
    seen = {(p["kind"], same_text(p["body"])) for p in con.execute(
        "SELECT kind, body FROM note_point WHERE unit_id = ?", (unit_id,))}
    items = {same_text(m["body"]) for m in con.execute(
        "SELECT body FROM missing_item WHERE unit_id = ?", (unit_id,))}
    points, missing, skipped = [], [], 0
    for point in read.points:
        key = (point.kind, same_text(point.body))
        if key in seen:
            skipped += 1
        else:
            seen.add(key)
            points.append(point)
    for item in read.missing:
        if same_text(item) in items:
            skipped += 1
        else:
            items.add(same_text(item))
            missing.append(item)
    return notes.Summary(points, missing, read.problems), skipped


def add_points(con: sqlite3.Connection, unit_id: str, read: notes.Summary) -> None:
    last = con.execute("SELECT coalesce(max(position), 0) FROM note_point WHERE unit_id = ?",
                       (unit_id,)).fetchone()[0]
    con.executemany(
        "INSERT INTO note_point (unit_id, topic_id, kind, position, body, file, page)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(unit_id, p.topic_id, p.kind, n, p.body, p.file, p.page)
         for n, p in enumerate(read.points, last + 1)])
    con.executemany("INSERT INTO missing_item (unit_id, body) VALUES (?, ?)",
                    [(unit_id, item) for item in read.missing])


def import_page(request: Request, unit_id: str, status: int = 200, text: str = "", problems=()):
    with db.open_db(request.app.state.config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        _, texts = look_in_folder(con, request.app.state.config.sources_dir, unit, course)
        topics = get_topics(con, unit_id)
    return page(request, "import.html", status, unit=unit, course=course, topics=topics, text=text,
                texts=[(path, PurePosixPath(path).name) for path in texts],
                folder=folder_of(unit, course), problems=problems)


@router.get("/units/{unit_id}/import")
def show_import(request: Request, unit_id: str):
    return import_page(request, unit_id)


@router.post("/units/{unit_id}/import/preview")
def preview_import(request: Request, unit_id: str, text: Text = "", file: Text = ""):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        if file:
            _, texts = look_in_folder(con, config.sources_dir, unit, course)
            if file not in texts:
                raise HTTPException(409)
            try:
                text = (config.sources_dir / file).read_text(encoding="utf8")
            except (OSError, UnicodeDecodeError):
                return import_page(request, unit_id, 400, problems=[f"{file} is not a readable text file."])
        read, skipped = read_new(con, unit_id, text)
        titles = {t["id"]: t["title"] for t in get_topics(con, unit_id)}
        files = files_by_name(con, request, unit, course)
    if read.problems:
        return import_page(request, unit_id, 400, text, read.problems)
    bad = [(p, notes.formula_problems(p.body)) for p in read.points]
    return page(
        request, "import_preview.html", unit=unit, course=course, text=text, read=read,
        skipped=skipped, titles=titles, bad_formulas=[f for _, found in bad for f in found],
        unknown_files=sorted({p.file for p in read.points if p.file not in files}))


@router.post("/units/{unit_id}/import")
def save_import(request: Request, unit_id: str, text: Text = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        get_unit(con, unit_id)
        read, _ = read_new(con, unit_id, text)
        if not read.problems:
            add_points(con, unit_id, read)
    if read.problems:
        return import_page(request, unit_id, 400, text, read.problems)
    return RedirectResponse(f"/units/{unit_id}/notes", 303)
