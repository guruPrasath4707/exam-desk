"""One unit: its topics, files, links and what is still missing."""

import sqlite3
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse

from .. import db, library, plan
from ..render import page
from .courses import UNITS, get_course
from .sheets import get_windows, read_sheet

router = APIRouter()

Text = Annotated[str, Form()]
STATUSES = ("unchecked", "checked by me", "confirmed by faculty")


# --- Reading

def get_unit(con: sqlite3.Connection, unit_id: str) -> tuple[sqlite3.Row, sqlite3.Row]:
    unit = con.execute(UNITS + " WHERE unit.id = ?", (unit_id,)).fetchone()
    if unit is None:
        raise HTTPException(404)
    return unit, get_course(con, unit["course_id"])


def get_topics(con: sqlite3.Connection, unit_id: str) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM topic WHERE unit_id = ? ORDER BY position", (unit_id,)).fetchall()


def get_row(con: sqlite3.Connection, table: str, row_id: int) -> sqlite3.Row:
    row = con.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise HTTPException(404)
    return row


def folder_of(unit: sqlite3.Row, course: sqlite3.Row) -> str | None:
    return library.unit_folder(course["code"], unit["number"])


def look_in_folder(con, sources: Path, unit, course) -> tuple[list[str], list[str]]:
    """New files and texts in the unit's folder. Also finds listed files that moved."""
    folder = folder_of(unit, course)
    if folder is None:
        return [], []
    known = {r["path"] for r in con.execute("SELECT path FROM material WHERE path IS NOT NULL")}
    new, texts = library.look(sources, folder, known)
    lost = [m for m in con.execute(
        "SELECT * FROM material WHERE unit_id = ? AND kind = 'file'", (unit["id"],))
        if library.find(sources, m["path"]) is None]
    if lost and new:
        prints = {library.fingerprint(sources / path): path for path in new}
        for m in lost:
            path = prints.pop(m["fingerprint"], None)
            if path:
                con.execute("UPDATE material SET path = ? WHERE id = ?", (path, m["id"]))
                new.remove(path)
    return new, texts


def get_materials(con, sources: Path, unit_id: str) -> list[dict]:
    rows = con.execute(
        "SELECT material.*, topic.title AS topic FROM material"
        " LEFT JOIN topic ON topic.id = material.topic_id"
        " WHERE material.unit_id = ? ORDER BY topic.position, material.title", (unit_id,))
    return [{**m, "found": m["kind"] != "file" or library.find(sources, m["path"]) is not None}
            for m in map(dict, rows)]


def missing_facts(con, unit, topics) -> list[str]:
    """What the app can see is missing, without anyone writing it down."""
    def number(sql: str) -> int:
        return con.execute(sql, (unit["id"],)).fetchone()[0]

    points = "SELECT count(*) FROM note_point WHERE unit_id = ? AND wrong_reason IS NULL"
    facts = []
    if not number(points + " AND kind = 'summary'"):
        facts.append("No summary")
    if not number(points + " AND kind = 'formula'"):
        facts.append("No formula sheet")
    if not unit["materials"]:
        facts.append("No files or links")
    if not unit["questions"]:
        facts.append("No questions")
    if unchecked := number(points + " AND status = 'unchecked'"):
        facts.append(f"{unchecked} note{'' if unchecked == 1 else 's'} not checked")
    covered = number("SELECT count(DISTINCT topic_id) FROM note_point"
                     " WHERE unit_id = ? AND wrong_reason IS NULL")
    if not topics:
        facts.append("No topics")
    elif unit["notes"] and covered < len(topics):
        facts.append(f"{len(topics) - covered} of {len(topics)} topics have no notes")
    return facts


# --- The unit page

