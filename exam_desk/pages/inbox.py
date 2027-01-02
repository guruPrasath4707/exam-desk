"""The inbox: put files in one place, see what the app read, confirm."""

import sqlite3
from pathlib import Path, PurePosixPath
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse

from .. import db, inbox, library, notes, questions
from ..render import page
from .notes import add_points, read_new
from .questions import save_question, split_new, topics_by_unit
from .units import folder_of, get_unit, insert_file

router = APIRouter()

KINDS = {".pdf": "PDF", ".png": "Picture", ".jpg": "Picture", ".jpeg": "Picture", ".webp": "Picture",
         ".gif": "Picture", ".md": "Text", ".txt": "Text", ".pptx": "Slides", ".ppt": "Slides",
         ".docx": "Document", ".doc": "Document"}


def get_places(con: sqlite3.Connection) -> list[inbox.Course]:
    """The courses of the current semesters that have a folder to put files in."""
    courses = []
    for c in con.execute("SELECT course.* FROM course JOIN semester ON semester.id = semester_id"
                         " WHERE status = 'current' ORDER BY semester.number DESC, position").fetchall():
        if library.unit_folder(c["code"], 1) is None:
            continue
        units = [inbox.Unit(u["id"], u["number"], u["title"] or "", [
            (t["id"], t["title"]) for t in con.execute(
                "SELECT id, title FROM topic WHERE unit_id = ? ORDER BY position", (u["id"],))])
            for u in con.execute("SELECT * FROM unit WHERE course_id = ? ORDER BY number", (c["id"],)).fetchall()]
        courses.append(inbox.Course(c["id"], c["code"], c["name"], units))
    return courses


def read_notes(file: Path) -> str | None:
    """The text, if it is written in the format for notes or questions. None for everything else."""
    if file.suffix.lower() not in (".md", ".txt"):
        return None
    try:
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    first = next((line.strip().lower() for line in text.splitlines() if line.strip()), "")
    if questions.is_bank(text):
        return text
    return text if first in ("# summary", "# formulas", "# missing") else None


def describe(con: sqlite3.Connection, sources: Path, path: str, places: list[inbox.Course]) -> dict:
    """What the app read from one file, and where it thinks the file belongs."""
    file = sources / library.INBOX / path
    text = read_notes(file)
    if text is not None and questions.is_bank(text):
        return describe_bank(con, sources, path, text)
    headings = " ".join(line.lstrip("#") for line in (text or "").splitlines() if line.startswith("##"))
    guess = inbox.guess(path, headings, places)
    item = {"path": path, "name": PurePosixPath(path).name, "size": file.stat().st_size, "guess": guess,
            "kind": KINDS.get(file.suffix.lower(), "File"), "sort": inbox.guess_sort(path), "read": None, "bad": []}
    if guess.topic:
        item["topic"] = next(t for c in places for u in c.units for i, t in u.topics if i == guess.topic)
    if text is not None:
        item["kind"], item["sort"] = "Notes to import", "notes"
        if guess.unit:
            item["read"], item["skipped"] = read_new(con, guess.unit, text)
            item["bad"] = [f for p in item["read"].points for f in notes.formula_problems(p.body)]
    return item


def describe_bank(con: sqlite3.Connection, sources: Path, path: str, text: str) -> dict:
    """A questions file says itself where each question belongs."""
    bank = questions.read_bank(text, topics_by_unit(con))
    unit = bank.questions[0].unit_id if bank.questions else None
    item = {"path": path, "name": PurePosixPath(path).name, "kind": "Questions to import", "sort": "other",
            "read": None, "bad": [f for q in bank.questions for f in questions.formula_problems(q)], "bank": bank,
            "guess": inbox.Guess(unit, None, "It names its units itself" if unit else "", unit is not None)}
    if not bank.problems:
        item["new"], item["lacking"], item["known"] = split_new(con, sources, bank.questions)
    return item


def inbox_page(request: Request, status: int = 200, problems=(), typed=None, filed: int = 0):
    sources = request.app.state.config.sources_dir
    with db.open_db(request.app.state.config.db_path) as con:
        places = get_places(con)
        items = [describe(con, sources, path, places) for path in library.waiting(sources)]
    for item in items:
        # Ticked only if the guess is sure and can be filed, or as the owner left it before a problem.
        item["unit"] = typed["units"].get(item["path"]) if typed else item["guess"].unit
        if typed:
            item["sort"] = typed["sorts"].get(item["path"], "")
        read = item["read"] or item.get("bank")
        item["ticked"] = item["path"] in typed["paths"] if typed else bool(
            item["guess"].sure and not (read and read.problems) and not item.get("lacking"))
    return page(request, "inbox.html", status, items=items, places=places, problems=problems,
                source=typed["source"] if typed else "", filed=filed, sorts=library.SORTS)


