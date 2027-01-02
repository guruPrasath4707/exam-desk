"""The inbox: guessing where files belong, and filing them after confirming."""

import os

import pytest

from exam_desk import backup, inbox, library
from tests.test_pages import words
from tests.test_today import DRYING, run

COURSES = [
    inbox.Course("x1-alg", "EX201J", "Design of Good Algorithms", [
        inbox.Unit("alg1", 1, "Sorting", [("t1", "Merge sort"), ("t2", "Quick sort")]),
        inbox.Unit("alg3", 3, "Greedy methods", [("t3", "Huffman coding"), ("t4", "Fractional knapsack")])]),
    inbox.Course("x1-dbms", "EX205J", "Database Management Systems", [
        inbox.Unit("db1", 1, "Relational model", [("t5", "Keys")]),
        inbox.Unit("db3", 3, "Normal forms", [("t6", "Third normal form")])]),
]


@pytest.mark.parametrize("name, unit, topic", [
    ("EX201J unit 3.pdf", "alg3", None),
    ("ex201j_Unit-III_notes.pdf", "alg3", None),
    ("DBMS U3 slides.pptx", "db3", None),
    ("dbms-module-1.pdf", "db1", None),
    ("DGA huffman coding.pdf", "alg3", "t3"),        # the initials, and a topic
    ("Algorithms merge sort.jpg", "alg1", "t1"),
    ("EX205J/unit 3/photo.jpg", "db3", None),       # the folder says it
    ("fractional knapsack worked.pdf", "alg3", "t4"),  # no course, but the topic is clear
    ("IMG_2041.jpg", None, None),
    ("unit 3.pdf", None, None),                      # which course?
    ("dbms notes.pdf", None, None),                  # which unit?
    ("dbms unit 7.pdf", None, None),
])
def test_a_guess_names_the_unit_or_says_nothing(name, unit, topic):
    found = inbox.guess(name, "", COURSES)
    assert (found.unit, found.topic) == (unit, topic)


def test_a_guess_gives_its_reason():
    assert inbox.guess("DBMS U3.pdf", "", COURSES).why == "It says DBMS and unit 3"
    assert "no unit 7" in inbox.guess("dbms unit 7.pdf", "", COURSES).why


def test_it_is_only_sure_when_the_name_gives_the_course_and_nothing_disagrees():
    assert inbox.guess("dbms unit 3.pdf", "", COURSES).sure
    assert not inbox.guess("huffman coding.pdf", "", COURSES).sure
    clash = inbox.guess("dbms unit 1 third normal form.pdf", "", COURSES)
    assert clash.unit == "db1" and not clash.sure and "is in unit 3" in clash.why
    # Seen with a real course list: "problems" alone once matched the topic "Toy problems".
    assert inbox.guess("queue problems.pdf", "", [inbox.Course("x", "", "Search", [
        inbox.Unit("s1", 1, "Agents", [("t", "Toy problems")])])]).unit is None


def test_headings_of_a_text_help():
    assert inbox.guess("notes.md", "Huffman coding", COURSES).unit == "alg3"


@pytest.mark.parametrize("name, sort", [
    ("CT1 DAA 2024 QP.pdf", "paper"), ("FT-I question paper.pdf", "paper"), ("dbms_test2.pdf", "paper"),
    ("DAA unit 2.pptx", "slides"), ("AI syllabus notes.pdf", "syllabus"), ("handwritten unit 3.jpg", "notes"),
    ("er model.pdf", ""), ("testing.pdf", ""), ("IMG_2041.jpg", "")])
def test_the_name_may_say_what_it_is(name, sort):
    assert inbox.guess_sort(name) == sort


def test_what_it_is_is_saved_as_confirmed(owner, example, config):
    put(config, "EX101T CT1 paper.pdf")
    page = owner.get("/add").text
    assert '<option value="paper" selected>' in page
    file_it(owner, "EX101T CT1 paper.pdf", sort="notes")  # corrected by the owner
    assert run(config, "SELECT sort FROM material") == [("notes",)]
    put(config, "b.pdf")
    assert file_it(owner, "b.pdf", sort="nonsense").status_code == 400


def test_a_copy_that_differs_is_not_trusted(config, monkeypatch):
    file = put(config, "a.pdf")
    monkeypatch.setattr(library, "fingerprint", lambda f: str(f))
    with pytest.raises(library.LibraryError):
        library.file_away(config.sources_dir, "a.pdf", "EX101T/unit-1")
    assert file.exists() and list((config.sources_dir / "EX101T/unit-1").iterdir()) == []


def test_confirming_twice_files_it_once(owner, example, config):
    put(config, "a.pdf")
    file_it(owner, "a.pdf")
    assert file_it(owner, "a.pdf").headers["location"] == "/add"
    assert run(config, "SELECT count(*) FROM material") == [(1,)]


def put(config, name, content="x"):
    file = config.sources_dir / "inbox" / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf8")
    return file


def file_it(owner, *names, unit="ex1-tea-u1", source="class", sort=""):
    return owner.post("/add", data={"path": list(names), "source": source, **{f"unit-{n}": unit for n in names},
                                    **{f"sort-{n}": sort for n in names}})


def test_nothing_moves_until_it_is_confirmed(owner, example, config):
    file = put(config, "EX101T unit 1 leaves.pdf")
    assert "1 file waits in the inbox" in words(owner.get("/"))
    page = owner.get("/add")
    assert "It says EX101T and unit 1" in words(page) and " checked" in page.text
    assert file.exists() and run(config, "SELECT count(*) FROM material") == [(0,)]