def unit_page(request: Request, unit_id: str, status: int = 200, problem: str = ""):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        topics = get_topics(con, unit_id)
        sheet = read_sheet(con, course["id"], get_windows(con, course["semester_id"]))
        states = {t.id: plan.state(t) for t in sheet.plan.topics}
        tested = {t.id for t in sheet.plan.topics if plan.tested(t)}
        new, texts = look_in_folder(con, config.sources_dir, unit, course)
        materials = get_materials(con, config.sources_dir, unit_id)
        facts = missing_facts(con, unit, topics)
        items = con.execute("SELECT * FROM missing_item WHERE unit_id = ? AND done_on IS NULL"
                            " ORDER BY id", (unit_id,)).fetchall()
    return page(
        request, "unit.html", status, unit=unit, course=course, topics=topics, states=states, tested=tested, new=new, texts=texts,
        materials=[m for m in materials if m["wrong_reason"] is None],
        wrong=[m for m in materials if m["wrong_reason"] is not None],
        facts=facts, items=items, problem=problem, sorts=library.SORTS)


@router.get("/units/{unit_id}")
def show_unit(request: Request, unit_id: str):
    return unit_page(request, unit_id)


@router.post("/units/{unit_id}/started")
def switch_started(request: Request, unit_id: str, started: Annotated[Literal["yes", "no"], Form()]):
    with db.open_db(request.app.state.config.db_path) as con:
        changed = con.execute(
            "UPDATE unit SET started = ? WHERE id = ?", (started == "yes", unit_id)).rowcount
    if not changed:
        raise HTTPException(404)
    return RedirectResponse(f"/units/{unit_id}", 303)


