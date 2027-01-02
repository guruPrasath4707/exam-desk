"""Step-by-step visuals. Every step asks for a prediction before it shows the next one.

A step is its own page, so it works without scripts, and the address holds where you are.
"""

from fastapi import APIRouter, HTTPException, Request

from .. import recursion_tree as tree
from ..render import page

router = APIRouter()


@router.get("/visuals/recursion-tree")
def recursion_tree(request: Request, case: str = "", step: int = 1, guess: str = ""):
    """`step` levels are shown. After the last one comes the question about the growth, then the end."""
    chosen = tree.CASES.get(case)
    if case and chosen is None:
        raise HTTPException(404)
    if chosen is None:
        return page(request, "recursion_tree.html", cases=tree.CASES.values(), case=None)
    found = tree.levels(chosen)
    last = len(found) + 1  # every level, and the growth
    if not 1 <= step <= last:
        raise HTTPException(404)
    shown = found[:step]
    asked = said = None
    if step > 1 and guess:  # what was predicted for the step that is shown now
        if step <= len(found):
            said = {"right": guess == str(shown[-1].total), "text": guess}
        else:
            said = {"right": guess == chosen.growth, "text": None, "formula": guess if guess in tree.GROWTHS else None}
    if step < len(found):
        asked = {"level": found[step], "choices": tree.choices(found[step], found[step - 1])}
    return page(request, "recursion_tree.html", cases=tree.CASES.values(), case=chosen, step=step, last=last,
                shown=shown, rows=tree.draw(chosen, len(shown)), asked=asked, said=said,
                growths=tree.GROWTHS if step == len(found) else None, done=step == last,
                width=tree.WIDTH, height=tree.TOP * 2 + (len(shown) - 1) * tree.ROW, total=sum(l.total for l in shown))