def test_confirming_files_it_under_its_own_name(owner, example, config):
    file = put(config, "EX101T drying.pdf")
    assert file_it(owner, file.name).headers["location"] == "/add?filed=1"
    assert not file.exists()
    assert (config.sources_dir / "EX101T/unit-1/EX101T drying.pdf").read_text() == "x"
    assert run(config, "SELECT unit_id, topic_id, title, source FROM material") == [
        ("ex1-tea-u1", DRYING, "EX101T drying", "class")]
    assert "wait" not in words(owner.get("/")) and "1 file filed" in words(owner.get("/add?filed=1"))


def test_another_unit_than_the_guess_drops_the_guessed_topic(owner, example, config):
    put(config, "EX101T drying.pdf")
    file_it(owner, "EX101T drying.pdf", unit="ex1-tea-u2")
    assert run(config, "SELECT unit_id, topic_id FROM material") == [("ex1-tea-u2", None)]


def test_notes_are_read_first_and_imported_when_confirmed(owner, example, config):
    put(config, "tea summary.md", "# Summary\n\n## Drying\nIt stops the leaf. [tea.pdf p. 2]\n")
    assert "1 new point" in words(owner.get("/add"))
    assert file_it(owner, "tea summary.md").status_code == 303
    assert run(config, "SELECT topic_id, body, status FROM note_point") == [
        (DRYING, "It stops the leaf.", "unchecked")]
    assert "not listed yet" not in words(owner.get("/units/ex1-tea-u1"))


def test_notes_with_a_mistake_stay_in_the_drop_folder(owner, example, config):
    file = put(config, "summary.md", "# Summary\n\n## Drying\nNo source here.\n")
    assert "does not end in a source" in words(owner.get("/add"))
    assert file_it(owner, "summary.md").status_code == 400
    assert file.exists() and run(config, "SELECT count(*) FROM note_point") == [(0,)]


def test_a_different_file_with_that_name_is_never_replaced(owner, example, config):
    put(config, "a.pdf", "first")
    file_it(owner, "a.pdf")
    second = put(config, "a.pdf", "second")
    response = file_it(owner, "a.pdf")
    assert response.status_code == 400 and "Nothing was replaced" in words(response)
    assert second.read_text() == "second"
    assert (config.sources_dir / "EX101T/unit-1/a.pdf").read_text() == "first"


def test_different_files_with_equal_size_and_time_are_not_mixed_up(config):
    """Windows gives files written close together the same time. Once, the new one was deleted."""
    def dropped(content):
        file = put(config, "a.pdf", content)
        os.utime(file, ns=(10**18, 10**18))
        return file

    for content in ("one", "one"):  # filed, then the same again: the comparison is used once
        dropped(content)
        library.file_away(config.sources_dir, "a.pdf", "EX101T/unit-1")
    new = dropped("two")
    with pytest.raises(library.LibraryError, match="Nothing was replaced"):
        library.file_away(config.sources_dir, "a.pdf", "EX101T/unit-1")
    assert new.read_text() == "two"
    assert (config.sources_dir / "EX101T/unit-1/a.pdf").read_text() == "one"


def test_one_problem_does_not_stop_the_other_files(owner, example, config):
    put(config, "a.pdf"), put(config, "b.pdf")
    response = owner.post("/add", data={"path": ["a.pdf", "b.pdf"], "source": "class", "unit-a.pdf": "ex1-tea-u1"})
    assert response.status_code == 400 and "Choose a unit for b.pdf" in words(response)
    assert run(config, "SELECT title FROM material") == [("a",)]


@pytest.mark.parametrize("data, status", [
    ({"source": "class"}, 400), ({"path": "a.pdf"}, 400),
    ({"path": "../secret.pdf", "source": "class"}, 409), ({"path": "gone.pdf", "source": "class"}, 409)])
def test_wrong_requests_move_nothing(owner, example, config, data, status):
    (config.sources_dir).mkdir(exist_ok=True)
    (config.sources_dir / "secret.pdf").write_text("s")
    file = put(config, "a.pdf")
    assert owner.post("/add", data=data).status_code == status
    assert file.exists() and (config.sources_dir / "secret.pdf").exists()


def test_files_can_come_from_the_phone(owner, example, config):
    response = owner.post("/add/files", files=[("files", ("photo.jpg", b"jpg"))])
    assert response.status_code == 303 and library.waiting(config.sources_dir) == ["photo.jpg"]
    assert owner.post("/add/files", files=[("files", ("../x.jpg", b"jpg"))]).status_code in (303, 400)
    assert not (config.sources_dir / "x.jpg").exists()
    assert owner.post("/add/files").status_code == 400


def test_an_empty_folder_says_what_to_do(owner, example):
    assert "The inbox is empty" in words(owner.get("/add"))


def test_filing_many_files_is_not_taken_for_an_accident(ready, today):
    """Files that vanish all at once give a warning. Leaving the inbox is not vanishing."""
    for n in range(5):
        put(ready, f"{n}.pdf", str(n))
    assert backup.copy_files(ready, ready.backup_dir, today) == []
    for n in range(5):
        library.file_away(ready.sources_dir, f"{n}.pdf", "EX101T/unit-1")
    assert backup.copy_files(ready, ready.backup_dir, today) == []
    current = ready.backup_dir / "files/current/sources-private"
    assert len(list((current / "EX101T/unit-1").iterdir())) == 5
    assert not (ready.backup_dir / "files/kept.json").exists()
