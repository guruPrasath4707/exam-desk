"""Loads a semester from a YAML file into the database.

The whole file is checked before anything is written. Loading adds and
updates. It never deletes: things that left the file are only reported.

Marking schemes and what a test covers belong to the pages. The file may bring
them once, for a course that has none yet.
"""

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from . import marks

STATUSES = ("past", "current", "archived")


class SemesterError(Exception):
    pass


@dataclass
class LoadReport:
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    not_in_file: list[str] = field(default_factory=list)


# --- Checking values. Each function returns the value to store, or raises ValueError.

def an_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("must be letters, digits, - or _")
    return value


def text(value):
    if type(value) is int:  # 2021 without quotes
        return str(value)
    if not isinstance(value, str):
        raise ValueError("must be text; put it in quotes")
    return value.strip() or None


def whole_number(value):
    if type(value) is not int or value < 0:
        raise ValueError("must be a whole number")
    return value


def number(value):
    if type(value) not in (int, float) or not 0 <= value < 1000:
        raise ValueError("must be a number")
    return value


def yes_or_no(value):
    if type(value) is not bool:
        raise ValueError("must be yes or no")
    return int(value)


def day(value):
    if type(value) is not date:
        raise ValueError("must be a date like 2027-01-07")
    return value.isoformat()


def status(value):
    if value not in STATUSES:
        raise ValueError("must be one of: " + ", ".join(STATUSES))
    return value


def a_list(value):
    if not isinstance(value, list):
        raise ValueError("must be a list")
    return value


def scheme_kind(value):
    if value not in marks.SCHEMES:
        raise ValueError("must be one of: " + ", ".join(marks.SCHEMES))
    return value


def one_to_six(value):
    if type(value) is not int or not 1 <= value <= 6:
        raise ValueError("must be a whole number from 1 to 6")
    return value


def above_zero(value):
    if not number(value):
        raise ValueError("must be more than 0")
    return value


def a_group(value):
    if not isinstance(value, dict):
        raise ValueError("must be a list of 'name: value' lines")
    return value


# --- What each part of the file may contain: name -> (check, required)

REGULATION = {"id": (an_id, True), "name": (text, True)}
SEMESTER = {
    "id": (an_id, True), "number": (whole_number, True), "name": (text, True),
    "starts": (day, False), "ends": (day, False), "status": (status, True),
}
TEST_WINDOW = {
    "id": (an_id, True), "name": (text, True), "starts": (day, True), "ends": (day, False),
    "source": (text, False), "confirmed": (yes_or_no, False), "final": (yes_or_no, False),
}
COURSE = {
    "id": (an_id, True), "code": (text, False), "code_confirmed": (yes_or_no, False),
    "name": (text, True), "credits": (number, False), "syllabus_version": (text, False),
    "source": (text, False), "units": (a_list, False),
    "scheme": (a_group, False), "tests": (a_list, False),
}
SCHEME = {
    "kind": (scheme_kind, True), "tests": (one_to_six, True), "maximum": (above_zero, True),
    "source": (text, False),
}
COURSE_TEST = {"window": (an_id, True), "date": (day, False), "units": (a_list, False)}
UNIT = {
    "id": (an_id, True), "number": (whole_number, True), "title": (text, False),
    "syllabus": (text, False), "source": (text, False), "topics": (a_list, False),
}
TOPIC = {"id": (an_id, True), "title": (text, True)}


