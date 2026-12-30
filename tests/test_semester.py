import pytest
import yaml

from exam_desk import db
from exam_desk.semester import SemesterError, load_semester_file

from tests.conftest import EXAMPLE


def example():
    with open(EXAMPLE, encoding="utf8") as f:
        return yaml.safe_load(f)


def load(config, data, tmp_path):
    path = tmp_path / "semester.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf8")
    with db.open_db(config.db_path) as con:
        return load_semester_file(con, path)


def rows(config, sql):
    with db.open_db(config.db_path) as con:
        return [tuple(r) for r in con.execute(sql)]


def test_loads_the_example(ready, tmp_path):
    report = load(ready, example(), tmp_path)
    assert rows(ready, "SELECT id FROM course ORDER BY position") == [
        ("ex1-tea",), ("ex1-elective",)]
    assert rows(ready, "SELECT id FROM topic ORDER BY position") == [
        ("ex1-tea-u1-t01",), ("ex1-tea-u1-t02",)]
    assert "ex1-tea" in report.added


def test_a_missing_code_stays_missing(ready, tmp_path):
    load(ready, example(), tmp_path)
    assert rows(ready, "SELECT code FROM course WHERE id = 'ex1-elective'") == [(None,)]


def test_loading_again_changes_nothing(ready, tmp_path):
    load(ready, example(), tmp_path)
    report = load(ready, example(), tmp_path)
    assert (report.added, report.changed, report.not_in_file) == ([], [], [])


def test_a_corrected_code_and_title_keep_the_same_ids(ready, tmp_path):
    load(ready, example(), tmp_path)
    data = example()
    data["courses"][0]["code"] = "EX999T"
    data["courses"][0]["units"][0]["title"] = "All about leaves"
    report = load(ready, data, tmp_path)
    assert report.changed == ["ex1-tea", "ex1-tea-u1"]
    assert rows(ready, "SELECT id, code FROM course WHERE code = 'EX999T'") == [
        ("ex1-tea", "EX999T")]


def test_something_removed_from_the_file_is_kept_and_reported(ready, tmp_path):
    load(ready, example(), tmp_path)
    data = example()
    del data["courses"][0]["units"][0]["topics"][1]
    report = load(ready, data, tmp_path)
    assert report.not_in_file == ["ex1-tea-u1-t02"]
    assert rows(ready, "SELECT count(*) FROM topic") == [(2,)]


def test_swapping_two_unit_numbers_works(ready, tmp_path):
    load(ready, example(), tmp_path)
    data = example()
    units = data["courses"][0]["units"]
    units[0]["number"], units[1]["number"] = 2, 1
    load(ready, data, tmp_path)
    assert rows(ready, "SELECT id FROM unit ORDER BY number") == [
        ("ex1-tea-u2",), ("ex1-tea-u1",)]


def break_duplicate_id(d):
    d["courses"][1]["id"] = "ex1-tea"


def break_missing_id(d):
    del d["courses"][0]["units"][0]["id"]


def break_missing_name(d):
    d["courses"][0]["name"] = None


def break_status(d):
    d["semester"]["status"] = "sometime"


def break_unknown_field(d):
    d["courses"][0]["credit"] = 4


def break_credits(d):
    d["courses"][0]["credits"] = "four"


def break_date(d):
    d["semester"]["starts"] = "soon"


def break_window_order(d):
    d["test_windows"][0]["ends"] = d["semester"]["starts"]


def break_window_date(d):
    d["test_windows"][0]["starts"] = None


@pytest.mark.parametrize("damage, message", [
    (break_duplicate_id, "ex1-tea"),
    (break_missing_id, "id"),
    (break_missing_name, "name"),
    (break_status, "status"),
    (break_unknown_field, "credit"),
    (break_credits, "credits"),
    (break_date, "starts"),
    (break_window_order, "ends before it starts"),
    (break_window_date, "starts"),
])
def test_a_wrong_file_is_refused_whole(ready, tmp_path, damage, message):
    data = example()
    damage(data)
    with pytest.raises(SemesterError, match=message):
        load(ready, data, tmp_path)
    assert rows(ready, "SELECT count(*) FROM course") == [(0,)]


def test_an_id_cannot_move_to_another_course(ready, tmp_path):
    load(ready, example(), tmp_path)
    data = example()
    unit = data["courses"][0]["units"].pop(1)
    data["courses"][1]["units"] = [unit]
    with pytest.raises(SemesterError, match="ex1-tea-u2"):
        load(ready, data, tmp_path)


