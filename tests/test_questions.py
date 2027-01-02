"""The question bank: reading, importing and editing."""

import pytest

from exam_desk import questions
from tests.test_inbox import file_it, put
from tests.test_pages import words
from tests.test_today import DRYING, run

UNIT = "ex1-tea-u1"
TOPICS = {UNIT: {"drying": DRYING, DRYING: DRYING}, "ex1-tea-u2": {}}
ONE = f"""## Question
unit: {UNIT}
topic: Drying
type: problem
marks: 8
exam: FT-I
year: 2030
source: Class test paper
file: ct1-2030.pdf
page: 2

Explain how this rack dries the leaves.
![Side view of a rack](rack.png)

### Answer
Air moves **up** through each shelf.
![Arrows showing the air](rack-answer.png)

### Key points
- Air enters below
- Each shelf slows it
"""
PLAIN = f"## Question\nunit: {UNIT}\nmarks: 2\n\nWhat is drying?\n"


def pictures(config, *names):
    folder = config.sources_dir / "EX101T/unit-1"
    folder.mkdir(parents=True, exist_ok=True)
    for name in names or ("rack.png", "rack-answer.png"):
        (folder / name).write_bytes(b"\x89PNG " + name.encode())


def save(owner, text=ONE):
    return owner.post("/questions/import", data={"text": text})


# --- The format

def test_everything_in_a_question_is_read():
    bank = questions.read_bank(ONE, TOPICS)
    assert bank.problems == []
    q = bank.questions[0]
    assert (q.unit_id, q.topic_id, q.type, q.marks, q.exam, q.year, q.file, q.page) == (
        UNIT, DRYING, "problem", 8, "FT-I", 2030, "ct1-2030.pdf", "2")
    assert q.key_points == ("Air enters below", "Each shelf slows it")
    assert [(p.side, p.file) for p in q.pictures] == [("question", "rack.png"), ("answer", "rack-answer.png")]


def test_what_is_left_out_stays_missing():
    q = questions.read_bank(PLAIN, TOPICS).questions[0]
    assert (q.topic_id, q.type, q.exam, q.year, q.source, q.file, q.page, q.answer, q.key_points) == (
        None, None, None, None, None, None, None, None, ())


def test_several_questions_and_windows_line_ends():
    text = ("\ufeff" + PLAIN + ONE).replace("\n", "\r\n")
    assert [q.marks for q in questions.read_bank(text, TOPICS).questions] == [2, 8]


@pytest.mark.parametrize("old, new, problem", [
    (f"unit: {UNIT}", "unit: nowhere", "no unit nowhere"), (f"unit: {UNIT}\n", "", "unit is missing"),
    ("topic: Drying", "topic: Rolling", "not a topic"), ("type: problem", "type: essay", "not one of"),
    ("marks: 8", "marks: many", "whole number"), ("marks: 8\n", "", "marks are missing"),
    ("year: 2030", "year: 30", "year must"), ("page: 2", "page: two", "page must"),
    ("file: ct1-2030.pdf", "file: a/b.pdf", "without folders"), ("exam: FT-I", "author: me", "not a field"),
    ("![Side view of a rack]", "![]", "needs a description"), ("rack.png", "rack.svg", "png, jpg"),
    ("rack.png", "../rack.png", "png, jpg"), ("### Key points", "### Hints", "not one of"),
    ("- Air enters below", "Air enters below", "starts with -"),
    ("## Question\n", "Intro\n## Question\n", "starts with a line"),
    ("Explain how this rack dries the leaves.\n![Side view of a rack](rack.png)", "", "text is missing")])
def test_mistakes_are_named_with_their_line(old, new, problem):
    bank = questions.read_bank(ONE.replace(old, new), TOPICS)
    assert any(problem in p for p in bank.problems), bank.problems


# --- Importing

def test_the_preview_saves_nothing(owner, example, config):
    pictures(config)
    page = words(owner.post("/questions/import/preview", data={"text": ONE}))
    assert "Save 1 question" in page and "Theory of Tea, unit 1, Drying. 8 marks, problem" in page
    assert run(config, "SELECT * FROM question") == []


def test_importing_twice_adds_nothing(owner, example, config):
    pictures(config)
    assert save(owner).headers["location"] == "/questions/import?saved=1"
    assert save(owner, ONE.replace("Explain how", "explain  HOW")).headers["location"] == "/questions/import?saved=0"
    assert run(config, "SELECT unit_id, topic_id, type, file, page, status FROM question") == [
        (UNIT, DRYING, "problem", "ct1-2030.pdf", "2", "unchecked")]
    assert run(config, "SELECT count(*) FROM key_point") == [(2,)]


def test_a_question_whose_picture_is_missing_is_left_out(owner, example, config):
    pictures(config, "rack.png")
    page = words(owner.post("/questions/import/preview", data={"text": ONE + PLAIN}))
    assert "rack-answer.png is not in sources-private/EX101T/unit-1/" in page and "Save 1 question" in page
    save(owner, ONE + PLAIN)
    assert run(config, "SELECT body FROM question") == [("What is drying?",)]


