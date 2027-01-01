"""Commands. `python -m exam_desk` starts the app; add --help for the rest."""

import argparse
import os
import socket
import sys
from pathlib import Path

import uvicorn
from dotenv import dotenv_values

from . import backup, db
from .config import PROJECT, Config, ConfigError, load_config
from .semester import SemesterError, load_semester_file


def read_config() -> Config:
    # Real environment variables win over the .env file.
    return load_config({**dotenv_values(PROJECT / ".env"), **os.environ}, PROJECT)


class StartError(Exception):
    pass


def check_port(port: int) -> None:
    """Otherwise the browser would show the other program, and its key would seem wrong."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    except OSError:
        return  # nobody answers, so it is free
    raise StartError(
        f"Port {port} is in use, probably by another Exam Desk. Stop that one with Ctrl+C in its window, "
        f"or start this one beside it: python -m exam_desk --port {port + 1}")


def start(config: Config, args) -> None:
    from .web import create_app

    check_port(args.port)
    app = create_app(config)
    in_file = dotenv_values(PROJECT / ".env").get("EXAM_DESK_ACCESS_KEY")
    if in_file and in_file.strip() != config.access_key:
        print("Note: the access key comes from an environment variable, not from .env.")
    print(f"Exam Desk is at http://localhost:{args.port}  (Ctrl+C stops it)")
    # Only this laptop can connect. The phone comes in through `tailscale serve`.
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


def load_semester(config: Config, args) -> None:
    db.migrate(config.db_path, config.backup_dir)
    with db.open_db(config.db_path) as con:
        report = load_semester_file(con, args.file)
    print(f"Added {len(report.added)}, changed {len(report.changed)}.")
    if report.not_in_file:
        print("In the database but no longer in the file (kept):", ", ".join(report.not_in_file))


def make_backup(config: Config, args) -> None:
    db.migrate(config.db_path, config.backup_dir)
    print("Backup made:", backup.backup_now(config))
    if problem := backup.warning(config):
        print(problem)


def restore(config: Config, args) -> None:
    files = backup.restore(args.backup, config)
    print(f"Restored the database into {config.db_path}, and {files} file{'' if files == 1 else 's'}.")
    if args.backup.suffix == ".db":
        print("A .db backup holds no files. Give the whole backup folder to restore them too.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m exam_desk")
    parser.add_argument("--port", type=int, default=8000)
    parser.set_defaults(run=start)
    commands = parser.add_subparsers(title="commands")

    command = commands.add_parser("load-semester", help="load or update a semester file")
    command.add_argument("file", type=Path)
    command.set_defaults(run=load_semester)

    command = commands.add_parser("backup", help="make a backup zip now")
    command.set_defaults(run=make_backup)

    command = commands.add_parser("restore", help="restore into an empty installation")
    command.add_argument("backup", type=Path, help="a backup folder, a .zip or a .db")
    command.set_defaults(run=restore)

    args = parser.parse_args(argv)
    try:
        args.run(read_config(), args)
    except (ConfigError, SemesterError, db.MigrationError, backup.BackupError,
            StartError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
