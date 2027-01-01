import re
from dataclasses import replace

import pytest

LOGIN = {"access_key": "right-key"}
WRONG = {"access_key": "wrong-key"}


def all_routes(routes):
    """Every route, including those inside included routers."""
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from all_routes(inner.routes)
        else:
            yield route


def refused(response):
    return response.status_code == 401 or (
        response.status_code == 303 and response.headers["location"] == "/login")


def test_the_route_list_is_complete(visitor):
    # Guards the next test: if a library update hides routes, this fails.
    paths = {route.path for route in all_routes(visitor.app.routes)}
    assert {"/", "/courses", "/courses/{course_id}", "/units/{unit_id}",
            "/units/{unit_id}/started", "/backup", "/marks", "/marks/grades",
            "/marks/semesters", "/marks/semesters/{number}/delete", "/courses/{course_id}/marks",
            "/courses/{course_id}/scheme", "/courses/{course_id}/scheme/start",
            "/courses/{course_id}/attendance", "/files/{material_id}",
            "/units/{unit_id}/files", "/materials/{material_id}/delete", "/points/{point_id}/check",
            "/backup/export.json", "/static", "/login"} <= paths


def test_every_page_and_file_refuses_a_logged_out_request(visitor, example):
    for route in all_routes(visitor.app.routes):
        path = route.path.replace("{course_id}", "ex1-tea").replace("{unit_id}", "ex1-tea-u1")
        path = re.sub(r"\{\w+\}", "1", path)
        if path == "/login":
            continue
        if path == "/static":
            path = "/static/style.css"
        for method in getattr(route, "methods", None) or {"GET"}:
            for accept in ("text/html", "*/*"):
                response = visitor.request(method, path, headers={"Accept": accept})
                assert refused(response), f"{method} {path} gave {response.status_code}"
                assert "Theory of Tea" not in response.text


@pytest.mark.parametrize("path", ["/nothing-here", "/docs", "/openapi.json", "/login/x", "//login"])
def test_unknown_addresses_are_refused_too(visitor, path):
    assert refused(visitor.get(path))


def test_a_new_page_is_locked_without_doing_anything(visitor):
    visitor.app.add_api_route("/brand-new", lambda: "secret", methods=["GET"])
    assert refused(visitor.get("/brand-new"))


def test_the_automatic_api_pages_are_off(owner):
    assert owner.get("/docs").status_code == 404
    assert owner.get("/openapi.json").status_code == 404


def test_the_right_key_opens_the_app(visitor):
    response = visitor.post("/login", data=LOGIN)
    assert response.status_code == 303 and response.headers["location"] == "/login?ok=1"
    assert visitor.get("/login?ok=1").headers["location"] == "/"
    assert visitor.get("/").status_code == 200


def test_spaces_around_the_key_do_not_matter(visitor):
    # The key in .env is trimmed, and a paste often brings a space along.
    assert visitor.post("/login", data={"access_key": " right-key \n"}).status_code == 303


def test_it_says_so_when_the_browser_does_not_keep_the_login(visitor):
    visitor.post("/login", data=LOGIN)
    visitor.cookies.clear()
    page = visitor.get("/login?ok=1", headers={"Host": "127.0.0.1:8123"}).text
    assert "Your key was right" in page and "http://localhost:8123" in page
    phone = visitor.get("/login?ok=1", headers={"Host": "desk.tail1234.ts.net"}).text
    assert "https://desk.tail1234.ts.net" in phone
    assert "Your key was right" not in visitor.get("/login").text


def test_inside_another_page_it_says_where_to_open_it(visitor, owner):
    for client in (visitor, owner):
        response = client.post("/login", data=LOGIN, headers={"Origin": "null"})
        assert response.status_code == 403 and "in its own tab: http://localhost" in response.text


@pytest.mark.parametrize("data", [WRONG, {}, {"access_key": ""}, {"access_key": "ключ"}])
def test_a_wrong_key_does_not(visitor, data):
    assert visitor.post("/login", data=data).status_code == 401
    assert refused(visitor.get("/"))


def test_the_cookie_is_protected(visitor):
    cookie = visitor.post("/login", data=LOGIN).headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert "right-key" not in cookie


def test_a_changed_cookie_is_refused(owner):
    value = owner.cookies["session"]
    owner.cookies.clear()
    owner.cookies.set("session", "x" + value)
    assert refused(owner.get("/"))


def test_changing_the_access_key_logs_out_old_cookies(owner, config, make_client):
    value = owner.cookies["session"]
    other = make_client(replace(config, access_key="new-key"))
    other.cookies.set("session", value)
    assert refused(other.get("/"))


def test_logging_out(owner):
    assert owner.post("/logout").status_code == 303
    assert refused(owner.get("/"))


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_wrong_keys_are_slowed_down(make_client):
    clock = Clock()
    visitor = make_client(clock=clock)
    for _ in range(5):
        assert visitor.post("/login", data=WRONG).status_code == 401
    # Now even the right key has to wait.
    response = visitor.post("/login", data=LOGIN)
    assert response.status_code == 429 and response.headers["retry-after"] == "30"
    clock.now += 31
    assert visitor.post("/login", data=LOGIN).status_code == 303


def test_the_wait_doubles_up_to_15_minutes(make_client):
    clock = Clock()
    visitor = make_client(clock=clock)
    for _ in range(4):
        visitor.post("/login", data=WRONG)
    waits = []
    for _ in range(7):
        assert visitor.post("/login", data=WRONG).status_code == 401
        waits.append(int(visitor.post("/login", data=WRONG).headers["retry-after"]))
        clock.now += waits[-1] + 1
    assert waits == [30, 60, 120, 240, 480, 900, 900]


def test_a_right_key_clears_the_count(make_client):
    visitor = make_client(clock=Clock())
    for _ in range(3):
        for _ in range(4):
            assert visitor.post("/login", data=WRONG).status_code == 401
        assert visitor.post("/login", data=LOGIN).status_code == 303


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost.evil.example"])
def test_forms_from_other_sites_are_refused(owner, origin):
    assert owner.post("/logout", headers={"Origin": origin}).status_code == 403
    assert owner.get("/").status_code == 200


def test_a_form_without_an_origin_is_refused(owner):
    del owner.headers["Origin"]
    assert owner.post("/logout").status_code == 403


def test_an_unknown_host_name_is_refused(visitor):
    assert visitor.get("/login", headers={"Host": "evil.example"}).status_code == 400


def test_the_tailscale_name_works(visitor):
    headers = {"Host": "desk.tail1234.ts.net", "Origin": "https://desk.tail1234.ts.net"}
    assert visitor.post("/login", data=LOGIN, headers=headers).status_code == 303


def test_private_pages_are_not_kept_by_the_browser(owner):
    headers = owner.get("/").headers
    assert headers["cache-control"] == "no-store"
    assert "default-src 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
