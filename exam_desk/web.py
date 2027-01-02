"""Builds the web app from its parts."""

import time
from datetime import date, datetime

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth, db
from .config import Config
from .pages import attempts, backup, courses, days, inbox, marks, mistakes, mocks, notes, questions, shelf, sitting, today as today_page, units, visuals, work
from .render import HERE, make_daily_backup, page

HOSTS = ["localhost", "127.0.0.1", "*.ts.net"]  # this laptop, and its Tailscale name


def not_found(request: Request, error: HTTPException):
    return page(request, "not_found.html", 404)


def out_of_date(request: Request, error: HTTPException):
    return page(request, "out_of_date.html", 409)


def create_app(config: Config, today=date.today, clock=time.monotonic, now=datetime.now) -> FastAPI:
    db.migrate(config.db_path, config.backup_dir)

    app = FastAPI(openapi_url=None, exception_handlers={404: not_found, 409: out_of_date})
    app.state.config = config
    app.state.today = today
    app.state.now = now
    app.state.limiter = auth.LoginLimiter(clock)
    app.state.backed_up_on = None
    app.state.daily_backup_problem = None

    # The last one added runs first: host name, then cookie, then login check.
    app.middleware("http")(auth.guard)
    app.add_middleware(
        SessionMiddleware, secret_key=auth.cookie_secret(config), https_only=True, same_site="lax")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)

    app.include_router(auth.router)
    app.include_router(today_page.router)
    app.include_router(sitting.router)
    app.include_router(inbox.router)
    app.include_router(days.router)
    app.include_router(work.router)
    app.include_router(visuals.router)
    app.include_router(courses.router)
    app.include_router(units.router)
    app.include_router(shelf.router)
    app.include_router(notes.router)
    app.include_router(questions.router)
    app.include_router(attempts.router)
    app.include_router(mistakes.router)
    app.include_router(mocks.router)
    app.include_router(marks.router)
    app.include_router(backup.router)
    app.mount("/static", StaticFiles(directory=HERE / "static"))

    make_daily_backup(app)
    return app
