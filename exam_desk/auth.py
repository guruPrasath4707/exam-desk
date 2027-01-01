"""The owner login. Everything except /login is locked unless you are logged in."""

import hashlib
import hmac
import math
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse

from .config import Config
from .render import templates

FREE_TRIES = 5
FIRST_WAIT = 30
LONGEST_WAIT = 15 * 60

SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self'; font-src 'self';"
        " form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
}


def cookie_secret(config: Config) -> str:
    """Signs the cookie with both secrets, so changing either one logs everyone out."""
    return hmac.new(
        config.session_secret.encode(), config.access_key.encode(), hashlib.sha256
    ).hexdigest()


class LoginLimiter:
    """After 5 wrong keys there is a wait, which doubles with each further one.

    One count for the whole app: through Tailscale every request comes from the
    laptop itself, so counting per address would tell us nothing.
    """

    def __init__(self, clock):
        self.clock = clock  # gives seconds; tests use their own
        self.wrong = 0
        self.open_again_at = 0.0

    def seconds_left(self) -> int:
        return max(0, math.ceil(self.open_again_at - self.clock()))

    def failed(self) -> None:
        self.wrong += 1
        if self.wrong >= FREE_TRIES:
            wait = min(FIRST_WAIT * 2 ** (self.wrong - FREE_TRIES), LONGEST_WAIT)
            self.open_again_at = self.clock() + wait

    def succeeded(self) -> None:
        self.wrong = 0


def from_this_site(request: Request) -> bool:
    """A browser says which site a form came from. Accept only our own."""
    origin = request.headers.get("origin", "")
    return urlsplit(origin).netloc == request.headers.get("host")


def right_address(request: Request) -> str:
    """Where the browser keeps the login: this laptop by name, or the phone's https address."""
    host = request.headers.get("host", "")
    if host.endswith(".ts.net"):
        return f"https://{host}"
    return f"http://localhost:{urlsplit('//' + host).port or 8000}"


async def guard(request: Request, call_next):
    """Runs before every request, so a new page is locked without doing anything."""
    if request.method not in ("GET", "HEAD") and not from_this_site(request):
        if request.headers.get("origin") == "null":  # a page shown inside another page sends this
            message = f"Open Exam Desk in its own tab: {right_address(request)}"
        else:
            message = "This form came from another site."
        response = PlainTextResponse(message, 403)
        if request.scope["path"] == "/login":
            response = login_page(request, message, 403)
        # A logged-out visitor gets the same refusal as everywhere else.
        if not request.session.get("owner") and request.scope["path"] != "/login":
            response = refuse(request)
    elif request.session.get("owner") or request.scope["path"] == "/login":
        response = await call_next(request)
    else:
        response = refuse(request)
    if request.scope["path"].startswith("/static/") and response.status_code in (200, 304):
        # Nothing private in here. Fonts never change; the browser asks again for styles.
        fonts = request.scope["path"].endswith(".woff2")
        response.headers["Cache-Control"] = "private, max-age=31536000" if fonts else "no-cache"
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def refuse(request: Request):
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/login", 303)
    return PlainTextResponse("Log in first.", 401)


router = APIRouter()


def login_page(request: Request, message: str = "", status: int = 200, headers=None):
    return templates.TemplateResponse(
        request, "login.html", {"message": message}, status_code=status, headers=headers)


@router.get("/login", response_class=HTMLResponse)
def show_login(request: Request, ok: bool = False):
    if request.session.get("owner"):
        return RedirectResponse("/", 303)
    if ok:  # the key was right a moment ago, but the cookie did not come back
        return login_page(
            request, "Your key was right, but this browser did not keep the login. Open "
            f"{right_address(request)} in Chrome, Edge or Firefox, with cookies allowed.")
    return login_page(request)


@router.post("/login")
def log_in(request: Request, access_key: Annotated[str, Form()] = ""):
    limiter: LoginLimiter = request.app.state.limiter
    wait = limiter.seconds_left()
    if wait:
        return login_page(request, f"Too many wrong keys. Try again in {wait} seconds.",
                          429, {"Retry-After": str(wait)})

    right_key = request.app.state.config.access_key
    # compare_digest takes the same time whether the first or last letter is wrong.
    if not hmac.compare_digest(access_key.strip().encode(), right_key.encode()):
        limiter.failed()
        return login_page(request, "That key is not right.", 401)

    limiter.succeeded()
    request.session["owner"] = True
    return RedirectResponse("/login?ok=1", 303)  # goes on to Today if the cookie was kept


@router.post("/logout")
def log_out(request: Request):
    request.session.clear()
    return RedirectResponse("/login", 303)