@pytest.mark.parametrize("text", ["", "just words", "a: [1", "courses: 5"])
def test_a_file_that_is_not_a_semester_is_refused(ready, tmp_path, text):
    path = tmp_path / "bad.yaml"
    path.write_text(text, encoding="utf8")
    with pytest.raises(SemesterError):
        with db.open_db(ready.db_path) as con:
            load_semester_file(con, path)


def test_loading_again_keeps_the_started_switch(ready, tmp_path):
    load(ready, example(), tmp_path)
    assert rows(ready, "SELECT started FROM unit") == [(0,), (0,)]
    with db.open_db(ready.db_path) as con:
        con.execute("UPDATE unit SET started = 1 WHERE id = 'ex1-tea-u1'")
    data = example()
    data["courses"][0]["units"][0]["title"] = "New title"
    load(ready, data, tmp_path)
    assert rows(ready, "SELECT started, title FROM unit WHERE id = 'ex1-tea-u1'") == [
        (1, "New title")]


def test_test_dates_are_loaded_and_can_be_corrected(ready, tmp_path):
    from datetime import date

    load(ready, example(), tmp_path)
    assert rows(ready, "SELECT id, starts_on, ends_on, confirmed FROM test_window ORDER BY starts_on") == [
        ("ex1-test1", "2030-02-04", "2030-02-08", 0), ("ex1-final", "2030-05-06", None, 0)]
    data = example()
    data["test_windows"][1]["starts"] = date(2030, 5, 13)
    assert load(ready, data, tmp_path).changed == ["ex1-final"]


def test_a_file_without_test_dates_still_loads(ready, tmp_path):
    data = example()
    del data["test_windows"]
    load(ready, data, tmp_path)
    assert rows(ready, "SELECT count(*) FROM test_window") == [(0,)]


def test_removed_test_dates_are_reported(ready, tmp_path):
    load(ready, example(), tmp_path)
    data = example()
    del data["test_windows"][0]
    assert load(ready, data, tmp_path).not_in_file == ["ex1-test1"]


# --- What the file fills in once, so that a new semester needs no typing in the app

def filled():
    data = example()
    data["courses"][0]["scheme"] = {"kind": "theory", "tests": 2, "maximum": 50, "source": "Plan p. 3"}
    data["courses"][0]["tests"] = [{"window": "ex1-test1", "units": [1]}]
    return data


def test_the_file_can_bring_the_scheme_and_what_a_test_covers(ready, tmp_path):
    report = load(ready, filled(), tmp_path)
    assert rows(ready, "SELECT name, weight FROM mark_component ORDER BY position") == [
        ("Unit test 1", "25"), ("Unit test 2", "25"), ("CLA-2", "10"), ("Semester paper", "40")]
    assert rows(ready, "SELECT scheme_source FROM course WHERE id = 'ex1-tea'") == [("Plan p. 3",)]
    assert rows(ready, "SELECT window_id, unit_id FROM exam_unit") == [("ex1-test1", "ex1-tea-u1")]
    assert "ex1-tea scheme" in report.added and "ex1-tea ex1-test1" in report.added


def test_loading_again_never_changes_a_scheme_or_units_that_are_there(ready, tmp_path):
    load(ready, filled(), tmp_path)
    with db.open_db(ready.db_path) as con:
        con.execute("UPDATE mark_component SET score = '40' WHERE position = 1")
        con.execute("UPDATE exam_unit SET unit_id = 'ex1-tea-u2'")
    report = load(ready, filled(), tmp_path)
    assert (report.added, report.changed) == ([], [])
    assert rows(ready, "SELECT count(*), max(score) FROM mark_component") == [(4, "40")]
    assert rows(ready, "SELECT unit_id FROM exam_unit") == [("ex1-tea-u2",)]


@pytest.mark.parametrize("change, message", [
    (lambda c: c["scheme"].update(kind="magic"), "kind"),
    (lambda c: c["scheme"].update(tests=9), "tests"),
    (lambda c: c["scheme"].update(maximum=0), "maximum"),
    (lambda c: c["tests"][0].update(window="nope"), "nope"),
    (lambda c: c["tests"][0].update(units=[7]), "unit 7"),
    (lambda c: c["tests"].append(dict(c["tests"][0])), "twice"),
])
def test_a_wrong_scheme_or_test_is_refused_whole(ready, tmp_path, change, message):
    data = filled()
    change(data["courses"][0])
    with pytest.raises(SemesterError, match=message):
        load(ready, data, tmp_path)
    assert rows(ready, "SELECT count(*) FROM course") == [(0,)]
