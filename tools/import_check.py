"""Static check: every `from <project module> import name` in the given tree names something that exists there.
Standard library only; catches renamed or missing helpers without importing (and so without needing dependencies)."""
import ast
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")


def top_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                for x in ast.walk(t):
                    if isinstance(x, ast.Name):
                        names.add(x.id)
        elif isinstance(n, (ast.AnnAssign, ast.AugAssign)) and isinstance(n.target, ast.Name):
            names.add(n.target.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                names.add((a.asname or a.name).split(".")[0])
        elif isinstance(n, (ast.If, ast.Try)):
            for x in ast.walk(n):
                if isinstance(x, (ast.FunctionDef, ast.ClassDef)):
                    names.add(x.name)
                elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                    names.add(x.id)
                elif isinstance(x, (ast.Import, ast.ImportFrom)):
                    for a in x.names:
                        names.add((a.asname or a.name).split(".")[0])
    return names


def resolve(mod: str) -> Path | None:
    p = root / Path(*mod.split("."))
    if (p.with_suffix(".py")).exists():
        return p.with_suffix(".py")
    if (p / "__init__.py").exists():
        return p / "__init__.py"
    return None


bad = 0
for f in sorted(root.rglob("*.py")):
    if "__pycache__" in f.parts or "alembic" in f.parts:
        continue
    for n in ast.walk(ast.parse(f.read_text())):
        if isinstance(n, ast.ImportFrom) and n.module and n.level == 0 and n.module.split(".")[0] in ("app", "tests"):
            target = resolve(n.module)
            if target is None:
                print(f"{f}:{n.lineno}: module {n.module} not found"); bad += 1; continue
            have = top_names(target)
            for a in n.names:
                sub = resolve(f"{n.module}.{a.name}")
                if a.name != "*" and a.name not in have and sub is None:
                    print(f"{f}:{n.lineno}: {a.name} not defined in {n.module}"); bad += 1
print(f"import findings: {bad}")
sys.exit(1 if bad else 0)
