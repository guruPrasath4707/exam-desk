"""Marks: the overview, one course, its marking scheme, grade marks and the CGPA."""

import sqlite3
from datetime import date
from fractions import Fraction
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import db, marks
from ..render import page, templates

router = APIRouter()
templates.env.filters["show"] = marks.show

Text = Annotated[str, Form()]
Texts = Annotated[list[str], Form()]


# --- Reading from the database

def get_course(con: sqlite3.Connection, course_id: str) -> sqlite3.Row:
    course = con.execute("SELECT * FROM course WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        raise HTTPException(404)
    return course


def get_parts(con: sqlite3.Connection, course_id: str) -> list[dict]:
    return [dict(row) for row in con.execute(
        "SELECT * FROM mark_component WHERE course_id = ? ORDER BY position", (course_id,))]


def get_grades(con: sqlite3.Connection) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM grade ORDER BY lowest DESC").fetchall()


def get_components(con: sqlite3.Connection, course_id: str) -> tuple[list[marks.Component], dict]:
    """The parts of a course for the sums, and the day each score was entered."""
    parts = get_parts(con, course_id)
    components = [
        marks.Component(
            p["name"], p["part"], marks.read_weight(p["weight"]), marks.read_number(p["maximum"]),
            None if p["score"] is None else marks.read_number(p["score"]))
        for p in parts]
    return components, {p["name"]: date.fromisoformat(p["scored_on"]) for p in parts if p["scored_on"]}


def summarise(con: sqlite3.Connection, course_id: str) -> marks.Summary | None:
    components, _ = get_components(con, course_id)
    return marks.summary(components, [marks.Grade(g["letter"], g["lowest"]) for g in get_grades(con)])


# --- Overview and CGPA

def overview(request: Request, status: int = 200, problem: str = "", typed: dict | None = None):
    with db.open_db(request.app.state.config.db_path) as con:
        courses = con.execute(
            "SELECT course.* FROM course JOIN semester ON semester.id = course.semester_id"
            " WHERE semester.status = 'current' ORDER BY semester.number, course.position").fetchall()
        results = {c["id"]: summarise(con, c["id"]) for c in courses}
        semesters = con.execute("SELECT * FROM semester_result ORDER BY number").fetchall()
        top = get_grades(con)[0]
    cgpa = marks.cgpa((Fraction(s["sgpa"]), Fraction(s["credits"])) for s in semesters)
    return page(request, "marks.html", status, courses=courses, results=results, top=top,
                semesters=semesters, cgpa=cgpa, problem=problem, typed=typed or {})


@router.get("/marks")
def show_overview(request: Request):
    return overview(request)


@router.post("/marks/semesters")
def save_semester(request: Request, number: Text = "", sgpa: Text = "", credits: Text = ""):
    problem = ""
    try:
        if not (number.isascii() and number.isdigit() and 1 <= int(number) <= 20):
            problem = "The semester must be a whole number from 1 to 20."
        elif marks.read_number(sgpa) > 10 or len(sgpa.strip().partition(".")[2]) > 2:
            problem = "The SGPA must be from 0 to 10 with at most 2 decimals."
        elif not marks.read_number(credits):
            problem = "The credits must be more than 0."
    except ValueError as error:
        problem = f"SGPA and credits: each {error}."
    if problem:
        return overview(request, 400, problem,
                        {"number": number, "sgpa": sgpa, "credits": credits})
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("INSERT OR REPLACE INTO semester_result (number, sgpa, credits) VALUES (?, ?, ?)",
                    (int(number), sgpa.strip(), credits.strip()))
    return RedirectResponse("/marks", 303)


@router.post("/marks/semesters/{number}/delete")
def delete_semester(request: Request, number: int):
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("DELETE FROM semester_result WHERE number = ?", (number,))
    return RedirectResponse("/marks", 303)


# --- Grade marks

def grades_page(request: Request, status: int = 200, problem: str = "", rows=None, source=None):
    if rows is None:
        with db.open_db(request.app.state.config.db_path) as con:
            rows = get_grades(con)
        source = rows[0]["source"]
    return page(request, "grades.html", status, grades=rows, source=source, problem=problem)


@router.get("/marks/grades")
def show_grades(request: Request):
    return grades_page(request)


@router.post("/marks/grades")
def save_grades(request: Request, letter: Texts = [], lowest: Texts = [], source: Text = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        if letter != [g["letter"] for g in get_grades(con)] or len(lowest) != len(letter):
            raise HTTPException(409)
    numbers = [int(n) if n.isascii() and n.isdigit() else -1 for n in lowest]
    problem = ""
    if not all(0 <= n <= 100 for n in numbers):
        problem = "Each lowest mark must be a whole number from 0 to 100."
    elif any(high <= low for high, low in zip(numbers, numbers[1:])):
        problem = "Each grade must start higher than the next one."
    elif not source.strip():
        problem = "Say where these marks come from."
    if problem:
        rows = [{"letter": g, "lowest": n} for g, n in zip(letter, lowest)]
        return grades_page(request, 400, problem, rows, source)
    with db.open_db(request.app.state.config.db_path) as con:
        con.executemany("UPDATE grade SET lowest = ?, source = ? WHERE letter = ?",
                        [(n, source.strip(), g) for g, n in zip(letter, numbers)])
    return RedirectResponse("/marks/grades", 303)


# --- One course

def course_page(request: Request, course_id: str, status: int = 200, problems: dict | None = None,
                typed: list[str] | None = None, attendance: tuple[str, str] | None = None):
    """`problems` maps a part's id, or "attendance", to what is wrong with it."""
    with db.open_db(request.app.state.config.db_path) as con:
        course = get_course(con, course_id)
        parts = get_parts(con, course_id)
        result = summarise(con, course_id)
        components, _ = get_components(con, course_id)
        grades = [marks.Grade(g["letter"], g["lowest"]) for g in get_grades(con)]
        top = grades[0]
    reviews = {r.name: r for r in marks.review(components, grades)}
    aim = marks.aim(components, grades)
    targets = {c.name: marks.target(aim.share, c.maximum) for c in components if c.score is None} if aim else {}
    for part, text in zip(parts, typed or []):
        part["score"] = text  # show again what was typed
    held, attended = course["classes_held"], course["classes_attended"]
    percent, enough = marks.attendance(held or 0, attended or 0)
    if attendance is None:
        attendance = ("" if held is None else held, "" if attended is None else attended)
    return page(
        request, "course_marks.html", status, course=course, parts=parts, result=result, top=top,
        reviews=reviews, aim=aim, targets=targets, problems=problems or {}, schemes=marks.SCHEMES, percent=percent, enough=enough,
        needed=marks.ATTENDANCE_NEEDED, attendance=attendance)


@router.get("/courses/{course_id}/what-if")
def what_if(request: Request, course_id: str):
    """Possible scores come in the address, so nothing can be saved."""
    with db.open_db(request.app.state.config.db_path) as con:
        course, parts = get_course(con, course_id), get_parts(con, course_id)
        components, _ = get_components(con, course_id)
        grades = [marks.Grade(g["letter"], g["lowest"]) for g in get_grades(con)]
    fields, problems = [], []
    for n, part in enumerate(parts):
        if part["score"] is not None or part["part"] == "paper":
            continue
        typed = request.query_params.get(f"part-{part['id']}", "").strip()
        fields.append({**part, "typed": typed})
        if typed:
            try:
                score = marks.read_number(typed)
                if score > components[n].maximum:
                    raise ValueError(f"is out of {part['maximum']}")
                components[n] = components[n]._replace(score=score)
            except ValueError as error:
                problems.append(f"{part['name']} {error}.")
    now = marks.summary([c._replace(score=None) if p["score"] is None else c for c, p in zip(components, parts)], grades)
    then = marks.summary(components, grades)
    return page(request, "what_if.html", 400 if problems else 200, course=course, fields=fields, problems=problems,
                now=now, then=then, tried=any(f["typed"] for f in fields) and not problems)


@router.get("/courses/{course_id}/marks")
def show_course_marks(request: Request, course_id: str):
    return course_page(request, course_id)


@router.post("/courses/{course_id}/marks")
def save_scores(request: Request, course_id: str, id: Texts = [], score: Texts = []):
    today = request.app.state.today().isoformat()
    with db.open_db(request.app.state.config.db_path) as con:
        get_course(con, course_id)
        parts = get_parts(con, course_id)
        if id != [str(p["id"]) for p in parts] or len(score) != len(id):
            raise HTTPException(409)  # the scheme was changed in another tab
        score = [s.strip() for s in score]
        problems = {}
        for part, text in zip(parts, score):
            if text:
                try:
                    if marks.read_number(text) > marks.read_number(part["maximum"]):
                        problems[part["id"]] = f"{part['name']} is out of {part['maximum']}."
                except ValueError as error:
                    problems[part["id"]] = f"{part['name']} {error}."
        if not problems:
            for part, text in zip(parts, score):
                if (text or None) != part["score"]:
                    con.execute("UPDATE mark_component SET score = ?, scored_on = ? WHERE id = ?",
                                (text or None, today if text else None, part["id"]))
    if problems:
        return course_page(request, course_id, 400, problems, score)
    return RedirectResponse(f"/courses/{course_id}/marks", 303)


@router.post("/courses/{course_id}/attendance")
def save_attendance(request: Request, course_id: str, held: Text = "", attended: Text = ""):
    held, attended = held.strip(), attended.strip()
    values, problem = (None, None), ""
    if held or attended:
        if not all(n.isascii() and n.isdigit() and len(n) <= 4 for n in (held, attended)):
            problem = "Enter two whole numbers, or leave both empty."
        elif int(attended) > int(held):
            problem = "You cannot attend more classes than were held."
        else:
            values = (int(held), int(attended))
    with db.open_db(request.app.state.config.db_path) as con:
        get_course(con, course_id)
        if not problem:
            con.execute("UPDATE course SET classes_held = ?, classes_attended = ? WHERE id = ?",
                        (*values, course_id))
    if problem:
        return course_page(request, course_id, 400, {"attendance": problem},
                           attendance=(held, attended))
    return RedirectResponse(f"/courses/{course_id}/marks", 303)


# --- The marking scheme

EMPTY_ROW = {"id": "", "name": "", "part": "internal", "weight": "", "maximum": ""}


def scheme_page(request: Request, course, rows, source, status: int = 200, problems=()):
    return page(request, "scheme.html", status, course=course, rows=rows, source=source,
                problems=problems)


@router.get("/courses/{course_id}/scheme")
def show_scheme(request: Request, course_id: str):
    with db.open_db(request.app.state.config.db_path) as con:
        course = get_course(con, course_id)
        rows = get_parts(con, course_id)
    return scheme_page(request, course, rows + [EMPTY_ROW, EMPTY_ROW], course["scheme_source"] or "")


@router.post("/courses/{course_id}/scheme/start")
def start_scheme(request: Request, course_id: str, kind: Text = "", tests: Text = "",
                 maximum: Text = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        get_course(con, course_id)
        problem = ""
        if get_parts(con, course_id):
            problem = "This course already has a scheme."
        elif kind not in marks.SCHEMES:
            problem = "Choose the kind of course."
        elif tests not in list("123456"):
            problem = "The number of unit tests must be from 1 to 6."
        else:
            try:
                if not marks.read_number(maximum):
                    problem = "Marks per unit test must be more than 0."
            except ValueError as error:
                problem = f"Marks per unit test {error}."
        if not problem:
            for position, row in enumerate(
                    marks.starting_scheme(kind, int(tests), maximum.strip()), 1):
                insert_part(con, course_id, position, row)
    if problem:
        return course_page(request, course_id, 400, {"scheme": problem})
    return RedirectResponse(f"/courses/{course_id}/marks", 303)


def insert_part(con: sqlite3.Connection, course_id: str, position: int, row: dict) -> None:
    con.execute(
        "INSERT INTO mark_component (course_id, position, name, part, weight, maximum)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (course_id, position, row["name"], row["part"], row["weight"], row["maximum"]))


def check_scheme(rows: list[dict], old: dict[str, dict]) -> list[str]:
    """What is wrong with the typed scheme. `old` holds the saved parts by id."""
    problems = []
    names = [r["name"].lower() for r in rows if r["name"]]
    if len(set(names)) < len(names):
        problems.append("There are two parts with the same name.")
    if sum(r["part"] == "paper" for r in rows if r["name"]) > 1:
        problems.append("There can be only one semester paper.")
    for row in rows:
        saved = old.get(row["id"])
        if not row["name"]:
            if saved and saved["score"] is not None:
                problems.append(f"{saved['name']} has a score. Clear the score before removing it.")
            elif not saved and (row["weight"] or row["maximum"]):
                problems.append("A new part needs a name.")
            continue
        if row["part"] not in ("internal", "paper"):
            problems.append(f"{row['name']}: choose internal or paper.")
        try:
            marks.read_weight(row["weight"])
        except ValueError as error:
            problems.append(f"{row['name']}: the weight {error}.")
        try:
            maximum = marks.read_number(row["maximum"])
        except ValueError as error:
            problems.append(f"{row['name']}: the maximum {error}.")
            continue
        if not maximum:
            problems.append(f"{row['name']}: the maximum must be more than 0.")
        elif saved and saved["score"] is not None and marks.read_number(saved["score"]) > maximum:
            problems.append(f"{row['name']}: its score {saved['score']} is above the new maximum.")
    return problems


@router.post("/courses/{course_id}/scheme")
def save_scheme(request: Request, course_id: str, id: Texts = [], name: Texts = [],
                part: Texts = [], weight: Texts = [], maximum: Texts = [], source: Text = ""):
    with db.open_db(request.app.state.config.db_path) as con:
        course = get_course(con, course_id)
        old = {str(p["id"]): p for p in get_parts(con, course_id)}
        columns = (id, name, part, weight, maximum)
        if len({len(c) for c in columns}) != 1 or sorted(i for i in id if i) != sorted(old):
            raise HTTPException(409)  # the scheme was changed in another tab
        rows = [dict(zip(EMPTY_ROW, (value.strip() for value in row))) for row in zip(*columns)]
        problems = check_scheme(rows, old)
        if not problems:
            position = 0
            for row in rows:
                if not row["name"]:
                    if row["id"]:
                        con.execute("DELETE FROM mark_component WHERE id = ?", (row["id"],))
                    continue
                position += 1
                if row["id"]:
                    con.execute(
                        "UPDATE mark_component SET position = ?, name = ?, part = ?, weight = ?,"
                        " maximum = ? WHERE id = ?",
                        (position, row["name"], row["part"], row["weight"], row["maximum"], row["id"]))
                else:
                    insert_part(con, course_id, position, row)
            con.execute("UPDATE course SET scheme_source = ? WHERE id = ?",
                        (source.strip() or None, course_id))
    if problems:
        return scheme_page(request, course, rows, source, 400, problems)
    return RedirectResponse(f"/courses/{course_id}/marks", 303)
