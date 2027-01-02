"""Turns templates into pages."""

import secrets
import sqlite3
from datetime import date, datetime
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from . import backup, notes

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=[HERE / "templates", HERE / "static"])


def count(number: int, one: str, many: str) -> str:
    """0 -> 'No notes yet', 1 -> '1 note', 2 -> '2 notes'."""
    if number == 0:
        return f"No {many} yet"
    return f"{number} {one if number == 1 else many}"


def colour(course) -> str:
    """Each course keeps the colour of its place in the semester file."""
    return f"c{min(course['position'] - 1, 8)}"


def long_day(day: date | str) -> str:
    """2027-01-25 -> 25 January"""
    day = date.fromisoformat(day) if isinstance(day, str) else day
    return f"{day.day} {day:%B}"


def short_day(day: date) -> str:
    return f"{day.day} {day:%b}"


def clock(time: datetime) -> str:
    """18:05"""
    return f"{time:%H:%M}"


def sentence(text: str) -> str:
    """Only the first letter changes. Jinja's capitalize would also change file names."""
    return text[:1].upper() + text[1:]


def percent(value) -> str:
    """For places on a drawing, like 22.5%."""
    return f"{float(value):.6g}%"


def hours(minutes: int) -> str:
    """90 -> 1 h 30 min"""
    whole, rest = divmod(minutes, 60)
    return " ".join([f"{whole} h"] * bool(whole) + [f"{rest} min"] * bool(rest or not whole))


def round_to_1(value) -> str:
    return f"{float(value):.1f}".removesuffix(".0")


def markdown(text: str) -> Markup:
    return Markup(notes.to_html(text))  # to_html returns only safe HTML


def maths(formula: str) -> Markup:
    """One formula inside a line of text."""
    return Markup(notes.to_mathml(formula))  # lets only known maths tags out


templates.env.globals.update(count=count, colour=colour, new_id=lambda: secrets.token_urlsafe(12))
templates.env.filters.update(
    long_day=long_day, short_day=short_day, percent=percent, markdown=markdown,
    hours=hours, round_to_1=round_to_1, clock=clock,
    sentence=sentence, maths=maths)


def make_daily_backup(app) -> None:
    """Back up once a day. A failure is shown on every page, but never stops the app."""
    state = app.state
    with backup.LOCK:
        today = state.today()
        if state.backed_up_on == today:
            return
        try:
            backup.daily_backup(state.config, today)
        except (OSError, sqlite3.Error) as error:
            state.daily_backup_problem = f"Today's daily backup failed: {error}"
        else:
            state.backed_up_on = today
            state.daily_backup_problem = None


def page(request: Request, name: str, status: int = 200, **context):
    make_daily_backup(request.app)
    state = request.app.state
    warnings = [state.daily_backup_problem, backup.warning(state.config)]
    context["warnings"] = [w for w in warnings if w]
    return templates.TemplateResponse(request, name, context, status_code=status)
