"""The shelf, what papers asked, what if, and topics that stay weak."""

import pytest

from exam_desk import db
from tests.test_inbox import file_it, put
from tests.test_pages import words
from tests.test_questions import PLAIN, UNIT, save
from tests.test_today import LEAF, run, scheme, score

SHELF = "/courses/ex1-tea/shelf"


def test_the_shelf_sorts_papers_by_year_and_the_rest_by_unit(owner, example, config):
    for name, sort in (("CT1 2029.pdf", "paper"), ("CT1 2030.pdf", "paper"), ("old test.pdf", "paper"),
                       ("leaves.pptx", "slides"), ("syllabus.pdf", "syllabus")):
        put(config, name)
        file_it(owner, name, sort=sort)
    page = words(owner.get(SHELF))
    papers = page[page.index("Question papers"):page.index("Notes, slides")]
    assert papers.index("2030 CT1 2030") < papers.index("2029 CT1 2029") < papers.index("Year not known old test")
    assert "Unit 1: Leaves leaves" in page and "Slides" in page and "syllabus Unit 1" in page
    assert "Green, black and white tea" in page  # the syllabus text
    assert "/courses/ex1-tea/shelf" in owner.get("/courses/ex1-tea").text


def test_an_empty_shelf_says_what_to_do(owner, example):
    page = words(owner.get("/courses/ex1-elective/shelf"))
    assert "No papers yet" in page and "No syllabus text yet" in page


def test_links_keep_only_the_address(owner, example, config):
    link = {"title": "Past papers", "url": "https://example.org/papers"}
    assert owner.post("/courses/ex1-tea/links", data=link).status_code == 303
    owner.post("/courses/ex1-tea/links", data={**link, "title": "Papers"})
    assert run(config, "SELECT title, url FROM course_link") == [("Papers", "https://example.org/papers")]
    assert 'href="https://example.org/papers" rel="noreferrer"' in owner.get(SHELF).text
    for bad in ({"title": "", "url": link["url"]}, {"title": "x", "url": "javascript:alert(1)"}):
        assert owner.post("/courses/ex1-tea/links", data=bad).status_code == 400
    owner.post("/links/1/delete")
    assert run(config, "SELECT * FROM course_link") == []


# --- What papers asked

def paper(n, text="What is drying?", topic="Drying", marks=4):
    return (f"## Question\nunit: {UNIT}\ntopic: {topic}\nmarks: {marks}\nexam: FT-I\nyear: 20{n}\nfile: p{n}.pdf\n\n{text} {n}\n\n")


def test_nothing_is_said_about_fewer_than_three_papers(owner, example):
    save(owner, paper(28) + paper(29) + paper(29, "And why?"))
    assert "What these papers asked" not in words(owner.get(SHELF))


def test_topics_are_counted_by_paper_with_their_sources(owner, example):
    save(owner, paper(28) + paper(29) + paper(29, "And why?") + paper(30, "Which leaf?", "Kinds of leaf", 8)
         + PLAIN)  # no paper named, so it does not count
    page = words(owner.get(SHELF))
    assert "from 3 papers. It is history, not a prediction" in page
    assert "Drying Unit 1 2 of 3 Which p28.pdf; p29.pdf 12 Kinds of leaf Unit 1 1 of 3 Which p30.pdf 8" in page


# --- What if

def what_if(owner, config, **typed):
    ids = dict(run(config, "SELECT name, id FROM mark_component WHERE course_id = 'ex1-tea'"))
    return owner.get("/courses/ex1-tea/what-if", params={f"part-{ids[n.replace('_', ' ')]}": v for n, v in typed.items()})


def test_what_if_shows_both_and_saves_nothing(owner, example, config):
    scheme(owner)
    page = words(what_if(owner, config))
    assert "O 59 of 75" in page and "What if A+" not in page
    page = words(what_if(owner, config, **{"Unit test 1": "40"}))  # 5 of 25 marks lost
    assert "O 59 of 75 68 of 75" in page
    assert "O 59 of 75 Not possible" in words(what_if(owner, config, **{"Unit test 1": "20"}))
    assert run(config, "SELECT score FROM mark_component WHERE score IS NOT NULL") == []


def test_what_if_keeps_real_scores(owner, example, config):
    scheme(owner)
    score(owner, config, "40")
    page = words(what_if(owner, config, **{"Unit test 2": "50"}))
    assert "O 68 of 75 68 of 75" in page and "Unit test 1" not in page


@pytest.mark.parametrize("typed", ["51", "x", "-1"])
def test_what_if_names_impossible_scores(owner, example, config, typed):
    scheme(owner)
    assert what_if(owner, config, **{"Unit test 1": typed}).status_code == 400


def test_what_if_without_a_paper_or_a_scheme(owner, example, config):
    assert "no marking scheme yet" in words(owner.get("/courses/ex1-tea/what-if"))
    scheme(owner, "project")
    assert "At most 90 of 100: A+" in words(what_if(owner, config, Project="50"))


# --- Topics that stay weak

def weak_days(config, *days, topic=LEAF):
    with db.open_db(config.db_path) as con:
        con.executemany("INSERT INTO topic_check (topic_id, checked_on, result, minutes) VALUES (?, ?, 'weak', 20)",
                        [(topic, day) for day in days])


def test_after_three_weak_days_the_advice_changes(owner, example, config):
    weak_days(config, "2030-01-06", "2030-01-07")
    assert "three times" not in words(owner.get(f"/topics/{LEAF}"))
    weak_days(config, "2030-01-08")
    page = words(owner.get(f"/topics/{LEAF}"))
    assert "Weak three times in a row" in page and "worked example" in page and "Ask your faculty" in page
    assert "Weak three times in a row" in words(owner.get("/"))


def test_what_to_try_can_be_noted_and_removed(owner, example, config):
    weak_days(config, "2030-01-06", "2030-01-07", "2030-01-08")
    owner.post(f"/topics/{LEAF}/note", data={"body": "Ask about step 2 <b>"})
    page = owner.get(f"/topics/{LEAF}").text
    assert "Ask about step 2 &lt;b&gt;" in page and "Written on 10 January" in words(owner.get(f"/topics/{LEAF}"))
    owner.post(f"/topics/{LEAF}/note", data={"body": " "})
    assert run(config, "SELECT * FROM topic_note") == []
    assert owner.post("/topics/none/note", data={"body": "x"}).status_code == 404
