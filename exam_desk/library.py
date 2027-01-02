"""Study files on disk. They stay in sources-private/<course code>/unit-<n>/.

Files are never renamed or rewritten. No web and no database here.
"""

import filecmp
import hashlib
import os
import re
import shutil
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit

from .backup import INBOX, list_files


class LibraryError(Exception):
    pass


# Files that may open inside the browser. HTML and SVG can carry scripts, so they
# and everything unknown are only offered as a download.
KINDS = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif",
    ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8",
}
WINDOWS_NAMES = {"con", "prn", "aux", "nul", *(f"{n}{i}" for n in ("com", "lpt") for i in range(1, 10))}
SYSTEM_FILES = {"thumbs.db", "desktop.ini"}


def unit_folder(code: str | None, number: int) -> str | None:
    """Where a unit's files are, inside sources-private. None without a usable code."""
    if not code or not re.fullmatch(r"[A-Za-z0-9_-]+", code):
        return None
    return f"{code}/unit-{number}"


def check_name(name: str) -> None:
    """Refuse names that could leave the folder or that Windows cannot store."""
    if (not name or name.startswith(".") or name[-1] in ". " or len(name) > 200
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or name.split(".")[0].lower() in WINDOWS_NAMES):
        raise LibraryError(f"The file name {name!r} cannot be used. Rename the file, then add it.")


def save(sources: Path, folder: str, name: str, content: BinaryIO) -> str:
    """Store an uploaded file under its own name. Return its path inside sources."""
    check_name(name)
    target = sources / folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(name + ".part")
    try:
        with open(part, "wb") as out:
            shutil.copyfileobj(content, out)
        if target.exists():
            if not filecmp.cmp(part, target, shallow=False):
                raise LibraryError(
                    f"A different file called {name} is already in this unit. Nothing was replaced. "
                    "Give the new one another name.")
        else:
            os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
    return f"{folder}/{name}"


def is_ours(name: str) -> bool:
    """False for files that programs leave behind."""
    name = name.lower()
    return not (name.startswith((".", "~$")) or name.endswith(".part") or name in SYSTEM_FILES)


# What a file can be. The database allows only these.
SORTS = {"paper": "Question paper", "notes": "Notes", "slides": "Slides", "book": "Book",
         "syllabus": "Syllabus", "other": "Something else"}


def is_notes_name(name: str) -> bool:
    return re.fullmatch(r"(summary|formulas|questions).*\.md", name.lower()) is not None


def waiting(sources: Path) -> list[str]:
    """The files in the inbox, as paths inside it."""
    return [p.as_posix() for p in sorted(list_files(sources / INBOX)) if is_ours(p.name)]


def file_away(sources: Path, name: str, folder: str) -> str:
    """Copy a file from the inbox to a unit's folder, check the copy, then remove the original.

    Its name stays. Return its new path.
    """
    source = find(sources, f"{INBOX}/{name}")
    if source is None:
        raise LibraryError(f"{name} is not in the inbox any more.")
    check_name(source.name)
    target = sources / folder / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if not filecmp.cmp(source, target, shallow=False):
            raise LibraryError(f"A different file called {source.name} is already in {folder}. "
                               "Nothing was replaced. Rename the new one.")
    else:
        part = target.with_name(target.name + ".part")
        try:
            shutil.copy2(source, part)
            if fingerprint(part) != fingerprint(source):
                raise LibraryError(f"The copy of {name} came out different, so nothing was filed. Try again.")
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)
    source.unlink()  # only now: a checked copy is in its place
    return f"{folder}/{source.name}"


def look(sources: Path, folder: str, known: set[str]) -> tuple[list[str], list[str]]:
    """What is in a unit's folder: files not listed yet, and texts ready to import."""
    new, texts = [], []
    for path in sorted(list_files(sources / folder)):
        name = path.name.lower()
        full = f"{folder}/{path.as_posix()}"
        if not is_ours(name):
            continue
        if is_notes_name(name):
            if not name.startswith("questions"):
                texts.append(full)
        elif full not in known:
            new.append(full)
    return new, texts


def find(sources: Path, path: str) -> Path | None:
    """The file on disk, or None if it is missing or outside the sources folder."""
    file = (sources / path).resolve()
    if not file.is_relative_to(sources.resolve()) or not file.is_file():
        return None
    return file


def fingerprint(file: Path) -> str:
    with open(file, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def how_to_serve(name: str) -> tuple[str, bool]:
    """The type to send, and if the browser may open it itself."""
    kind = KINDS.get(Path(name).suffix.lower())
    return kind or "application/octet-stream", kind is not None


def check_url(text: str) -> str:
    text = text.strip()
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.netloc or re.search(r"\s", text):
        raise LibraryError("Write the full address, starting with https://")
    return text
