"""Your time: minutes per weekday, and days off."""

import sqlite3
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import db
from ..render import page
from .sheets import get_budget

router = APIRouter()

Text = Annotated[str, Form()]
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
LONGEST = 60  # days off in one go


def read_minutes(text: str) -> int | None:
    """Empty means as usual."""
    text = text.strip()
    if not text:
        return None
    if not (text.isascii() and text.isdigit() and int(text) <= 600):
        raise ValueError("Minutes must be whole numbers from 0 to 600. Nothing was saved.")
    return int(text)


def get_days_off(con: sqlite3.Connection, today: date) -> list[dict]:
    """Coming days off, with neighbours of the same note put together."""
    groups: list[dict] = []
    for row in con.execute("SELECT * FROM day_plan WHERE minutes = 0 AND day >= ? ORDER BY day", (today.isoformat(),)):
        day = date.fromisoformat(row["day"])
        if groups and groups[-1]["note"] == row["note"] and groups[-1]["last"] == day - timedelta(days=1):
            groups[-1]["last"] = day
        else:
            groups.append({"first": day, "last": day, "note": row["note"]})
    return groups


def days_page(request: Request, status: int = 200, problem: str = "", typed=None):
    today = request.app.state.today()
    with db.open_db(request.app.state.config.db_path) as con:
        budget, off = get_budget(con), get_days_off(con, today)
    week = [(n, name, budget.weekdays.get(n, "")) for n, name in enumerate(WEEKDAYS)]
    return page(request, "days.html", status, usual=budget.usual, week=week, off=off, problem=problem,
                typed=typed or {})


@router.get("/plan")
def show_days(request: Request):
    return days_page(request)


@router.post("/plan/week")
def save_week(request: Request, minutes: Annotated[list[str], Form()] = []):
    try:
        if len(minutes) != 7:
            raise ValueError("Each weekday needs its field. Nothing was saved.")
        numbers = [read_minutes(text) for text in minutes]
    except ValueError as error:
        return days_page(request, 400, str(error))
    with db.open_db(request.app.state.config.db_path) as con:
        for day, number in enumerate(numbers):
            con.execute("DELETE FROM setting WHERE key = ?", (f"minutes_{day}",))
            if number is not None:
                con.execute("INSERT INTO setting (key, value) VALUES (?, ?)", (f"minutes_{day}", str(number)))
    return RedirectResponse("/plan", 303)


@router.post("/plan/days")
def add_days_off(request: Request, first: Text = "", last: Text = "", note: Text = ""):
    typed = {"first": first, "last": last, "note": note}
    try:
        start = date.fromisoformat(first.strip())
        end = date.fromisoformat(last.strip()) if last.strip() else start
    except ValueError:
        return days_page(request, 400, "Give the first day off as a date.", typed)
    if start < request.app.state.today() or not timedelta(0) <= end - start < timedelta(days=LONGEST):
        return days_page(request, 400, f"Days off start today or later, end after they start, and last at most {LONGEST} days.", typed)
    with db.open_db(request.app.state.config.db_path) as con:
        con.executemany(
            "INSERT INTO day_plan (day, minutes, note) VALUES (?, 0, ?)"
            " ON CONFLICT (day) DO UPDATE SET minutes = 0, note = excluded.note",
            [((start + timedelta(days=n)).isoformat(), note.strip() or None) for n in range((end - start).days + 1)])
    return RedirectResponse("/plan", 303)


@router.post("/plan/days/delete")
def remove_days_off(request: Request, first: Annotated[date, Form()], last: Annotated[date, Form()]):
    with db.open_db(request.app.state.config.db_path) as con:
        con.execute("DELETE FROM day_plan WHERE minutes = 0 AND day BETWEEN ? AND ?",
                    (first.isoformat(), last.isoformat()))
    return RedirectResponse("/plan", 303)
