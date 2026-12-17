"""Pure category-tree rules."""

MAX_DEPTH = 4


def ancestors(parents: dict[str, str | None], node: str) -> list[str]:
    """Chain from `node`'s parent up to the root. Stops if the data already contains a loop."""
    out: list[str] = []
    seen = {node}
    cur = parents.get(node)
    while cur is not None and cur not in seen:
        out.append(cur)
        seen.add(cur)
        cur = parents.get(cur)
    return out


def move_problem(parents: dict[str, str | None], node: str, new_parent: str | None) -> str | None:
    """None if `node` may be re-parented under `new_parent`, otherwise a message."""
    if new_parent is None:
        return None
    if new_parent == node:
        return "A category cannot be its own parent."
    if new_parent not in parents:
        return "Parent category not found."
    if node in ancestors(parents, new_parent):
        return "A category cannot be moved under one of its own sub-categories."
    children: dict[str | None, list[str]] = {}
    for k, v in parents.items():
        children.setdefault(v, []).append(k)

    def height(n: str) -> int:
        return 1 + max((height(c) for c in children.get(n, [])), default=0)

    if len(ancestors(parents, new_parent)) + 1 + height(node) > MAX_DEPTH:
        return f"Categories can be nested at most {MAX_DEPTH} levels deep."
    return None
