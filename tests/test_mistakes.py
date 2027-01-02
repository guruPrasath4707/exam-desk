"""Mistakes, tested topics, and the commands for preparing questions."""

import pytest

from exam_desk import __main__ as cli
from tests.test_attempts import GOOD, answer_picture, asked, attempt  # noqa: F401
from tests.test_pages import words
from tests.test_questions import ONE, PLAIN, UNIT, save
from tests.test_sitting import clock, desk  # noqa: F401
from tests.test_today import DRYING, LEAF, cell, rate


def answer(client, question=1, **data):
    place = attempt(client, question)
    client.post(f"{place}/submit")
    assert client.post(f"{place}/finish", data={"minutes": "5", **data}).status_code == 303


def test_mistakes_are_listed_by_course_and_reason_until_answered_fully(asked, config):  # noqa: F811
    assert "Nothing to try again" in words(asked.get("/mistakes"))
    save(asked, PLAIN)
    answer(asked, said="failed", reason="not known")
    answer(asked, 2, said="partial", reason="misread")
    page = words(asked.get("/mistakes"))
    assert "1 did not know it 1 misread the question" in page or "1 misread the question 1 did not know it" in page
    assert "Theory of Tea" in page and "Explain how this rack" in page and "What is drying?" in page
    assert "2 questions to try again" in words(asked.get("/courses"))
    answer(asked, **{k: v for k, v in GOOD.items() if k != "minutes"})
    page = words(asked.get("/mistakes"))
    assert "Explain how this rack" not in page and "What is drying?" in page


def test_the_mistakes_page_shows_no_answers(asked, config):  # noqa: F811
    answer(asked, said="failed", reason="not known")
    page = asked.get("/mistakes").text
    assert "Air moves" not in page and "Air enters" not in page and "rack-answer" not in page


def test_tested_and_self_rated_look_different(asked):  # noqa: F811
    rate(asked, LEAF)
    answer(asked, **{k: v for k, v in GOOD.items() if k != "minutes"})
    assert "2 of 2 solid (1 tested)" in " ".join(cell(asked).split())
    assert cell(asked).count('class="tested"') == 1 and cell(asked).count('class="solid"') == 1
    unit = words(asked.get(f"/units/{UNIT}"))
    assert "Kinds of leaf Solid, self-rated" in unit and "Drying Solid, tested" in unit
    assert "solid only by your own word" in words(asked.get(f"/topics/{LEAF}"))
    assert "solid only by your own word" not in words(asked.get(f"/topics/{DRYING}"))


@pytest.fixture
def run_cli(config, example, monkeypatch, capsys):
    monkeypatch.setattr(cli, "read_config", lambda: config)

    def run(*args):
        code = cli.main(list(args))
        out = capsys.readouterr()
        return code, out.out + out.err
    return run


def test_the_ids_command_lists_units_and_topics(run_cli):
    code, text = run_cli("ids")
    assert code == 0 and f"{UNIT}: Theory of Tea, unit 1, Leaves" in text and f"  {DRYING}: Drying" in text


def test_checking_a_questions_file_saves_nothing(run_cli, tmp_path, config):
    from tests.test_today import run

    file = tmp_path / "questions.md"
    file.write_text(ONE + PLAIN, encoding="utf8")
    code, text = run_cli("check-questions", str(file))
    assert code == 0 and "2 questions read, 0 problems, 1 without an answer" in text
    file.write_text(ONE.replace("marks: 8", "marks: x"), encoding="utf8")
    code, text = run_cli("check-questions", str(file))
    assert code == 1 and "marks must be a whole number" in text and "Traceback" not in text
    assert run(config, "SELECT * FROM question") == []


def test_the_example_in_the_guide_can_be_read():
    from pathlib import Path

    from exam_desk import questions

    guide = Path("docs/prepare-material.md").read_text(encoding="utf8")
    example = next(part for part in guide.split("```") if part.strip().startswith("## Question"))
    bank = questions.read_bank(example.strip("\n"), {UNIT: {"drying": DRYING}})
    assert bank.problems == [] and len(bank.questions) == 1
