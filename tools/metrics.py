#!/usr/bin/env python3
"""Refactor metrics for the three DESIGN DaaS repositories (step R0.1).

Counts the things REFACTOR_PLAN.md wants to bring down, so every refactor
step can show a before/after number. Standard library only.

    python3 tools/metrics.py                       # print the table
    python3 tools/metrics.py --json base.json      # also save the values
    python3 tools/metrics.py --compare base.json   # show change since a saved run
    python3 tools/metrics.py --root /daas          # folder that holds the 3 repos
    python3 tools/metrics.py --pylint              # add the duplicate-code count (slow, needs src/.venv)
"""

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "node_modules", "target", "build", "dist", "coverage", "__pycache__", "archiv"}
PY_REPO, JAVA_REPO, FE_REPO = "design-daas", "design-daas-backend-java", "design-daas-application-frontend"


def walk(base: Path, suffixes: tuple[str, ...]):
    """Yield files below base with one of the suffixes; unreadable folders are skipped."""
    for dirpath, dirnames, filenames in os.walk(base, onerror=lambda _e: None):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(suffixes):
                yield Path(dirpath) / name


def lines_of(path: Path) -> int:
    try:
        return len(path.read_text(errors="replace").splitlines())
    except OSError:
        return 0


def text_of(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


class PyVisitor(ast.NodeVisitor):
    """Collects the Python counts from one module."""

    def __init__(self):
        self.func_depth = 0
        self.func_level_app_imports = 0
        self.calls: dict[str, int] = {}
        self.broad_excepts = 0
        self.imports: list[str] = []
        self.classes: list[tuple[str, int, int, list[str]]] = []  # name, lines, methods, bases

    def _enter(self, node):
        self.func_depth += 1
        self.generic_visit(node)
        self.func_depth -= 1

    visit_FunctionDef = visit_AsyncFunctionDef = _enter

    def visit_Import(self, node):
        for alias in node.names:
            self._import(alias.name)

    def visit_ImportFrom(self, node):
        if node.module and node.level == 0:
            self._import(node.module)

    def _import(self, module: str):
        self.imports.append(module)
        if self.func_depth > 0 and module.split(".")[0] == "app":
            self.func_level_app_imports += 1

    def visit_Call(self, node):
        func = node.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
        if name:
            self.calls[name] = self.calls.get(name, 0) + 1
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        if node.type is None or (isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException")):
            self.broad_excepts += 1
        self.generic_visit(node)

    def visit_ClassDef(self, node):
        methods = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in node.body)
        bases = [b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else "" for b in node.bases]
        self.classes.append((node.name, node.end_lineno - node.lineno + 1, methods, bases))
        self.generic_visit(node)


def python_metrics(repo: Path, with_pylint: bool) -> dict:
    app = repo / "src" / "app"
    out: dict = {}
    if not app.is_dir():
        return {"python.found": 0}
    files = list(walk(app, (".py",)))
    func_imports = locator = runtime = qresult = broad = ambient = 0
    daas_to_qweb = daas_to_plugins = 0
    big_files, big_classes, fat_classes, tests = [], [], [], 0
    bases: dict[str, list[str]] = {}
    object_classes: list[str] = []
    for f in files:
        n = lines_of(f)
        rel = f.relative_to(app).as_posix()
        if n > 400:
            big_files.append(f"{rel} ({n})")
        if f.name.startswith("test_") or f.name.endswith("_test.py"):
            tests += 1
        try:
            tree = ast.parse(text_of(f))
        except SyntaxError:
            continue
        v = PyVisitor()
        v.visit(tree)
        if not f.name.startswith("test_"):
            func_imports += v.func_level_app_imports
        locator += v.calls.get("get_backend_component", 0) + v.calls.get("get_backend", 0)
        ambient += v.calls.get("get_services", 0)
        runtime += v.calls.get("get_qweb_runtime", 0)
        if not (f.name.startswith("test_") or f.name == "results.py"):
            qresult += v.calls.get("QwebResult", 0)
        broad += v.broad_excepts
        if rel.startswith("daas/"):
            daas_to_qweb += sum(m == "app.qweb" or m.startswith("app.qweb.") for m in v.imports)
            daas_to_plugins += sum(m == "app.plugins" or m.startswith("app.plugins.") for m in v.imports)
        for name, size, methods, bs in v.classes:
            bases[name] = bs
            if rel.startswith("daas/objects/"):
                object_classes.append(name)
            if size > 400:
                big_classes.append(f"{name} ({size})")
            if methods > 25:
                fat_classes.append(f"{name} ({methods})")

    def depth(name: str, seen=()) -> int:
        parents = [b for b in bases.get(name, []) if b in bases and b not in seen]
        return 1 + max((depth(p, seen + (name,)) for p in parents), default=0)

    out["python.lines"] = sum(lines_of(f) for f in files)
    out["python.files"] = len(files)
    out["python.function_level_app_imports"] = func_imports
    out["python.service_locator_calls"] = locator
    out["python.ambient_services_calls"] = ambient
    out["python.get_qweb_runtime_calls"] = runtime
    out["python.qwebresult_constructions"] = qresult
    out["python.domain_imports_qweb"] = daas_to_qweb
    out["python.domain_imports_plugins"] = daas_to_plugins
    out["python.broad_excepts"] = broad
    out["python.files_over_400_lines"] = len(big_files)
    out["python.classes_over_400_lines"] = len(big_classes)
    out["python.classes_over_25_methods"] = len(fat_classes)
    out["python.object_inheritance_depth_max"] = max((depth(c) for c in object_classes), default=0)
    out["python.toml_config_files"] = len(list((repo / "src" / "config").glob("*.toml"))) if (repo / "src" / "config").is_dir() else 0
    out["python.test_files"] = tests
    import importlib.util  # the layering rules live in tools/layers.py

    spec = importlib.util.spec_from_file_location("layers", Path(__file__).with_name("layers.py"))
    layers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(layers)
    out["python.layer_violations"] = len(layers.violations(repo / "src"))
    out["python.db_create_all_calls"] = sum("create_all(" in text_of(f) for f in files)
    out["_detail.python.files_over_400"] = sorted(big_files)
    out["_detail.python.classes_over_400"] = sorted(big_classes)
    out["_detail.python.classes_over_25_methods"] = sorted(fat_classes)
    if with_pylint:
        venv_pylint = repo / "src" / ".venv" / "bin" / "pylint"
        try:
            res = subprocess.run(
                [str(venv_pylint), "--rcfile=.pylintrc", "--disable=all", "--enable=R0801", "app"],
                cwd=repo / "src", capture_output=True, text=True, timeout=600, check=False,
            )
            out["python.duplicate_code_clusters"] = res.stdout.count("R0801")
        except (OSError, subprocess.TimeoutExpired):
            out["python.duplicate_code_clusters"] = -1
    return out


def java_metrics(repo: Path) -> dict:
    main = repo / "src" / "main" / "java"
    if not main.is_dir():
        return {"java.found": 0}
    files = list(walk(main, (".java",)))
    lombok_re = re.compile(r"^\s*@(Getter|Setter|Data|RequiredArgsConstructor|Slf4j|Builder|AllArgsConstructor|NoArgsConstructor)\b", re.M)
    lombok_files = data_count = records = dto_classes = svc_over = 0
    for f in files:
        t = text_of(f)
        hits = lombok_re.findall(t)
        if hits:
            lombok_files += 1
            data_count += hits.count("Data")
        is_dto = f.name.endswith(("Dto.java", "Request.java", "Response.java"))
        if re.search(r"^public\s+record\b", t, re.M):
            records += 1
        elif is_dto and re.search(r"^public\s+(final\s+)?class\b", t, re.M):
            dto_classes += 1
        if f.name.endswith("Service.java") and len(t.splitlines()) > 250:
            svc_over += 1
    pom = text_of(repo / "pom.xml")
    return {
        "java.lines": sum(lines_of(f) for f in files),
        "java.files": len(files),
        "java.lombok_files": lombok_files,
        "java.lombok_data_annotations": data_count,
        "java.pom_add_opens_flags": pom.count("--add-opens"),
        "java.dto_classes_not_records": dto_classes,
        "java.dto_records": records,
        "java.services_over_250_lines": svc_over,
        "java.test_files": len(list(walk(repo / "src" / "test", (".java",)))),
    }


def frontend_metrics(repo: Path) -> dict:
    src = repo / "src"
    if not src.is_dir():
        return {"frontend.found": 0}
    code = [f for f in walk(src, (".js", ".jsx", ".ts", ".tsx")) if ".test." not in f.name and f.name != "setupTests.js"]
    tests = [f for f in walk(src, (".js", ".jsx", ".ts", ".tsx")) if ".test." in f.name]
    token_outside = 0
    local_refs = 0
    for f in code:
        n = text_of(f).count("localStorage")
        local_refs += n
        if n and f.name != "tokenManager.js":
            token_outside += 1
    admin = src / "views" / "dashboard" / "admin"
    flat_max = max(
        (len([p for p in d.iterdir() if p.is_file()]) for d in [admin] if d.is_dir()),
        default=0,
    )
    css = [lines_of(f) for f in walk(src, (".css",))]
    return {
        "frontend.code_lines": sum(lines_of(f) for f in code),
        "frontend.test_files": len(tests),
        "frontend.i18n_js_lines": lines_of(src / "i18n.js") if (src / "i18n.js").exists() else 0,
        "frontend.largest_css_lines": max(css, default=0),
        "frontend.localstorage_references": local_refs,
        "frontend.files_using_localstorage_besides_tokenmanager": token_outside,
        "frontend.components_over_250_lines": sum(lines_of(f) > 250 for f in code if f.suffix == ".jsx"),
        "frontend.largest_flat_folder_files": flat_max,
        "frontend.typescript_files": len([f for f in code if f.suffix in (".ts", ".tsx")]),
    }


# Goals from REFACTOR_PLAN.md (shown next to the value); None = no fixed goal
GOALS = {
    "python.function_level_app_imports": 0,
    "python.service_locator_calls": 0,
    "python.ambient_services_calls": "0 in P7",
    "python.get_qweb_runtime_calls": 0,
    "python.layer_violations": 0,
    "python.qwebresult_constructions": "small",
    "python.domain_imports_qweb": 0,
    "python.domain_imports_plugins": 0,
    "python.classes_over_400_lines": 0,
    "python.classes_over_25_methods": 0,
    "python.object_inheritance_depth_max": 2,
    "python.toml_config_files": 1,
    "python.db_create_all_calls": 0,
    "java.lombok_files": 0,
    "java.pom_add_opens_flags": 0,
    "java.dto_classes_not_records": 0,
    "java.services_over_250_lines": 0,
    "frontend.i18n_js_lines": "<50",
    "frontend.largest_css_lines": "<300",
    "frontend.files_using_localstorage_besides_tokenmanager": 0,
    "frontend.components_over_250_lines": 0,
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]), help="folder holding the three repos")
    ap.add_argument("--json", help="save the values to this file")
    ap.add_argument("--compare", help="compare with a saved json file")
    ap.add_argument("--pylint", action="store_true", help="also count duplicate-code clusters (slow)")
    ap.add_argument("--details", action="store_true", help="list the big files and classes")
    args = ap.parse_args()
    root = Path(args.root)

    values: dict = {}
    values.update(python_metrics(root / PY_REPO, args.pylint))
    values.update(java_metrics(root / JAVA_REPO))
    values.update(frontend_metrics(root / FE_REPO))

    base = {}
    if args.compare:
        base = json.loads(Path(args.compare).read_text())

    shown = {k: v for k, v in values.items() if not k.startswith("_")}
    width = max(len(k) for k in shown) + 2
    head = f"{'metric':<{width}}{'value':>9}{'goal':>9}"
    if base:
        head += f"{'before':>9}{'change':>9}"
    print(head)
    print("-" * len(head))
    last = ""
    for key, value in shown.items():
        group = key.split(".")[0]
        if group != last:
            print(f"[{group}]")
            last = group
        line = f"{key:<{width}}{value:>9}{str(GOALS.get(key, '')):>9}"
        if base and key in base:
            delta = value - base[key]
            line += f"{base[key]:>9}{delta:>+9}" if delta else f"{base[key]:>9}{'':>9}"
        print(line)
    if args.details:
        for key, value in values.items():
            if key.startswith("_detail."):
                print(f"\n{key[8:]}:")
                for item in value:
                    print(f"  {item}")
    if args.json:
        Path(args.json).write_text(json.dumps(values, indent=2, sort_keys=True))
        print(f"\nsaved {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
