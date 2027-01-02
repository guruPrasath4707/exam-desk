"""The recursion tree, level by level: sums and drawing positions only.

T(n) = a T(n/b) + n^k, with T(1) = 1. Each case is small enough to draw whole.
"""

from typing import NamedTuple


class Case(NamedTuple):
    key: str
    name: str
    formula: str  # LaTeX
    a: int
    b: int
    k: int
    n: int
    growth: str  # LaTeX
    why: str


CASES = {c.key: c for c in (
    Case("merge", "Merge sort", "T(n) = 2\\,T(n/2) + n", 2, 2, 1, 16, "n \\log n",
         "Every level does the same work, n. There are log n + 1 levels, so the total is n times the number of levels."),
    Case("search", "Binary search", "T(n) = T(n/2) + 1", 1, 2, 0, 16, "\\log n",
         "Every level does one step. Only the number of levels counts."),
    Case("three", "Three calls of half the size", "T(n) = 3\\,T(n/2) + n", 3, 2, 1, 8, "n^{\\log_2 3}",
         "Each level does more work than the one above. The leaves decide, and there are 3 to the power of log n of them."),
    Case("square", "Costly combine", "T(n) = 2\\,T(n/2) + n^2", 2, 2, 2, 8, "n^2",
         "Each level does less work than the one above. The root decides."),
)}


class Level(NamedTuple):
    number: int
    nodes: int
    size: int
    each: int  # work in one node, without its children
    total: int


def levels(case: Case) -> list[Level]:
    found, nodes, size = [], 1, case.n
    while True:
        each = size ** case.k
        found.append(Level(len(found), nodes, size, each, nodes * each))
        if size == 1:
            return found
        nodes, size = nodes * case.a, size // case.b


def choices(level: Level, above: Level) -> list[int]:
    """Three numbers to choose from: the right one and two likely mistakes."""
    found = [level.total]
    for wrong in (level.each, above.total, 2 * level.total, level.nodes, above.total // 2, level.total + level.nodes, level.total + 1, level.total + 2):
        if wrong > 0 and wrong not in found and len(found) < 3:
            found.append(wrong)
    return sorted(found)


GROWTHS = ("\\log n", "n", "n \\log n", "n^{\\log_2 3}", "n^2")


class Node(NamedTuple):
    x: float
    y: float
    parent: int | None  # its place in the level above


WIDTH, ROW, TOP = 900, 92, 34


def draw(case: Case, shown: int) -> list[list[Node]]:
    """Places for the first `shown` levels. Children are spread evenly under the whole width."""
    return [[Node(round((i + .5) * WIDTH / level.nodes, 1), TOP + level.number * ROW,
                  i // case.a if level.number else None) for i in range(level.nodes)]
            for level in levels(case)[:shown]]
