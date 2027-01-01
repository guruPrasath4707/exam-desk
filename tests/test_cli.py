import pytest

from exam_desk import __main__ as cli
from exam_desk import db


@pytest.fixture
def run(config, monkeypatch, capsys):
    monkeypatch.setattr(cli, "read_config", lambda: config)

    def run(*args):
        code = cli.main(list(args))
        out = capsys.readouterr()
        return code, out.out + out.err

    return run


def test_load_semester_reports_what_it_did(run):
    code, text = run("load-semester", "examples/semester-example.yaml")
    assert code == 0 and "Added 10" in text


def test_a_bad_semester_file_gives_a_plain_message(run, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("courses: 5")
    code, text = run("load-semester", str(bad))
    assert code == 1 and "regulation" in text and "Traceback" not in text


def test_backup_and_restore(run, config):
    run("load-semester", "examples/semester-example.yaml")
    code, text = run("backup")
    made = next((config.backup_dir / "manual").iterdir())
    assert code == 0 and str(made) in text
    code, text = run("restore", str(made))
    assert code == 1 and "already has data" in text
    config.db_path.unlink()
    assert run("restore", str(made))[0] == 0
    with db.open_db(config.db_path) as con:
        assert con.execute("SELECT count(*) FROM course").fetchone()[0] == 2


def test_restoring_from_the_backup_folder(run, config):
    run("load-semester", "examples/semester-example.yaml")
    config.sources_dir.mkdir()
    (config.sources_dir / "a.pdf").write_text("x")
    run("backup")
    config.db_path.unlink()
    (config.sources_dir / "a.pdf").unlink()
    code, text = run("restore", str(config.backup_dir))
    assert code == 0 and "1 file" in text
    assert (config.sources_dir / "a.pdf").read_text() == "x"


def test_the_app_listens_on_this_computer_only(run, monkeypatch):
    seen = {}
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **options: seen.update(options))
    assert run()[0] == 0
    assert seen["host"] == "127.0.0.1"


def test_start_without_secrets_is_refused(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "PROJECT", tmp_path)
    monkeypatch.delenv("EXAM_DESK_ACCESS_KEY", raising=False)
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: pytest.fail("it started"))
    assert cli.main([]) == 1
    assert "EXAM_DESK_ACCESS_KEY" in capsys.readouterr().err


def test_a_port_in_use_is_named_before_anything_starts():
    import socket

    from exam_desk.__main__ import StartError, check_port

    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        with pytest.raises(StartError, match=f"Port {port} is in use.*--port {port + 1}"):
            check_port(port)
    check_port(port)  # free again
