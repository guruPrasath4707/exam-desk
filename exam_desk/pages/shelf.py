"""The shelf of a course: its papers, notes, syllabus and links on one page."""

import re
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import db, library
from ..render import page
from .courses import get_course, get_units
from .units import get_materials, get_row

router = APIRouter()

Text = Annotated[str, Form()]


def year_of(material: dict) -> int:
    """From its date, or from a year in its title. Nothing else is guessed: 0 is not known."""
    if material["dated_on"]:
        return int(material["dated_on"][:4])
    found = re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", material["title"])
    return int(found[0]) if found else 0


ENOUGH_PAPERS = 3  # fewer say nothing about what is usual


def what_papers_asked(con: sqlite3.Connection, course_id: str) -> dict | None:
    """History, not a prediction: in how many papers a topic was, and for how many marks."""
    rows = con.execute("""
        SELECT topic.title, unit.number, question.marks,
            coalesce(question.file, trim(coalesce(exam, '') || ' ' || coalesce(year, '') || ' ' || coalesce(question.source, ''))) AS paper
        FROM question JOIN unit ON unit.id = question.unit_id LEFT JOIN topic ON topic.id = question.topic_id
        WHERE course_id = ? AND wrong_reason IS NULL AND (question.file IS NOT NULL OR exam IS NOT NULL)
        ORDER BY unit.number, topic.position""", (course_id,)).fetchall()
    papers = sorted({r["paper"] for r in rows})
    if len(papers) < ENOUGH_PAPERS:
        return None
    topics: dict[tuple, dict] = {}
    for r in rows:
        if r["title"]:
            entry = topics.setdefault((r["number"], r["title"]), {"papers": set(), "marks": 0})
            entry["papers"].add(r["paper"])
            entry["marks"] += r["marks"]
    table = [{"unit": unit, "topic": title, "papers": sorted(e["papers"]), "marks": e["marks"]}
             for (unit, title), e in topics.items()]
    return {"papers": papers, "without": sum(r["title"] is None for r in rows),
            "topics": sorted(table, key=lambda t: (-len(t["papers"]), -t["marks"]))}


def shelf_page(request: Request, course_id: str, status: int = 200, problem: str = "", typed=None):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        course, units = get_course(con, course_id), get_units(con, course_id)
        numbers = {u["id"]: u["number"] for u in units}
        materials = [{**m, "number": numbers[m["unit_id"]], "year": year_of(m)}
                     for u in units for m in get_materials(con, config.sources_dir, u["id"]) if m["wrong_reason"] is None]
        asked = what_papers_asked(con, course_id)
        links = con.execute("SELECT * FROM course_link WHERE course_id = ? ORDER BY title", (course_id,)).fetchall()
    files = [m for m in materials if m["kind"] == "file"]
    papers = sorted((m for m in files if m["sort"] == "paper"), key=lambda m: (-m["year"], m["number"], m["title"]))
    return page(
        request, "shelf.html", status, course=course, units=units, papers=papers, links=links, sorts=library.SORTS,
        syllabus=[m for m in files if m["sort"] == "syllabus"],
        notes=[m for m in files if m["sort"] not in ("paper", "syllabus")],
        unit_links=[m for m in materials if m["kind"] != "file"], asked=asked, problem=problem, typed=typed or {})


@router.get("/courses/{course_id}/shelf")
def show_shelf(request: Request, course_id: str):
    return shelf_page(request, course_id)


@router.post("/courses/{course_id}/links")
def add_link(request: Request, course_id: str, title: Text = "", url: Text = ""):
    problem = ""
    with db.open_db(request.app.state.config.db_path) as con:
        get_course(con, course_id)
        try:
            if not title.strip():
                raise library.LibraryError("Give the link a title.")
            con.execute("INSERT INTO course_link (course_id, title, url) VALUES (?, ?, ?)"
                        " ON CONFLICT (course_id, url) DO UPDATE SET title = excluded.title",
                        (course_id, title.strip(), library.check_url(url)))
        except library.LibraryError as error:
            problem = str(error)
    if problem:
        return shelf_page(request, course_id, 400, problem, {"title": title, "url": url})
    return RedirectResponse(f"/courses/{course_id}/shelf#links", 303)


@router.post("/links/{link_id}/delete")
def delete_link(request: Request, link_id: int):
    with db.open_db(request.app.state.config.db_path) as con:
        link: sqlite3.Row = get_row(con, "course_link", link_id)
        con.execute("DELETE FROM course_link WHERE id = ?", (link_id,))
    return RedirectResponse(f"/courses/{link['course_id']}/shelf#links", 303)
