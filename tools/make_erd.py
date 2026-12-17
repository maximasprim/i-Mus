#!/usr/bin/env python3
"""Builds docs/erd.md (entity-relationship diagrams in Mermaid, plus a column reference) from the SQLAlchemy models.
It READS the model files as text with `ast`; it does not import them, so it needs nothing installed.

    python3 tools/make_erd.py           write docs/erd.md
    python3 tools/make_erd.py --check   exit 1 if docs/erd.md is out of date (used by verify.sh)

Only real foreign keys are drawn (ForeignKey(...) and ForeignKeyConstraint(...)). Many tables also point at others by a plain
id column with no database constraint; those appear in the column list but not as lines."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "apps" / "api" / "app"
OUT = ROOT / "docs" / "erd.md"
KEY_TYPES = 8  # columns shown in a diagram box besides keys


def text(node: ast.AST | None) -> str:
    return ast.unparse(node) if node is not None else ""


def str_const(n: ast.AST) -> str | None:
    return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None


def kw(call: ast.Call, name: str) -> ast.AST | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def col_type(ann: ast.AST | None, call: ast.Call) -> str:
    inner = text(ann)
    if inner.startswith("Mapped[") and inner.endswith("]"):
        inner = inner[7:-1]
    inner = inner.replace(" | None", "").replace("None | ", "")
    for a in call.args:
        if isinstance(a, ast.Call) and not (isinstance(a.func, ast.Name) and a.func.id == "ForeignKey"):
            inner = text(a.func).split(".")[-1] + ("(" + text(a.args[0]) + ")" if a.args and isinstance(a.args[0], ast.Constant) else "")
            break
        if isinstance(a, ast.Name) and a.id[0].isupper():
            inner = a.id
            break
    return inner.replace(" ", "").replace('"', "").replace("'", "")[:24] or "?"


def parse_module(path: Path) -> list[dict]:
    tables = []
    tree = ast.parse(path.read_text())
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
        name = next((str_const(s.value) for s in cls.body if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in s.targets)), None)
        if not name:
            continue
        cols, fks = [], []
        for s in cls.body:
            if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and isinstance(s.value, ast.Call) and text(s.value.func).endswith("mapped_column"):
                call = s.value
                nullable = "None" in text(s.annotation) or (isinstance(kw(call, "nullable"), ast.Constant) and kw(call, "nullable").value is True)  # type: ignore[union-attr]
                pk = isinstance(kw(call, "primary_key"), ast.Constant) and kw(call, "primary_key").value is True  # type: ignore[union-attr]
                ref = None
                for a in call.args:
                    if isinstance(a, ast.Call) and text(a.func) == "ForeignKey" and a.args and str_const(a.args[0]):
                        ref = str_const(a.args[0])
                cols.append({"name": s.target.id, "type": col_type(s.annotation, call), "pk": pk, "nullable": nullable and not pk, "fk": ref})
                if ref:
                    fks.append((s.target.id, ref.split(".")[0], nullable))
        for s in cls.body:  # second pass: table-level constraints need the columns found above
            if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__table_args__" for t in s.targets):
                for c in ast.walk(s.value):
                    if isinstance(c, ast.Call) and text(c.func).endswith("ForeignKeyConstraint") and len(c.args) >= 2 and isinstance(c.args[0], (ast.List, ast.Tuple)) and isinstance(c.args[1], (ast.List, ast.Tuple)):
                        local = [str_const(x) or "" for x in c.args[0].elts]
                        remote = [str_const(x) or "" for x in c.args[1].elts]
                        if remote and remote[0]:
                            target = remote[0].split(".")[0]
                            label = next((x for x in local if x != "tenant_id"), local[0] if local else "")
                            fks.append((label, target, False))
                            for col in cols:
                                if col["name"] in local and col["name"] != "tenant_id":
                                    col["fk"] = col["fk"] or remote[0]
        tables.append({"name": name, "cls": cls.name, "cols": cols, "fks": fks})
    return tables


def collect() -> dict[str, list[dict]]:
    mods: dict[str, list[dict]] = {}
    for p in sorted(APP.glob("*/*models.py")):  # models.py and files like action_models.py
        t = parse_module(p)
        if t:
            mods.setdefault(p.parent.name, []).extend(t)
    return mods


def render(mods: dict[str, list[dict]]) -> str:
    owner = {t["name"]: m for m, ts in mods.items() for t in ts}
    out = [
        "# Entity-relationship diagrams",
        "",
        "Generated by `python3 tools/make_erd.py` from the model files. **Do not edit by hand**: change the models, then regenerate. `verify.sh` fails when this file is out of date.",
        "",
        "Lines are real database foreign keys only. Many tables also refer to another by a plain id column (for example `order_id` on a ledger entry) with no constraint; those show in the column reference but not as lines. Every shop-owned table carries `tenant_id` and, on Postgres, a row-level security policy (see `docs/security.md`).",
        "",
        f"{sum(len(v) for v in mods.values())} tables in {len(mods)} modules.",
        "",
        "## How the modules connect",
        "",
        "An arrow means a table in the first module has a foreign key to a table in the second.",
        "",
        "```mermaid",
        "flowchart LR",
    ]
    edges = set()
    for m, ts in mods.items():
        for t in ts:
            for _, target, _ in t["fks"]:
                tm = owner.get(target)
                if tm and tm != m:
                    edges.add((m, tm))
    for m in mods:
        out.append(f"  {m}[{m}]")
    for a, b in sorted(edges):
        out.append(f"  {a} --> {b}")
    out += ["```", ""]
    for m, ts in mods.items():
        out += [f"## {m}", "", "```mermaid", "erDiagram"]
        for t in ts:
            for local, target, nullable in t["fks"]:
                out.append(f'  {t["name"]} }}o--{"o|" if nullable else "||"} {target} : "{local}"')
        for t in ts:
            out.append(f'  {t["name"]} {{')
            shown = 0
            for c in t["cols"]:
                key = "PK" if c["pk"] else ("FK" if c["fk"] else "")
                if key or c["name"] == "tenant_id" or shown < KEY_TYPES:
                    out.append(f'    {c["type"].replace("[", "_").replace("]", "_").replace(",", "_") or "x"} {c["name"]}{" " + key if key else ""}')
                    shown += 0 if key or c["name"] == "tenant_id" else 1
            if len(t["cols"]) > shown:
                pass
            out.append("  }")
        out += ["```", "", "| Table | Columns |", "|---|---|"]
        for t in ts:
            cols = ", ".join(f'`{c["name"]}`{"*" if c["pk"] else ""}{"?" if c["nullable"] else ""}' for c in t["cols"])
            out.append(f'| `{t["name"]}` | {cols} |')
        out += ["", "`*` primary key, `?` may be empty.", ""]
    return "\n".join(out)


def main() -> int:
    body = render(collect()) + "\n"
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != body:
            print("docs/erd.md is out of date: run `python3 tools/make_erd.py`")
            return 1
        print("docs/erd.md is up to date")
        return 0
    OUT.write_text(body)
    print(f"wrote {OUT.relative_to(ROOT)}: {body.count(chr(10))} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