class Checker:
    """Reads parts of the file and collects every problem, so you see them all at once."""

    def __init__(self):
        self.problems: list[str] = []
        self.ids: set[str] = set()

    def part(self, data, where: str, fields: dict) -> dict:
        if not isinstance(data, dict):
            self.problems.append(f"{where}: missing, or not a list of 'name: value' lines")
            return dict.fromkeys(fields)
        if isinstance(data.get("id"), str):
            where = f"{where} {data['id']}"
        for name in data:
            if name not in fields:
                self.problems.append(f"{where}: unknown field '{name}'")

        result = {}
        for name, (check, required) in fields.items():
            value = data.get(name)
            result[name] = None
            if value is not None:
                try:
                    result[name] = check(value)
                except ValueError as error:
                    self.problems.append(f"{where}: '{name}' {error}")
                    continue
            if result[name] is None and required:
                self.problems.append(f"{where}: '{name}' is missing")

        if result.get("id") in self.ids:
            self.problems.append(f"{where}: the id '{result['id']}' is used twice")
        elif result.get("id"):
            self.ids.add(result["id"])
        return result


@dataclass
class Once:
    """What the file brings for one course only if the app has nothing yet."""
    course: str
    scheme: dict | None
    tests: list[tuple[str, str | None, list[str]]]  # window, day, unit ids


def read_tests(check: Checker, course: str, tests: list, windows: set, units: dict) -> list:
    """`units` maps the unit numbers of this course to their ids."""
    result, seen = [], set()
    for data in tests:
        test = check.part(data, f"course {course}, test", COURSE_TEST)
        window, where = test["window"], f"course {course}, test {test['window']}"
        if window and window not in windows:
            check.problems.append(f"{where}: there is no test window with this id")
        if window in seen:
            check.problems.append(f"{where}: it is listed twice")
        seen.add(window)
        for number in test["units"] or []:
            if number not in units:
                check.problems.append(f"{where}: this course has no unit {number}")
        result.append((window, test["date"], [units[n] for n in test["units"] or [] if n in units]))
    return result


