"""Reads one course from the database in the form that plan.py needs. No pages here."""

import re
import sqlite3
from datetime import date
from fractions import Fraction
from typing import NamedTuple

from .. import marks, plan
from .marks import get_components, get_grades, get_parts


def get_windows(con: sqlite3.Connection, semester_id: str) -> list[dict]:
    """The test windows in order, each with `final` filled in."""
    windows = [dict(w) for w in con.execute(
        "SELECT * FROM test_window WHERE semester_id = ? ORDER BY starts_on", (semester_id,))]
    # A file that never says "final" still has one: the last window, if its name says so.
    if windows and all(w["final"] is None for w in windows):
        windows[-1]["final"] = bool(re.search(r"exam|final|semester", windows[-1]["name"], re.I))
    return windows


def get_checks(con: sqlite3.Connection, topic_id: str) -> list[sqlite3.Row]:
    return con.execute("SELECT *, EXISTS (SELECT 1 FROM attempt WHERE check_id = topic_check.id AND"
                       " attempt.result = 'full') AS tested"
                       " FROM topic_check WHERE topic_id = ? ORDER BY checked_on, id",
                       (topic_id,)).fetchall()


DAILY_MINUTES = 45


def get_budget(con: sqlite3.Connection) -> plan.Budget:
    settings = {r["key"]: r["value"] for r in con.execute("SELECT * FROM setting WHERE key LIKE '%minutes%'")}
    return plan.Budget(
        int(settings.get("daily_minutes", DAILY_MINUTES)),
        {day: int(settings[f"minutes_{day}"]) for day in range(7) if f"minutes_{day}" in settings},
        {date.fromisoformat(r["day"]): r["minutes"] for r in con.execute("SELECT * FROM day_plan")})


def get_times(con: sqlite3.Connection) -> tuple[dict[str, int], set[str]]:
    """Your own minutes, from every semester."""
    histories: dict[str, list] = {}
    for c in con.execute("SELECT topic_id, result, minutes FROM topic_check ORDER BY checked_on, id"):
        histories.setdefault(c["topic_id"], []).append((c["result"], c["minutes"]))
    return plan.own_times(list(histories.values()))


class Sheet(NamedTuple):
    """One course as the plan needs it, and what its marks say."""
    plan: plan.Course
    windows: list[tuple[dict, marks.Component | None]]  # each test with the part it gives marks for
    reviews: list[marks.Review]
    reviewed_on: dict[str, date]  # part name -> day the score was entered
    aim: marks.Aim | None
    result: marks.Summary | None
    components: list[marks.Component]
    work: list[dict]  # projects, practicals and the like that are not graded yet


def is_test(part: marks.Component) -> bool:
    return part.part == "internal" and is_test_name(part.name)


def is_test_name(name: str) -> bool:
    return re.search(r"\btest|^(ft|ct)\b", name, re.I) is not None


def pair(windows: list[dict], components: list[marks.Component]) -> list[tuple[dict, marks.Component | None]]:
    """The first unit test belongs to the first window, and so on. The paper belongs to the final."""
    tests = iter([c for c in components if is_test(c)])
    paper = next((c for c in components if c.part == "paper"), None)
    return [(w, paper if w["final"] else next(tests, None)) for w in windows
            if not (w["final"] and components and paper is None)]  # a course without a paper


LEAST_LEFT = 10  # an open step is never shorter, also when the estimate is used up


def get_work(con: sqlite3.Connection, course_id: str) -> list[dict]:
    """Every ungraded part that is neither a unit test nor the paper, with its date and steps."""
    found = []
    for part in get_parts(con, course_id):
        if part["score"] is not None or part["part"] == "paper" or is_test_name(part["name"]):
            continue
        due = con.execute("SELECT due_on FROM deadline WHERE component_id = ?", (part["id"],)).fetchone()
        steps = [dict(s) for s in con.execute("""
            SELECT step.*, coalesce((SELECT sum(minutes) FROM step_work WHERE step_id = step.id), 0) AS spent
            FROM step WHERE component_id = ? ORDER BY position""", (part["id"],))]
        for step in steps:
            step["left"] = 0 if step["done_on"] else max(LEAST_LEFT, step["minutes"] - step["spent"])
        found.append({
            **part, "due": date.fromisoformat(due["due_on"]) if due else None, "steps": steps,
            "left": sum(s["left"] for s in steps), "open": sum(s["left"] > 0 for s in steps),
            "total": sum(s["left"] + s["spent"] for s in steps)})
    return found


def read_sheet(con: sqlite3.Connection, course_id: str, windows: list[dict]) -> Sheet:
    components, scored_on = get_components(con, course_id)
    grades = [marks.Grade(g["letter"], g["lowest"]) for g in get_grades(con)]
    reviews = marks.review(components, grades)
    pairs = pair(windows, components)

    days = {r["window_id"]: r["held_on"] for r in con.execute(
        "SELECT * FROM exam WHERE course_id = ?", (course_id,))}
    covers: dict[str, set[str]] = {}
    for row in con.execute(
            "SELECT exam_unit.* FROM exam_unit JOIN unit ON unit.id = unit_id WHERE course_id = ?",
            (course_id,)):
        covers.setdefault(row["window_id"], set()).add(row["unit_id"])

    below = {r.name for r in reviews if r.gap}
    tests, slipped = [], {}
    for window, part in pairs:
        own = days.get(window["id"])
        last = own or window["ends_on"]
        units = covers.get(window["id"])
        tests.append(plan.Test(
            window["name"], date.fromisoformat(own or window["starts_on"]),
            date.fromisoformat(last) if last else None, part.weight if part else None,
            frozenset(units) if units else None, bool(window["final"]),
            part is not None and part.score is not None))
        if part and part.name in below:
            for unit in units or ():
                slipped[unit] = max(slipped.get(unit, scored_on[part.name]), scored_on[part.name])

    units = con.execute("SELECT * FROM unit WHERE course_id = ? ORDER BY number", (course_id,)).fetchall()
    topics = [
        plan.Topic(t["id"], t["title"], u["id"],
                   [plan.Check(date.fromisoformat(c["checked_on"]), c["result"], bool(c["tested"])) for c in get_checks(con, t["id"])],
                   slipped.get(u["id"]))
        for u in units
        for t in con.execute("SELECT * FROM topic WHERE unit_id = ? ORDER BY position", (u["id"],))]
    work = get_work(con, course_id)
    course = plan.Course(
        course_id, [u["id"] for u in units], frozenset(u["id"] for u in units if u["started"]),
        topics, tests, 1 + (reviews[-1].gap if reviews else Fraction(0)),
        tuple(plan.Part(w["id"], w["name"], marks.read_weight(w["weight"]), w["due"], w["total"],
                        [plan.Step(s["id"], s["title"], s["left"]) for s in w["steps"] if s["left"]])
              for w in work if w["due"] and w["open"]))
    return Sheet(course, pairs, reviews, scored_on, marks.aim(components, grades),
                 marks.summary(components, grades), components, work)
