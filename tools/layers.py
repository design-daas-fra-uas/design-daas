#!/usr/bin/env python3
"""Layering rules of the Python backend (step P6). Standard library only.

Every module belongs to a layer, and a layer may only import from the layers
below it:

    kernel     app/kernel                       imports nothing else
    ports      app/daas/ports                   kernel
    core       objects, tasks, resources,       kernel, ports, core
               common, db, services
    adapters   vm, container, node, messaging,  kernel, ports, core, adapters
               adapter, storage
    web        auth, proxy (glue to the         kernel, ports, core, adapters, web,
               web framework)                   framework
    framework  app/qweb                         kernel, framework
    plugins    app/plugins                      everything
    composition app/daas/composition             everything (the one place that builds the services)
    agent      app/inst                         (not checked: runs inside the instances)

Imports that break the rules and existed when the rule was introduced are listed in
tools/layers-baseline.json (a ratchet): the check fails for any NEW violation and
reports the ones that were fixed. Test files are not checked.

    python3 tools/layers.py                 # check against the baseline
    python3 tools/layers.py --update        # accept the current state as the baseline
    python3 tools/layers.py --summary       # violations by layer pair
    python3 tools/layers.py --list core     # every violation of one importing layer
"""

import argparse
import ast
import collections
import json
import os
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "archiv", "data"}
PY_REPO = "design-daas"

# (layer, path prefixes without .py); the longest matching prefix wins
LAYERS = [
    ("kernel", ["app/kernel"]),
    ("composition", ["app/daas/composition"]),
    ("ports", ["app/daas/ports"]),
    (
        "core",
        [
            "app/daas/objects",
            "app/daas/tasks",
            "app/daas/resources",
            "app/daas/common",
            "app/daas/db",
            "app/daas/services",
        ],
    ),
    (
        "adapters",
        [
            "app/daas/vm",
            "app/daas/container",
            "app/daas/node",
            "app/daas/messaging",
            "app/daas/adapter",
            "app/daas/storage",
        ],
    ),
    ("web", ["app/daas/auth", "app/daas/proxy"]),
    ("framework", ["app/qweb"]),
    ("plugins", ["app/plugins"]),
    ("agent", ["app/inst"]),
]
ALLOWED = {
    "kernel": {"kernel"},
    "ports": {"kernel", "ports"},
    "core": {"kernel", "ports", "core"},
    "adapters": {"kernel", "ports", "core", "adapters"},
    "web": {"kernel", "ports", "core", "adapters", "web", "framework"},
    "framework": {"kernel", "framework"},
    "plugins": None,  # everything
    "composition": None,  # the composition root may know every concrete class
}


def layer_of(path_like: str):
    """Layer of 'app/daas/db/database' or 'app/daas/db/database.py'"""
    path_like = path_like.removesuffix(".py")
    best, best_len = None, -1
    for name, prefixes in LAYERS:
        for prefix in prefixes:
            if (path_like == prefix or path_like.startswith(prefix + "/")) and len(prefix) > best_len:
                best, best_len = name, len(prefix)
    return best


def python_files(app: Path):
    for dirpath, dirnames, filenames in os.walk(app, onerror=lambda _e: None):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".py") and not name.startswith("test_"):
                yield Path(dirpath) / name


def violations(src: Path) -> list[tuple[str, str, str, str]]:
    """(importing file, imported module, importing layer, imported layer) for every broken rule"""
    found = []
    for path in python_files(src / "app"):
        rel = path.relative_to(src).as_posix()
        mine = layer_of(rel)
        if mine is None or ALLOWED.get(mine, set()) is None or mine == "agent":
            continue
        try:
            tree = ast.parse(path.read_text(errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                modules = [node.module]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            for module in modules:
                if module.split(".")[0] != "app":
                    continue
                theirs = layer_of(module.replace(".", "/"))
                if theirs is None or theirs == "agent":
                    continue
                if theirs not in ALLOWED[mine]:
                    found.append((rel, module, mine, theirs))
    return sorted(set(found))


def keys(found) -> list[str]:
    return [f"{f}: {m}" for f, m, _, _ in found]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]), help="folder holding the repos")
    ap.add_argument("--update", action="store_true", help="write the current violations as the baseline")
    ap.add_argument("--summary", action="store_true", help="count violations by layer pair")
    ap.add_argument("--list", metavar="LAYER", help="list the violations of one importing layer")
    args = ap.parse_args()

    src = Path(args.root) / PY_REPO / "src"
    baseline_file = Path(args.root) / PY_REPO / "tools" / "layers-baseline.json"
    found = violations(src)
    current = keys(found)

    if args.summary or args.list:
        pairs = collections.Counter((a, b) for _, _, a, b in found)
        if args.summary:
            print(f"{'importing layer':<12} {'imports layer':<12} count")
            for (a, b), n in sorted(pairs.items(), key=lambda kv: -kv[1]):
                print(f"{a:<12} -> {b:<12} {n}")
            print(f"total {len(found)}")
        if args.list:
            for f, m, a, b in found:
                if a == args.list:
                    print(f"{f}: {m}  ({a} -> {b})")
        return 0

    if args.update:
        baseline_file.write_text(json.dumps(current, indent=1) + "\n")
        print(f"baseline written: {len(current)} allowed violations")
        return 0

    known = set(json.loads(baseline_file.read_text())) if baseline_file.exists() else set()
    new = [k for k in current if k not in known]
    fixed = [k for k in sorted(known) if k not in set(current)]
    for k in new:
        print(f"NEW VIOLATION  {k}")
    if fixed:
        print(f"{len(fixed)} violation(s) fixed since the baseline; run with --update to lock that in")
    print(f"{len(current)} violations ({len(known)} in the baseline), {len(new)} new")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
