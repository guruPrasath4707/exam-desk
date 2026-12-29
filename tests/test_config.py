import pytest

from exam_desk.config import ConfigError, load_config

GOOD = {"EXAM_DESK_ACCESS_KEY": "key", "EXAM_DESK_SESSION_SECRET": "secret"}


@pytest.mark.parametrize("name", list(GOOD))
@pytest.mark.parametrize("value", [None, "", "   "])
def test_refuses_to_start_without_a_secret(tmp_path, name, value):
    env = {**GOOD, name: value}
    if value is None:
        del env[name]
    with pytest.raises(ConfigError, match=name):
        load_config(env, tmp_path)


def test_relative_database_path_is_inside_the_project(tmp_path):
    config = load_config({**GOOD, "EXAM_DESK_DB_PATH": "data/x.db"}, tmp_path)
    assert config.db_path == tmp_path / "data" / "x.db"


def test_database_path_has_a_default(tmp_path):
    assert load_config(GOOD, tmp_path).db_path == tmp_path / "data" / "exam_desk.db"


def test_secrets_are_not_shown_when_the_config_is_printed(tmp_path):
    env = {"EXAM_DESK_ACCESS_KEY": "hidden-one", "EXAM_DESK_SESSION_SECRET": "hidden-two"}
    assert "hidden" not in repr(load_config(env, tmp_path))


def test_your_files_are_read_from_the_project_folder(tmp_path):
    config = load_config(GOOD, tmp_path)
    assert config.sources_dir == tmp_path / "sources-private"
    assert config.semesters_dir == tmp_path / "data" / "semesters"
