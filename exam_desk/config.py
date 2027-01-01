"""Settings. Secrets come from .env and are never written anywhere else."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    # repr=False keeps the secrets out of error messages and logs.
    access_key: str = field(repr=False)
    session_secret: str = field(repr=False)
    db_path: Path
    sources_dir: Path  # your study files

    @property
    def semesters_dir(self) -> Path:
        return self.db_path.parent / "semesters"

    @property
    def backup_dir(self) -> Path:
        return self.db_path.parent / "backups"


def load_config(env: Mapping[str, str], root: Path = PROJECT) -> Config:
    def secret(name: str) -> str:
        value = env.get(name, "").strip()
        if not value:
            raise ConfigError(f"{name} is empty. Set it in .env (see .env.example).")
        return value

    db_path = env.get("EXAM_DESK_DB_PATH", "").strip() or "data/exam_desk.db"
    return Config(
        access_key=secret("EXAM_DESK_ACCESS_KEY"),
        session_secret=secret("EXAM_DESK_SESSION_SECRET"),
        db_path=root / db_path,  # an absolute path in .env stays absolute
        sources_dir=root / "sources-private",
    )