@router.get("/add")
def show_inbox(request: Request, filed: int = 0):
    return inbox_page(request, filed=filed)


@router.post("/add/files")
def upload(request: Request, files: Annotated[list[UploadFile], File()] = []):
    """From the phone: the same as putting the files in the folder."""
    problems = []
    files = [f for f in files if f.filename]
    for file in files:
        try:
            library.save(request.app.state.config.sources_dir, library.INBOX, file.filename, file.file)
        except library.LibraryError as error:
            problems.append(str(error))
        except OSError as error:
            problems.append(f"{file.filename} could not be saved: {error.strerror or error}")
    if not files:
        problems.append("Choose a file first.")
    if problems:
        return inbox_page(request, 400, problems)
    return RedirectResponse("/add", 303)


@router.post("/add")
async def confirm(request: Request):
    # Every file has its own fields, so the form is read as a whole.
    form = await request.form()
    return file_all(request, [str(p) for p in form.getlist("path")], str(form.get("source", "")).strip(),
                    {k.removeprefix("unit-"): str(v) for k, v in form.items() if k.startswith("unit-")},
                    {k.removeprefix("sort-"): str(v) for k, v in form.items() if k.startswith("sort-")})


def file_all(request: Request, paths: list[str], source: str, units: dict[str, str],
             sorts: dict[str, str]):
    sources = request.app.state.config.sources_dir
    typed = {"source": source, "units": units, "sorts": sorts, "paths": paths}
    if not paths:
        return inbox_page(request, 400, ["Tick at least one file."], typed)
    if not source:
        return inbox_page(request, 400, ["Where are they from? Fill in the source."], typed)
    gone = set(paths) - set(library.waiting(sources))
    if gone:
        with db.open_db(request.app.state.config.db_path) as con:
            filed = {PurePosixPath(m["path"]).name for m in con.execute("SELECT path FROM material WHERE path <> ''")}
        if {PurePosixPath(p).name for p in gone} <= filed and gone == set(paths):
            return RedirectResponse("/add", 303)  # a second tap: they are filed already
        raise HTTPException(409)
    filed, problems = 0, []
    for path in paths:
        try:
            # One file at a time, so a problem with one does not undo the others.
            with db.open_db(request.app.state.config.db_path) as con:
                file_one(con, request, path, units.get(path, ""), source, sorts.get(path, ""))
            filed += 1
        except library.LibraryError as error:
            problems.append(str(error))
        except OSError as error:
            problems.append(f"{path} could not be moved: {error.strerror or error}")
    if problems:
        return inbox_page(request, 400, problems, typed, filed)
    return RedirectResponse(f"/add?filed={filed}", 303)


def file_one(con: sqlite3.Connection, request: Request, path: str, unit_id: str, source: str,
             sort: str) -> None:
    sources = request.app.state.config.sources_dir
    places = get_places(con)
    if unit_id not in {u.id for c in places for u in c.units}:
        raise library.LibraryError(f"Choose a unit for {path}.")
    if sort and sort not in library.SORTS:
        raise library.LibraryError(f"Choose what {path} is.")
    unit, course = get_unit(con, unit_id)
    text = read_notes(sources / library.INBOX / path)
    if text is not None and questions.is_bank(text):
        bank = questions.read_bank(text, topics_by_unit(con))
        if bank.problems:
            raise library.LibraryError(f"{path} was not filed. {bank.problems[0]}.")
        new_ones, lacking, _ = split_new(con, sources, bank.questions)
        if lacking:
            raise library.LibraryError(f"{path} was not filed. {lacking[0][1]}. File the pictures first.")
        for question in new_ones:
            save_question(con, question)
    elif text is not None:
        read, _ = read_new(con, unit_id, text)
        if read.problems:
            raise library.LibraryError(f"{path} was not filed. {read.problems[0]}.")
        add_points(con, unit_id, read)
    guess = inbox.guess(path, "", places)
    new = library.file_away(sources, path, folder_of(unit, course))
    # Notes called summary... or formulas... are known to the unit page already. All else is listed as a file.
    if text is None or not library.is_notes_name(PurePosixPath(path).name):
        # The topic was only a guess for the unit that was shown, so it goes if the unit was changed.
        insert_file(con, request, unit_id, new, {
            "source": source, "campus": None, "faculty": None, "dated_on": None, "sort": sort or None,
            "topic_id": guess.topic if guess.unit == unit_id else None})
