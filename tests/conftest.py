import shutil
from datetime import date

import pytest

from exam_desk import db
from exam_desk.config import Config

EXAMPLE = "examples/semester-example.yaml"


@pytest.fixture
def config(tmp_path):
    return Config(
        access_key="right-key",
        session_secret="a-long-session-secret",
        db_path=tmp_path / "data" / "exam_desk.db",
        sources_dir=tmp_path / "sources-private",
    )


@pytest.fixture
def ready(config):
    """A config whose database exists and is up to date, but empty."""
    db.migrate(config.db_path, config.backup_dir)
    return config


@pytest.fixture
def today():
    return date(2030, 1, 10)


HERE = {"Origin": "https://localhost"}


@pytest.fixture(scope="session")
def migrated(tmp_path_factory):
    """One finished empty database for all page tests. Building it each time is slow on Windows."""
    folder = tmp_path_factory.mktemp("migrated")
    db.migrate(folder / "empty.db", folder / "backups")
    return folder / "empty.db"


@pytest.fixture
def make_client(config, today, migrated):
    """Builds the app and a browser that is not logged in."""
    from fastapi.testclient import TestClient

    from exam_desk.web import create_app

    def make(config=config, **options):
        if not config.db_path.exists():
            config.db_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(migrated, config.db_path)
        app = create_app(config, **{"today": lambda: today, **options})
        return TestClient(
            app, base_url="https://localhost", follow_redirects=False, headers=HERE)

    return make


@pytest.fixture
def visitor(make_client):
    return make_client()


@pytest.fixture
def owner(visitor):
    assert visitor.post("/login", data={"access_key": "right-key"}).status_code == 303
    return visitor


@pytest.fixture
def example(config, visitor):
    """The example semester is loaded."""
    from exam_desk.semester import load_semester_file

    with db.open_db(config.db_path) as con:
        load_semester_file(con, EXAMPLE)