@router.post("/units/{unit_id}/missing")
def add_missing(request: Request, unit_id: str, text: Text = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        get_unit(con, unit_id)
        if text.strip():
            con.execute("INSERT INTO missing_item (unit_id, body) VALUES (?, ?)",
                        (unit_id, text.strip()))
    if not text.strip():
        return unit_page(request, unit_id, 400, "Write what is missing.")
    return RedirectResponse(f"/units/{unit_id}#missing", 303)


@router.post("/missing/{item_id}/done")
def settle_missing(request: Request, item_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        item = get_row(con, "missing_item", item_id)
        con.execute("UPDATE missing_item SET done_on = ? WHERE id = ?",
                    (request.app.state.today().isoformat(), item_id))
    return RedirectResponse(f"/units/{item['unit_id']}#missing", 303)


# --- Adding files and links

def check_topic(con, unit_id: str, topic_id: str) -> str | None:
    """The topic id to store. Raises LibraryError if it is not a topic of this unit."""
    if not topic_id:
        return None
    if topic_id not in {t["id"] for t in get_topics(con, unit_id)}:
        raise library.LibraryError("Choose a topic of this unit.")
    return topic_id


def check_details(con, unit_id: str, typed: dict) -> dict:
    """The details every file and link has. Raises LibraryError."""
    details = {name: typed[name].strip() or None for name in ("source", "campus", "faculty", "dated_on")}
    if not details["source"]:
        raise library.LibraryError("Where is it from? Fill in the source.")
    if details["dated_on"]:
        try:
            details["dated_on"] = date.fromisoformat(details["dated_on"]).isoformat()
        except ValueError:
            raise library.LibraryError("The date must look like 2027-01-31.") from None
    return {**details, "topic_id": check_topic(con, unit_id, typed["topic_id"])}


def insert_material(con, **values) -> None:
    con.execute(f"INSERT INTO material ({', '.join(values)}) VALUES ({', '.join(':' + v for v in values)})",
                values)


def insert_file(con, request: Request, unit_id: str, path: str, details: dict) -> None:
    if con.execute("SELECT 1 FROM material WHERE path = ?", (path,)).fetchone():
        return  # listed already
    file = request.app.state.config.sources_dir / path
    insert_material(con, unit_id=unit_id, kind="file", title=Path(path).stem, path=path,
                    fingerprint=library.fingerprint(file),
                    added_on=request.app.state.today().isoformat(), **details)


def add_page(request: Request, unit_id: str, status: int = 200, problem: str = "", typed=None):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        new, _ = look_in_folder(con, config.sources_dir, unit, course)
        topics = get_topics(con, unit_id)
    folder = folder_of(unit, course)
    return page(request, "add.html", status, unit=unit, course=course, topics=topics, folder=folder,
                new=[(path, path.removeprefix(f"{folder}/")) for path in new],
                problem=problem, typed=typed or {})


@router.get("/units/{unit_id}/add")
def show_add(request: Request, unit_id: str):
    return add_page(request, unit_id)


@router.post("/units/{unit_id}/files")
def add_files(
        request: Request, unit_id: str, files: Annotated[list[UploadFile], File()] = [],
        save_as: Text = "", source: Text = "", dated_on: Text = "", campus: Text = "",
        faculty: Text = "", topic_id: Text = ""):
    typed = {"source": source, "dated_on": dated_on, "campus": campus, "faculty": faculty,
             "topic_id": topic_id}
    files = [f for f in files if f.filename]  # an empty field still sends one nameless file
    save_as = save_as.strip()
    added, problems = [], []
    with db.open_db(request.app.state.config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        folder = folder_of(unit, course)
        try:
            if folder is None:
                raise library.LibraryError("This course needs a course code first. Its folder is named after it.")
            if not files:
                raise library.LibraryError("Choose a file first.")
            if save_as and len(files) > 1:
                raise library.LibraryError("Another name works for one file at a time.")
            details = check_details(con, unit_id, typed)
        except library.LibraryError as error:
            problems.append(str(error))
        else:
            for file in files:
                name = save_as or file.filename
                try:
                    path = library.save(request.app.state.config.sources_dir, folder, name, file.file)
                    insert_file(con, request, unit_id, path, details)
                    added.append(name)
                except library.LibraryError as error:
                    problems.append(str(error))
                except OSError as error:
                    problems.append(f"{name} could not be saved: {error.strerror or error}")
    if problems:
        if added:
            problems.append(f"Added: {', '.join(added)}.")
        return add_page(request, unit_id, 400, " ".join(problems), typed)
    return RedirectResponse(f"/units/{unit_id}#files", 303)


@router.post("/units/{unit_id}/found")
def add_found(
        request: Request, unit_id: str, path: Annotated[list[str], Form()] = [], source: Text = "",
        dated_on: Text = "", campus: Text = "", faculty: Text = "", topic_id: Text = ""):
    typed = {"source": source, "dated_on": dated_on, "campus": campus, "faculty": faculty,
             "topic_id": topic_id}
    problem = ""
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        unit, course = get_unit(con, unit_id)
        new, _ = look_in_folder(con, config.sources_dir, unit, course)
        if not set(path) <= set(new):
            raise HTTPException(409)
        try:
            if not path:
                raise library.LibraryError("Tick at least one file.")
            details = check_details(con, unit_id, typed)
            for one in path:
                insert_file(con, request, unit_id, one, details)
        except library.LibraryError as error:
            problem = str(error)
    if problem:
        return add_page(request, unit_id, 400, problem, typed)
    return RedirectResponse(f"/units/{unit_id}#files", 303)


@router.post("/units/{unit_id}/links")
def add_link(
        request: Request, unit_id: str, url: Text = "", title: Text = "", kind: Text = "",
        source: Text = "", dated_on: Text = "", campus: Text = "", faculty: Text = "",
        topic_id: Text = ""):
    typed = {"source": source, "dated_on": dated_on, "campus": campus, "faculty": faculty,
             "topic_id": topic_id, "url": url, "title": title, "kind": kind}
    problem = ""
    with db.open_db(request.app.state.config.db_path) as con:
        get_unit(con, unit_id)
        try:
            if kind not in ("link", "visual"):
                raise library.LibraryError("Choose what kind of link it is.")
            if not title.strip():
                raise library.LibraryError("Give the link a title.")
            insert_material(con, unit_id=unit_id, kind=kind, title=title.strip(),
                            url=library.check_url(url),
                            added_on=request.app.state.today().isoformat(),
                            **check_details(con, unit_id, typed))
        except library.LibraryError as error:
            problem = str(error)
    if problem:
        return add_page(request, unit_id, 400, problem, typed)
    return RedirectResponse(f"/units/{unit_id}#files", 303)


# --- One file or link

def material_page(request: Request, material_id: int, status: int = 200, problem: str = "", typed=None):
    with db.open_db(request.app.state.config.db_path) as con:
        material = get_row(con, "material", material_id)
        unit, course = get_unit(con, material["unit_id"])
        topics = get_topics(con, unit["id"])
    return page(request, "material.html", status, material=material, unit=unit, course=course,
                topics=topics, statuses=STATUSES, sorts=library.SORTS, problem=problem,
                typed=typed or dict(material))


@router.get("/materials/{material_id}")
def show_material(request: Request, material_id: int):
    return material_page(request, material_id)


@router.post("/materials/{material_id}")
def save_material(
        request: Request, material_id: int, title: Text = "", status: Text = "",
        wrong_reason: Text = "", source: Text = "", dated_on: Text = "", campus: Text = "",
        faculty: Text = "", topic_id: Text = "", sort: Text = ""):
    typed = {"sort": sort, "title": title, "sort": sort or None, "status": status, "wrong_reason": wrong_reason, "source": source,
             "dated_on": dated_on, "campus": campus, "faculty": faculty, "topic_id": topic_id}
    problem = ""
    with db.open_db(request.app.state.config.db_path) as con:
        material = get_row(con, "material", material_id)
        try:
            if not title.strip():
                raise library.LibraryError("It needs a title.")
            if status not in STATUSES:
                raise library.LibraryError("Choose a status.")
            if sort and sort not in library.SORTS:
                raise library.LibraryError("Choose what it is.")
            values = {**check_details(con, material["unit_id"], typed), "title": title.strip(),
                      "sort": sort or None, "status": status, "wrong_reason": wrong_reason.strip() or None}
            changes = ", ".join(f"{name} = :{name}" for name in values)
            con.execute(f"UPDATE material SET {changes} WHERE id = :id", {**values, "id": material_id})
        except library.LibraryError as error:
            problem = str(error)
    if problem:
        return material_page(request, material_id, 400, problem, typed)
    return RedirectResponse(f"/units/{material['unit_id']}#files", 303)


def delete_page(request: Request, material_id: int, status: int = 200, problem: str = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        material = get_row(con, "material", material_id)
        unit, course = get_unit(con, material["unit_id"])
    return page(request, "material_delete.html", status, material=material, unit=unit,
                course=course, problem=problem)


@router.get("/materials/{material_id}/delete")
def ask_delete(request: Request, material_id: int):
    return delete_page(request, material_id)


@router.post("/materials/{material_id}/delete")
def delete_material(request: Request, material_id: int):
    config = request.app.state.config
    problem = ""
    with db.open_db(config.db_path) as con:
        material = get_row(con, "material", material_id)
        file = library.find(config.sources_dir, material["path"]) if material["path"] else None
        try:
            if file:
                file.unlink()
            con.execute("DELETE FROM material WHERE id = ?", (material_id,))
        except OSError as error:
            problem = f"The file could not be deleted: {error.strerror or error}"
    if problem:
        return delete_page(request, material_id, 400, problem)
    return RedirectResponse(f"/units/{material['unit_id']}#files", 303)


@router.get("/files/{material_id}")
def open_file(request: Request, material_id: int):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        material = get_row(con, "material", material_id)
    file = library.find(config.sources_dir, material["path"]) if material["path"] else None
    if file is None:
        raise HTTPException(404)
    kind, inline = library.how_to_serve(file.name)
    return FileResponse(file, media_type=kind, filename=file.name,
                        content_disposition_type="inline" if inline else "attachment")
