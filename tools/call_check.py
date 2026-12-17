"""Static check: calls to project functions imported by name use argument names and counts the function accepts.
Standard library only. Only plain `name(...)` calls of functions defined at module level are checked."""
import ast
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")


def resolve(mod: str) -> Path | None:
    p = root / Path(*mod.split("."))
    if p.with_suffix(".py").exists():
        return p.with_suffix(".py")
    return p / "__init__.py" if (p / "__init__.py").exists() else None


def sigs(path: Path) -> dict:
    out = {}
    for n in ast.parse(path.read_text()).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.decorator_list:
            a = n.args
            pos = [x.arg for x in a.posonlyargs + a.args]
            out[n.name] = dict(pos=pos, required=len(pos) - len(a.defaults), kwonly=[x.arg for x in a.kwonlyargs],
                               kw_required=[x.arg for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is None], var=bool(a.vararg), kw=bool(a.kwarg))
    return out


bad = 0
for f in sorted(root.rglob("*.py")):
    if "__pycache__" in f.parts or "alembic" in f.parts:
        continue
    tree = ast.parse(f.read_text())
    known = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module and n.level == 0 and n.module.split(".")[0] in ("app", "tests"):
            t = resolve(n.module)
            if t:
                s = sigs(t)
                for a in n.names:
                    if a.name in s:
                        known[a.asname or a.name] = s[a.name]
    shadow = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    for c in ast.walk(tree):
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in known and c.func.id not in shadow:
            s, name = known[c.func.id], c.func.id
            if any(isinstance(x, ast.Starred) for x in c.args) or any(k.arg is None for k in c.keywords):
                continue
            used = {k.arg for k in c.keywords}
            problems = []
            if not s["kw"]:
                problems += [f"unknown argument {u}" for u in used if u not in s["pos"] and u not in s["kwonly"]]
            if len(c.args) > len(s["pos"]) and not s["var"]:
                problems.append("too many positional arguments")
            filled = set(s["pos"][:len(c.args)]) | used
            problems += [f"missing {p}" for p in s["pos"][:s["required"]] if p not in filled]
            problems += [f"missing {p}" for p in s["kw_required"] if p not in used]
            for p in problems:
                print(f"{f}:{c.lineno}: {name}(): {p}"); bad += 1
print(f"call findings: {bad}")
sys.exit(1 if bad else 0)
