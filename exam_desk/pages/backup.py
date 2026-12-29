"""The backup page."""

import json
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from .. import backup, db
from ..render import page

router = APIRouter(prefix="/backup")


def backup_files(config, kind: str) -> list:
    folder = config.backup_dir / kind
    if not folder.is_dir():
        return []
    ending = ".zip" if kind == "manual" else ".db"
    return sorted((p for p in folder.iterdir() if p.suffix == ending), reverse=True)


def backup_page(request: Request, status: int = 200, folder: str | None = None, problem: str = ""):
    config = request.app.state.config
    return page(
        request, "backup.html", status,
        manual=backup_files(config, "manual"), daily=backup_files(config, "daily"),
        files=len(backup.list_files(config.backup_dir / "files" / "current")),
        keep_daily=backup.KEEP_DAILY, keep_deleted=backup.KEEP_DELETED_DAYS, problem=problem,
        folder=backup.second_folder(config) or "" if folder is None else folder)


@router.get("")
def show(request: Request):
    return backup_page(request)


@router.post("")
def back_up_now(request: Request):
    backup.backup_now(request.app.state.config)
    return RedirectResponse("/backup", 303)


@router.post("/second")
def save_second_folder(request: Request, folder: Annotated[str, Form()] = ""):
    try:
        backup.set_second_folder(
            request.app.state.config, folder, request.app.state.today())
    except backup.BackupError as error:
        return backup_page(request, 400, folder, str(error))
    return RedirectResponse("/backup", 303)


@router.get("/export.json")
def export_json(request: Request):
    with db.open_db(request.app.state.config.db_path) as con:
        data = backup.export_data(con)
    name = f"exam-desk-{request.app.state.today().isoformat()}.json"
    return Response(
        json.dumps(data, indent=2, ensure_ascii=False), media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/files/{name}")
def download(request: Request, name: str):
    # Compare with the real list instead of building a path from the address.
    for path in backup_files(request.app.state.config, "manual"):
        if path.name == name:
            return FileResponse(path, filename=name)
    raise HTTPException(404)