def test_one_mistake_stops_the_whole_import(owner, example, config):
    assert save(owner, PLAIN + PLAIN.replace("marks: 2", "marks: x")).status_code == 400
    assert run(config, "SELECT * FROM question") == []


def test_the_inbox_finds_a_questions_file(owner, example, config):
    put(config, "questions-ct1.md", PLAIN)
    page = words(owner.get("/add"))
    assert "Questions to import" in page and "1 new question" in page
    assert file_it(owner, "questions-ct1.md").status_code == 303
    assert run(config, "SELECT body FROM question") == [("What is drying?",)]
    assert "not listed yet" not in words(owner.get(f"/units/{UNIT}"))


def test_the_inbox_waits_for_the_pictures(owner, example, config):
    file = put(config, "questions.md", ONE)
    assert "File the pictures first" in words(owner.get("/add"))
    assert file_it(owner, "questions.md").status_code == 400
    assert file.exists() and run(config, "SELECT * FROM question") == []


# --- Showing

def test_the_list_shows_no_answer(owner, example, config):
    pictures(config)
    save(owner)
    page = owner.get(f"/units/{UNIT}/questions")
    assert "Explain how this rack" in page.text and "FT-I, 2030, Class test paper. ct1-2030.pdf p. 2" in words(page)
    for secret in ("Air moves", "Air enters", "rack-answer", "Arrows"):
        assert secret not in page.text


def test_question_pictures_open_and_answer_pictures_do_not(owner, example, config):
    pictures(config)
    save(owner)
    ids = dict(run(config, "SELECT side, id FROM question_image"))
    shown = owner.get(f"/questions/images/{ids['question']}")
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/png"
    assert f'src="/questions/images/{ids["question"]}" alt="Side view of a rack"' in owner.get(f"/units/{UNIT}/questions").text
    assert owner.get(f"/questions/images/{ids['answer']}").status_code == 404


def test_typed_html_in_a_question_stays_text(owner, example):
    save(owner, PLAIN.replace("What is drying?", "<script>alert(1)</script> and $x^2$"))
    html = owner.get(f"/units/{UNIT}/questions").text
    assert "<script" not in html and "<math" in html


# --- Writing and editing one

FORM = {"body": "Name two leaves.", "marks": "2", "type": "short", "topic": DRYING, "answer": "Green, black",
        "key_points": "Green\n\nBlack", "status": "unchecked", "wrong_reason": ""}


def test_writing_editing_and_deleting_one(owner, example, config):
    assert owner.post(f"/units/{UNIT}/questions/new", data=FORM).status_code == 303
    assert "Green, black" in owner.get("/questions/1").text
    before = run(config, "SELECT id FROM key_point WHERE body = 'Green'")
    owner.post("/questions/1", data={**FORM, "key_points": "Green\nWhite", "status": "checked by me"})
    assert run(config, "SELECT body FROM key_point ORDER BY position") == [("Green",), ("White",)]
    assert run(config, "SELECT id FROM key_point WHERE body = 'Green'") == before
    assert owner.post("/questions/1/delete").status_code == 303
    assert run(config, "SELECT count(*) FROM key_point") == [(0,)]


@pytest.mark.parametrize("change", [{"body": ""}, {"marks": "0"}, {"topic": "elsewhere"}, {"status": "great"},
                                    {"body": "![x](gone.png)"}])
def test_a_wrong_form_saves_nothing(owner, example, config, change):
    assert owner.post(f"/units/{UNIT}/questions/new", data={**FORM, **change}).status_code == 400
    assert run(config, "SELECT * FROM question") == []


def test_a_question_marked_wrong_is_not_counted(owner, example, config):
    owner.post(f"/units/{UNIT}/questions/new", data=FORM)
    assert "1 question to practise" in words(owner.get(f"/units/{UNIT}"))
    owner.post("/questions/1", data={**FORM, "wrong_reason": "Misprint"})
    assert "No questions yet" in words(owner.get(f"/units/{UNIT}"))
    assert "Marked wrong (1)" in words(owner.get(f"/units/{UNIT}/questions"))


def test_unknown_questions_are_not_found(owner, example):
    for path in ("/questions/9", "/questions/images/9", "/units/none/questions"):
        assert owner.get(path).status_code == 404


def test_0006_also_runs_after_the_later_migrations(config, tmp_path):
    """The owner's database had 0007 and later ones before this file came."""
    import shutil

    from exam_desk import db
    early = tmp_path / "early"
    shutil.copytree(db.MIGRATIONS, early)
    (early / "0006_questions.sql").unlink()
    db.migrate(config.db_path, config.backup_dir, early)
    assert db.migrate(config.db_path, config.backup_dir) == ["0006_questions"]
    assert db.migrate(config.db_path, config.backup_dir) == []
