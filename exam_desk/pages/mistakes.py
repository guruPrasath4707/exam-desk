"""Questions that went wrong the last time, by course and reason."""

from collections import Counter

from fastapi import APIRouter, Request

from .. import db
from ..render import page
from .attempts import REASONS
from .courses import get_course, get_mistakes
from .questions import draw_question
from .units import get_row

router = APIRouter()


@router.get("/mistakes")
def show_mistakes(request: Request):
    config = request.app.state.config
    with db.open_db(config.db_path) as con:
        rows = get_mistakes(con)
        drawn = {m["question_id"]: draw_question(con, config.sources_dir, get_row(con, "question", m["question_id"]))
                 for m in rows}
        courses = {key: get_course(con, key) for key in dict.fromkeys(m["course_id"] for m in rows)}
    # course -> reason -> questions, reasons with the most questions first
    groups = []
    for key, course in courses.items():
        own = [m for m in rows if m["course_id"] == key]
        groups.append((course, [(reason, [m for m in own if m["reason"] == reason])
                                for reason, _ in Counter(m["reason"] for m in own).most_common()]))
    return page(request, "mistakes.html", groups=groups, drawn=drawn, reasons=REASONS,
                total=Counter(m["reason"] for m in rows).most_common())
