#!/usr/bin/env python3
"""Runs every offline check of the Python backend in one go. Standard library only.

    python3 tools/check.py          # format, lint, imports, tests, layering, smoke self-test
    python3 tools/check.py --quick  # skip the unit tests

It uses the tools of src/.venv. Exit code 0 only if every step passes.
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
PY = str(SRC / ".venv" / "bin" / "python3")


# The property tests of the protocol parser are plain pytest functions (they need `hypothesis`)
PYTEST_FILES = ["app/daas/proxy/test_syntax.py"]


def has_pytest_and_hypothesis() -> bool:
    return subprocess.run([PY, "-c", "import pytest, hypothesis"], capture_output=True, check=False).returncode == 0


def test_modules() -> list[str]:
    skip = ["app/plugins/testing", *(f.removesuffix(".py").removeprefix("app/") for f in PYTEST_FILES)]  # a demo plugin, pytest files
    files = sorted(p.relative_to(SRC).as_posix() for p in (SRC / "app").rglob("test_*.py"))
    return [f.removesuffix(".py").replace("/", ".") for f in files if not any(s in f for s in skip)]


def steps(quick: bool):
    yield "format (black)", [PY, "-m", "black", "--check", "-q", "app", "main.py"], SRC
    yield "lint (flake8 errors and unused names)", [PY, "-m", "flake8", "--select=E9,F", "app", "main.py"], SRC
    yield "the app imports", [PY, "-c", "import main"], SRC
    if not quick:
        yield "unit tests", [PY, "-m", "unittest", *test_modules()], SRC
    if not quick:
        if has_pytest_and_hypothesis():
            yield "parser property tests (pytest)", [PY, "-m", "pytest", "-q", "--import-mode=importlib", "-p", "no:cacheprovider", "-o", "pythonpath=.", *PYTEST_FILES], SRC
        else:
            print("note: pytest or hypothesis is not installed, the parser property tests are skipped (pip install -e 'src[dev]')")
    yield "layering rules (ratchet)", [sys.executable, "-I", str(REPO / "tools" / "layers.py")], REPO
    yield "smoke script self-test", [sys.executable, "-I", str(REPO / "tools" / "smoke.py"), "--selftest"], REPO
    yield "bench script self-test", [sys.executable, "-I", str(REPO / "tools" / "bench.py"), "--selftest"], REPO


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="skip the unit tests")
    args = ap.parse_args()
    failed = []
    for name, cmd, cwd in steps(args.quick):
        started = time.monotonic()
        result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
        ok = result.returncode == 0
        print(f"{'PASS' if ok else 'FAIL'}  {name:<42} {time.monotonic() - started:5.1f}s")
        if not ok:
            failed.append(name)
            print("\n".join("      " + line for line in (result.stdout + result.stderr).strip().splitlines()[-12:]))
    print(f"\n{'ALL CHECKS PASSED' if not failed else 'FAILED: ' + ', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
