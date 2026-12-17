"""Rough undefined-name finder: names loaded anywhere in a module that are never bound anywhere in it."""
import ast, builtins, sys, pathlib

def bound_names(tree):
    names = set(dir(builtins))
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names: names.add((a.asname or a.name).split(".")[0])
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(n.name)
            if not isinstance(n, ast.ClassDef):
                a = n.args
                for x in a.posonlyargs + a.args + a.kwonlyargs: names.add(x.arg)
                if a.vararg: names.add(a.vararg.arg)
                if a.kwarg: names.add(a.kwarg.arg)
        elif isinstance(n, ast.Lambda):
            a = n.args
            for x in a.posonlyargs + a.args + a.kwonlyargs: names.add(x.arg)
            if a.vararg: names.add(a.vararg.arg)
            if a.kwarg: names.add(a.kwarg.arg)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            names.add(n.id)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            names.add(n.name)
        elif isinstance(n, ast.arg):
            names.add(n.arg)
    return names

bad = 0
for f in sys.argv[1:]:
    for p in pathlib.Path(f).rglob("*.py"):
        t = ast.parse(p.read_text())
        b = bound_names(t)
        for n in ast.walk(t):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in b:
                print(f"{p}:{n.lineno}: undefined name {n.id}"); bad += 1
print("undefined-name findings:", bad)
