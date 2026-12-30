import re
from datetime import date

import pytest

from exam_desk import backup, db
from tests.test_pages import words

UNIT = "/units/ex1-tea-u1"
DETAILS = {"source": "Class handout", "dated_on": "2030-01-05", "campus": "North",
           "faculty": "Dr Leaf", "topic_id": "ex1-tea-u1-t01"}
FOLDER = "EX101T/unit-1"


@pytest.fixture
def desk(owner, example):
    return owner


def rows(config, table):
    with db.open_db(config.db_path) as con:
        return [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY id")]


def upload(desk, name="Notes 1.pdf", content=b"%PDF-1.4 tea", **changes):
    return desk.post(f"{UNIT}/files", files=[("files", (name, content))], data={**DETAILS, **changes})


def put(config, name, content="x"):
    path = config.sources_dir / FOLDER / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf8")
    return path


# --- Files

def test_uploading_a_file(desk, config):
    response = upload(desk)
    assert response.status_code == 303 and response.headers["location"].startswith(UNIT)
    assert (config.sources_dir / FOLDER / "Notes 1.pdf").read_bytes() == b"%PDF-1.4 tea"
    [m] = rows(config, "material")
    assert (m["title"], m["path"], m["kind"], m["status"], m["source"], m["dated_on"]) == (
        "Notes 1", f"{FOLDER}/Notes 1.pdf", "file", "unchecked", "Class handout", "2030-01-05")
    page = words(desk.get(UNIT))
    assert "Notes 1" in page and "Unchecked" in page and "Class handout" in page


def test_several_files_at_once(desk, config):
    files = [("files", ("a.pdf", b"a")), ("files", ("b.jpg", b"b"))]
    assert desk.post(f"{UNIT}/files", files=files, data=DETAILS).status_code == 303
    assert [m["title"] for m in rows(config, "material")] == ["a", "b"]


@pytest.mark.parametrize("change, message", [
    ({"source": " "}, "Where is it from"), ({"dated_on": "yesterday"}, "date"),
    ({"topic_id": "ex1-tea-u2"}, "topic")])
def test_wrong_details_save_nothing(desk, config, change, message):
    response = upload(desk, **change)
    assert response.status_code == 400 and message in words(response)
    assert rows(config, "material") == [] and not (config.sources_dir / FOLDER).exists()


def test_no_file_chosen(desk, config):
    response = desk.post(f"{UNIT}/files", data=DETAILS)
    assert response.status_code == 400 and "Choose a file" in words(response)


def test_a_different_file_with_the_same_name_is_refused(desk, config):
    upload(desk)
    response = upload(desk, content=b"other")
    assert response.status_code == 400 and "already in this unit" in words(response)
    assert (config.sources_dir / FOLDER / "Notes 1.pdf").read_bytes() == b"%PDF-1.4 tea"
    assert len(rows(config, "material")) == 1


def test_the_same_file_again_is_not_listed_twice(desk, config):
    upload(desk)
    assert upload(desk).status_code == 303
    assert len(rows(config, "material")) == 1


def test_a_photo_can_get_another_name_when_you_say_so(desk, config):
    upload(desk, name="image.jpg", content=b"1")
    upload(desk, name="image.jpg", content=b"2", save_as="Page 2.jpg")
    assert (config.sources_dir / FOLDER / "Page 2.jpg").read_bytes() == b"2"


def test_a_harmful_file_name_is_refused(desk, config):
    response = upload(desk, save_as="../../evil.pdf")
    assert response.status_code == 400 and rows(config, "material") == []
    assert not (config.sources_dir.parent / "evil.pdf").exists()


def test_a_course_without_a_code_has_no_folder(desk, config):
    with db.open_db(config.db_path) as con:
        con.execute("UPDATE course SET code = NULL")
    assert "course code" in words(desk.get(f"{UNIT}/add"))
    assert upload(desk).status_code == 400


def test_files_in_the_folder_are_offered_and_added(desk, config):
    put(config, "a.pdf"), put(config, "scans/b.jpg"), put(config, "summary.md")
    assert "2 files in this unit's folder are not listed yet" in words(desk.get(UNIT))
    page = words(desk.get(f"{UNIT}/add"))
    assert "a.pdf" in page and "scans/b.jpg" in page and "summary.md" not in page
    response = desk.post(f"{UNIT}/found", data={**DETAILS, "path": [f"{FOLDER}/a.pdf"]})
    assert response.status_code == 303
    assert [m["path"] for m in rows(config, "material")] == [f"{FOLDER}/a.pdf"]
    assert "1 file in this unit's folder is not listed yet" in words(desk.get(UNIT))


@pytest.mark.parametrize("path", ["../../data/exam_desk.db", "EX101T/unit-2/x.pdf", "none.pdf"])
def test_only_files_really_found_can_be_added(desk, config, path):
    put(config, "a.pdf")
    assert desk.post(f"{UNIT}/found", data={**DETAILS, "path": [path]}).status_code == 409
    assert rows(config, "material") == []


def test_opening_a_file(desk, config):
    upload(desk)
    response = desk.get("/files/1")
    assert response.content == b"%PDF-1.4 tea" and response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert response.headers["cache-control"] == "no-store"


def test_a_web_page_file_is_only_downloaded(desk, config):
    upload(desk, name="page.html", content=b"<script>alert(1)</script>")
    response = desk.get("/files/1")
    assert response.headers["content-disposition"].startswith("attachment")
    assert "html" not in response.headers["content-type"]


def test_files_need_a_login(desk, config, visitor):
    upload(desk)
    visitor.post("/logout")
    response = visitor.get("/files/1")
    assert response.status_code == 401 and b"tea" not in response.content


def test_a_file_that_is_gone_is_shown_as_missing(desk, config):
    upload(desk)
    (config.sources_dir / FOLDER / "Notes 1.pdf").unlink()
    assert "File not found" in words(desk.get(UNIT)) and desk.get("/files/1").status_code == 404


def test_a_moved_file_is_found_again(desk, config):
    """For example when the course code, and so the folder, was corrected."""
    upload(desk)
    with db.open_db(config.db_path) as con:
        con.execute("UPDATE course SET code = 'EX999T' WHERE id = 'ex1-tea'")
    (config.sources_dir / "EX101T").rename(config.sources_dir / "EX999T")
    assert "File not found" not in words(desk.get(UNIT))
    assert rows(config, "material")[0]["path"] == "EX999T/unit-1/Notes 1.pdf"
    assert desk.get("/files/1").status_code == 200


def test_uploaded_files_are_in_the_backup(desk, config):
    upload(desk)
    backup.backup_now(config)
    copy = config.backup_dir / "files" / "current" / "sources-private" / FOLDER / "Notes 1.pdf"
    assert copy.read_bytes() == b"%PDF-1.4 tea"


# --- Links

def test_adding_a_link(desk, config):
    data = {**DETAILS, "url": "https://visualgo.net/en", "title": "Sorting", "kind": "visual"}
    assert desk.post(f"{UNIT}/links", data=data).status_code == 303
    html = desk.get(UNIT).text
    assert 'href="https://visualgo.net/en"' in html and 'rel="noreferrer"' in html
    assert "<iframe" not in html and "<embed" not in html


@pytest.mark.parametrize("change", [{"url": "javascript:alert(1)"}, {"title": ""}, {"kind": "file"},
                                    {"source": ""}])
def test_a_wrong_link_is_refused(desk, config, change):
    data = {**DETAILS, "url": "https://visualgo.net/en", "title": "Sorting", "kind": "visual", **change}
    assert desk.post(f"{UNIT}/links", data=data).status_code == 400
    assert rows(config, "material") == []


# --- Changing and deleting

def edit(**changes):
    return {**DETAILS, "title": "Notes 1", "status": "checked by me", "wrong_reason": "", **changes}


def test_editing_details_and_status(desk, config):
    upload(desk)
    assert desk.post("/materials/1", data=edit(title="Better title")).status_code == 303
    page = words(desk.get(UNIT))
    assert "Better title" in page and "Checked by me" in page
    assert (config.sources_dir / FOLDER / "Notes 1.pdf").exists()  # the file keeps its name
    for wrong in ({"title": ""}, {"status": "sure"}, {"topic_id": "nowhere"}):
        assert desk.post("/materials/1", data=edit(**wrong)).status_code == 400


def test_a_wrong_item_is_hidden_until_fixed(desk, config):
    upload(desk)
    desk.post("/materials/1", data=edit(wrong_reason="Formula on page 2 is wrong"))
    html = desk.get(UNIT).text
    listed, hidden = html.split("Marked wrong", 1)
    assert "Notes 1" not in listed and "Formula on page 2 is wrong" in hidden
    assert "1 file" not in words(desk.get("/courses/ex1-tea"))
    desk.post("/materials/1", data=edit())
    assert "Marked wrong" not in desk.get(UNIT).text


def test_deleting_asks_first_and_then_deletes_the_file(desk, config):
    upload(desk)
    page = desk.get("/materials/1/delete")
    assert "Notes 1.pdf" in words(page) and (config.sources_dir / FOLDER / "Notes 1.pdf").exists()
    assert desk.post("/materials/1/delete").status_code == 303
    assert not (config.sources_dir / FOLDER / "Notes 1.pdf").exists()
    assert rows(config, "material") == []


def test_a_file_that_cannot_be_deleted_stays_listed(desk, config, monkeypatch):
    upload(desk)

    def refuse(self, missing_ok=False):
        raise PermissionError(13, "The file is open")

    monkeypatch.setattr("pathlib.Path.unlink", refuse)
    response = desk.post("/materials/1/delete")
    assert response.status_code == 400 and "The file is open" in words(response)
    assert len(rows(config, "material")) == 1


# --- Summaries

TEXT = """# Summary
## ex1-tea-u1-t01
Green tea is **not** rolled, $\\frac{a}{b}$. [Notes 1.pdf p. 2]

Black tea is. [Notes 1.pdf p. 3]

# Formulas
$$x^2$$ [other.pdf p. 1]

# Missing
- Past questions about drying
"""


def bring_in(desk, text=TEXT):
    return desk.post(f"{UNIT}/import", data={"text": text})


def test_preview_saves_nothing_and_shows_what_would_happen(desk, config):
    upload(desk)
    page = desk.post(f"{UNIT}/import/preview", data={"text": TEXT})
    assert page.status_code == 200 and rows(config, "note_point") == []
    text = words(page)
    assert "Save 3 points" in text and "other.pdf" in text and "not in this unit" in text
    assert "<math" in page.text and "<strong>not</strong>" in page.text


def test_importing_points(desk, config):
    upload(desk)
    assert bring_in(desk).status_code == 303
    points = rows(config, "note_point")
    assert [(p["kind"], p["topic_id"], p["page"], p["status"]) for p in points] == [
        ("summary", "ex1-tea-u1-t01", "2", "unchecked"), ("summary", "ex1-tea-u1-t01", "3", "unchecked"),
        ("formula", None, "1", "unchecked")]
    page = desk.get(f"{UNIT}/notes")
    assert "<math" in page.text and 'href="/files/1#page=2"' in page.text
    assert "other.pdf p. 1" in words(page) and "File not found" in words(page)
    assert "3 notes" in words(desk.get("/courses/ex1-tea"))
    assert "Past questions about drying" in words(desk.get(UNIT))


def test_importing_the_same_text_twice_adds_nothing(desk, config):
    bring_in(desk)
    again = desk.post(f"{UNIT}/import/preview", data={"text": TEXT.replace("Black tea", "black  TEA")})
    assert "Nothing new" in words(again)
    bring_in(desk)
    assert len(rows(config, "note_point")) == 3 and len(rows(config, "missing_item")) == 1


def test_a_text_with_a_problem_is_refused_whole(desk, config):
    bad = TEXT + "\n# Summary\nNo source."
    for path in ("import", "import/preview"):
        response = desk.post(f"{UNIT}/{path}", data={"text": bad})
        assert response.status_code == 400 and "does not end in a source" in words(response)
        assert "No source." in response.text  # what you typed is still there
    assert rows(config, "note_point") == []


def test_a_formula_problem_is_shown_in_the_preview(desk):
    page = desk.post(f"{UNIT}/import/preview", data={"text": "# Summary\n$\\nosuch$ [a.pdf p. 1]"})
    assert page.status_code == 200 and "cannot be shown" in words(page)


def test_a_text_file_in_the_folder_can_be_previewed(desk, config):
    put(config, "summary unit 1.md", TEXT)
    assert "summary unit 1.md" in words(desk.get(f"{UNIT}/import"))
    page = desk.post(f"{UNIT}/import/preview", data={"file": f"{FOLDER}/summary unit 1.md"})
    assert "Save 3 points" in words(page)
    assert desk.post(f"{UNIT}/import/preview", data={"file": "../x.md"}).status_code == 409


# --- Checking points

def test_checking_a_point(desk, config):
    bring_in(desk)
    assert "0 of 3 checked" in words(desk.get(f"{UNIT}/notes"))
    response = desk.post("/points/1/check")
    assert response.status_code == 303 and response.headers["location"] == f"{UNIT}/notes#point-1"
    assert "1 of 3 checked" in words(desk.get(f"{UNIT}/notes"))
    only = words(desk.get(f"{UNIT}/notes?show=checked"))
    assert "Green tea" in only and "Black tea" not in only


def test_a_wrong_point_is_hidden_until_fixed(desk, config):
    bring_in(desk)
    data = {"body": "Black tea is.", "file": "Notes 1.pdf", "page": "3", "topic_id": "",
            "status": "unchecked", "wrong_reason": "Not on page 3"}
    assert desk.post("/points/2", data=data).status_code == 303
    listed, hidden = desk.get(f"{UNIT}/notes").text.split("Marked wrong", 1)
    assert "Black tea" not in listed and "Not on page 3" in hidden
    assert "2 notes" in words(desk.get("/courses/ex1-tea"))


@pytest.mark.parametrize("change", [{"body": " "}, {"file": ""}, {"page": "x"}, {"status": "sure"},
                                    {"topic_id": "nowhere"}, {"body": "![x](y.png)"}])
def test_a_point_never_loses_its_source(desk, config, change):
    bring_in(desk)
    before = rows(config, "note_point")
    data = {"body": "Text", "file": "a.pdf", "page": "3", "topic_id": "", "status": "unchecked",
            "wrong_reason": "", **change}
    assert desk.post("/points/2", data=data).status_code == 400
    assert rows(config, "note_point") == before


def test_deleting_a_point(desk, config):
    bring_in(desk)
    assert "Green tea" in words(desk.get("/points/1"))
    assert desk.post("/points/1/delete").status_code == 303
    assert [p["id"] for p in rows(config, "note_point")] == [2, 3]


# --- What is missing

def test_the_unit_lists_what_is_missing(desk, config):
    page = words(desk.get(UNIT))
    for text in ("No summary", "No formula sheet", "No files or links", "No questions"):
        assert text in page
    upload(desk)
    bring_in(desk)
    page = words(desk.get(UNIT))
    assert "No summary" not in page and "No files or links" not in page
    assert "3 notes not checked" in page and "1 of 2 topics have no notes" in page


def test_adding_and_settling_a_missing_item(desk, config):
    desk.post(f"{UNIT}/missing", data={"text": "Ask for slides"})
    assert "Ask for slides" in words(desk.get(UNIT))
    assert desk.post(f"{UNIT}/missing", data={"text": " "}).status_code == 400
    desk.post("/missing/1/done")
    assert "Ask for slides" not in words(desk.get(UNIT))
    assert rows(config, "missing_item")[0]["done_on"] == "2030-01-10"


@pytest.mark.parametrize("path", [
    "/units/none/add", "/units/none/notes", "/units/none/import", "/materials/9", "/materials/9/delete",
    "/files/9", "/points/9"])
def test_unknown_things_are_not_found(owner, path):
    assert owner.get(path).status_code == 404


@pytest.mark.parametrize("path", [
    "/units/none/files", "/units/none/links", "/units/none/found", "/units/none/import",
    "/units/none/import/preview", "/units/none/missing", "/materials/9", "/materials/9/delete",
    "/points/9", "/points/9/check", "/points/9/delete", "/missing/9/done"])
def test_nothing_is_saved_for_unknown_things(owner, path):
    assert owner.post(path, data={"text": "x"}).status_code == 404


def test_the_new_pages_have_labels(desk, config):
    upload(desk)
    bring_in(desk)
    put(config, "new.pdf")
    for path in (UNIT, f"{UNIT}/add", f"{UNIT}/notes", f"{UNIT}/import", "/materials/1", "/points/1",
                 "/materials/1/delete"):
        html = desk.get(path).text
        assert html.count("<h1") == 1 and "<script" not in html, path
        ids = re.findall(r'<(?:input|select|textarea)[^>]* id="([^"]+)"', html)
        assert len(ids) == len(set(ids)), path
        for field in ids:
            assert f'for="{field}"' in html, (path, field)
        assert all(' id="' in f or 'type="hidden"' in f
                   for f in re.findall(r"<(?:input|select|textarea)[^>]*>", html)), path
