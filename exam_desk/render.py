"""Turns templates into pages."""

import sqlite3
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from . import backup

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=[HERE / "templates", HERE / "static"])


def count(number: int, one: str, many: str) -> str:
    """0 -> 'No notes yet', 1 -> '1 note', 2 -> '2 notes'."""
    if number == 0:
        return f"No {many} yet"
    return f"{number} {one if number == 1 else many}"


templates.env.globals["count"] = count


def make_daily_backup(app) -> None:
    """Back up once a day. A failure is shown on every page, but never stops the app."""
    state = app.state
    with state.backup_lock:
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