def read_file(path: Path) -> tuple[list[tuple[str, dict]], list[Once]]:
    """Check the file. Returns its rows as (table, row), parents before children,
    and what it brings only once."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise SemesterError(f"Cannot read {path}: {error}") from error
    if not isinstance(data, dict):
        raise SemesterError(f"{path} is not a semester file. See examples/semester-example.yaml.")

    check = Checker()
    for name in data:
        if name not in ("regulation", "semester", "test_windows", "courses"):
            check.problems.append(f"unknown field '{name}'")

    regulation = check.part(data.get("regulation"), "regulation", REGULATION)
    semester = check.part(data.get("semester"), "semester", SEMESTER)
    rows = [
        ("regulation", regulation),
        ("semester", {
            "id": semester["id"], "regulation_id": regulation["id"],
            "number": semester["number"], "name": semester["name"],
            "starts_on": semester["starts"], "ends_on": semester["ends"],
            "status": semester["status"],
        }),
    ]

    windows = data.get("test_windows") or []
    if not isinstance(windows, list):
        check.problems.append("test_windows: must be a list")
        windows = []
    for window_data in windows:
        window = check.part(window_data, "test window", TEST_WINDOW)
        if window["starts"] and window["ends"] and window["ends"] < window["starts"]:
            check.problems.append(f"test window {window['id']}: it ends before it starts")
        rows.append(("test_window", {
            "id": window["id"], "semester_id": semester["id"], "name": window["name"],
            "starts_on": window["starts"], "ends_on": window["ends"],
            "source": window["source"], "confirmed": window["confirmed"] or 0,
            "final": window["final"],
        }))
    window_ids = {row["id"] for table, row in rows if table == "test_window"}

    courses = data.get("courses")
    if not isinstance(courses, list):
        check.problems.append("courses: missing, or not a list")
        courses = []
    once = []
    for course_position, course_data in enumerate(courses, 1):
        course = check.part(course_data, "course", COURSE)
        units = course.pop("units") or []
        scheme, tests = course.pop("scheme"), course.pop("tests") or []
        if scheme is not None:
            scheme = check.part(scheme, f"course {course['id']}, scheme", SCHEME)
        course["code_confirmed"] = course["code_confirmed"] or 0
        rows.append(("course", {
            **course, "semester_id": semester["id"], "position": course_position}))
        numbers = {}
        for unit_data in units:
            unit = check.part(unit_data, "unit", UNIT)
            topics = unit.pop("topics") or []
            if unit["number"] in numbers:
                check.problems.append(f"course {course['id']}: two units have number {unit['number']}")
            numbers[unit["number"]] = unit["id"]
            rows.append(("unit", {**unit, "course_id": course["id"]}))
            for topic_position, topic_data in enumerate(topics, 1):
                topic = check.part(topic_data, "topic", TOPIC)
                rows.append(("topic", {
                    **topic, "unit_id": unit["id"], "position": topic_position}))
        once.append(Once(course["id"], scheme,
                         read_tests(check, course["id"], tests, window_ids, numbers)))

    if check.problems:
        raise SemesterError("\n".join(check.problems))
    return rows, once


PARENT = {"test_window": "semester_id", "course": "semester_id", "unit": "course_id", "topic": "unit_id"}


def add_once(con: sqlite3.Connection, once: Once, report: LoadReport) -> None:
    course = once.course
    parts = con.execute("SELECT count(*) FROM mark_component WHERE course_id = ?", (course,))
    if once.scheme and not parts.fetchone()[0]:
        scheme = once.scheme
        for position, row in enumerate(
                marks.starting_scheme(scheme["kind"], scheme["tests"], str(scheme["maximum"])), 1):
            con.execute(
                "INSERT INTO mark_component (course_id, position, name, part, weight, maximum)"
                " VALUES (:course, :position, :name, :part, :weight, :maximum)",
                {**row, "course": course, "position": position})
        con.execute("UPDATE course SET scheme_source = ? WHERE id = ?", (scheme["source"], course))
        report.added.append(f"{course} scheme")
    for window, held_on, units in once.tests:
        there = con.execute("SELECT 1 FROM exam WHERE course_id = ? AND window_id = ?", (course, window))
        if there.fetchone():
            continue
        con.execute("INSERT INTO exam (course_id, window_id, held_on) VALUES (?, ?, ?)",
                    (course, window, held_on))
        con.executemany("INSERT INTO exam_unit (window_id, unit_id) VALUES (?, ?)",
                        [(window, unit) for unit in units])
        report.added.append(f"{course} {window}")


def load_semester_file(con: sqlite3.Connection, path: Path) -> LoadReport:
    rows, once = read_file(path)
    report = LoadReport()

    # Table and column names below come from this file, never from the YAML.
    for table, row in rows:
        old = con.execute(f"SELECT * FROM {table} WHERE id = ?", (row["id"],)).fetchone()
        if old is None:
            columns = ", ".join(row)
            marks = ", ".join(f":{name}" for name in row)
            con.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", row)
            report.added.append(row["id"])
            continue
        parent = PARENT.get(table)
        if parent and old[parent] != row[parent]:
            raise SemesterError(
                f"{table} {row['id']} belongs to {old[parent]}, but the file puts it under "
                f"{row[parent]}. Ids cannot move. Give the new one its own id."
            )
        if any(old[name] != value for name, value in row.items()):
            changes = ", ".join(f"{name} = :{name}" for name in row)
            con.execute(f"UPDATE {table} SET {changes} WHERE id = :id", row)
            report.changed.append(row["id"])

    for item in once:
        add_once(con, item, report)

    in_file = {row["id"] for _, row in rows}
    semester_id = rows[1][1]["id"]
    in_database = con.execute(
        """
        SELECT id FROM test_window WHERE semester_id = :s
        UNION ALL
        SELECT id FROM course WHERE semester_id = :s
        UNION ALL
        SELECT unit.id FROM unit JOIN course ON course.id = unit.course_id
        WHERE course.semester_id = :s
        UNION ALL
        SELECT topic.id FROM topic JOIN unit ON unit.id = topic.unit_id
        JOIN course ON course.id = unit.course_id WHERE course.semester_id = :s
        """,
        {"s": semester_id},
    )
    report.not_in_file = [row["id"] for row in in_database if row["id"] not in in_file]
    return report
