"""Tests for step 3.4: on_shift, how much of it your tests run, and whether they catch the planted bugs."""

import ast
import json
import os
import re
import subprocess
import sys
from datetime import time
from pathlib import Path
from typing import NamedTuple

import pytest

from main import on_shift, who_is_on

HERE = Path(__file__).resolve().parent
MINE = HERE / "test_shifts.py"


# on_shift and who_is_on: the specification.


def test_a_day_shift_includes_its_start_and_not_its_end():
    assert [on_shift(time(6, 0), time(14, 0), time(hour, 0)) for hour in (5, 6, 13, 14)] == [False, True, True, False]


def test_a_night_shift_runs_across_midnight():
    hours = (21, 22, 23, 0, 3, 5, 6, 12)
    expected = [False, True, True, True, True, True, False, False]
    assert [on_shift(time(22, 0), time(6, 0), time(hour, 0)) for hour in hours] == expected


def test_a_shift_that_ends_at_midnight_is_over_at_midnight():
    assert on_shift(time(16, 0), time(0, 0), time(23, 59))
    assert not on_shift(time(16, 0), time(0, 0), time(0, 0))


def test_a_shift_whose_start_equals_its_end_lasts_24_hours():
    assert all(on_shift(time(8, 0), time(8, 0), time(hour, 0)) for hour in range(24))


def test_who_is_on_at_the_handovers():
    assert who_is_on(time(6, 0)) == ["Robin, engineer", "Sam, duty manager on call"]
    assert who_is_on(time(14, 0)) == ["Alex, engineer", "Sam, duty manager on call"]
    assert who_is_on(time(2, 0)) == ["Kit, night engineer", "Sam, duty manager on call"]


# Your own tests: they must run the code, never skip, and run every line and branch of on_shift.

# Names that skip a test, expect it to fail, or look at files, the environment or the code's text instead of running it.
# A test that uses one can pass without checking the behaviour, so the step refuses them. Names are matched whole.
REFUSED_NAMES = {
    "skip",
    "skipif",
    "xfail",
    "importorskip",
    "inspect",
    "getsource",
    "open",
    "read_text",
    "read_bytes",
    "Path",
    "os",
    "sys",
    "glob",
    "subprocess",
    "importlib",
    "environ",
    "getenv",
}


def tree():
    return ast.parse(MINE.read_text(encoding="utf-8"))


def names(node):
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            yield child.id
        elif isinstance(child, ast.Attribute):
            yield child.attr
        elif isinstance(child, ast.alias):
            yield from child.name.split(".")


def decorator_names(function):
    return {name for decorator in function.decorator_list for name in names(decorator)}


def test_your_tests_never_skip_or_read_the_code():
    found = sorted({name for name in names(tree()) if name in REFUSED_NAMES or name.startswith("__")})
    assert not found, f"test_shifts.py uses {', '.join(found)}: a test must run the code and check what it does"


def test_main_marks_no_line_to_leave_out_of_coverage():
    # A "pragma: no cover" comment tells coverage.py to leave a line out of the count, which would hide untested code.
    source = (HERE / "main.py").read_text(encoding="utf-8")
    assert not re.search(r"\bpragma:\s*no\s+(cover|branch)\b", source), "remove the pragma comment from main.py"


@pytest.fixture(scope="module")
def coverage(tmp_path_factory):
    """How much of on_shift your tests run: coverage.py's summary for the function, as pytest-cov reports it."""
    folder = tmp_path_factory.mktemp("coverage")
    result = run_mine(folder, options=["--cov=main", "--cov-branch", "--cov-report=json:coverage.json"])
    assert result.returncode == 0, f"test_shifts.py must pass on your code:\n{result.stdout[-3000:]}"
    report = json.loads((folder / "coverage.json").read_text(encoding="utf-8"))
    return report["files"]["main.py"]["functions"]["on_shift"]["summary"]


def test_your_tests_run_every_line_of_on_shift(coverage):
    assert coverage["missing_lines"] == 0, f"{coverage['missing_lines']} lines of on_shift never run in your tests"


def test_your_tests_take_every_branch_of_on_shift(coverage):
    missing = coverage["missing_branches"]
    assert missing == 0, f"{missing} branches of on_shift (an if that is true or false) never run in your tests"


# Your own tests on planted bugs: each copy of main.py below has one bug, and your tests must fail on every one.


class Bug(NamedTuple):
    name: str
    what: str
    old: str = ""
    new: str = ""
    patch: str = ""


BUGS = [
    Bug(
        "end-included",
        "a shift is still under way at its end, so at 14:00 both the early and the late engineer are on",
        patch="real = main.on_shift\nmain.on_shift = lambda start, end, at: real(start, end, at) or at == end",
    ),
    Bug(
        "start-excluded",
        "a shift is not yet under way at its start, so at 14:00 no engineer is on",
        patch=(
            "real = main.on_shift\n"
            "main.on_shift = lambda start, end, at: real(start, end, at) and (at != start or start == end)"
        ),
    ),
    Bug(
        "night-stops-at-midnight",
        "a night shift ends at midnight, so the night engineer is off at 02:00",
        patch=(
            "real = main.on_shift\n"
            "main.on_shift = lambda start, end, at: real(start, end, at) and not (start > end and at < end)"
        ),
    ),
    Bug(
        "night-all-day",
        "a night shift is under way all day as well, so the night engineer is on at 12:00",
        patch=(
            "real = main.on_shift\n"
            "main.on_shift = lambda start, end, at: real(start, end, at) or (start > end and at >= end)"
        ),
    ),
]


def run_mine(folder, bug=None, options=()):
    """Run test_shifts.py in its own pytest, on a copy of main.py, with the bug planted when one is given."""
    source = (HERE / "main.py").read_text(encoding="utf-8")
    if bug and bug.old:
        assert bug.old in source, f"the step plants a bug by changing {bug.old} in main.py: keep that code as given"
        source = source.replace(bug.old, bug.new, 1)
    (folder / "main.py").write_text(source, encoding="utf-8")
    (folder / MINE.name).write_text(MINE.read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "pytest.ini").write_text("[pytest]\naddopts = -p no:cacheprovider\n", encoding="utf-8")
    if bug and bug.patch:
        (folder / "conftest.py").write_text(f"import main\n\n{bug.patch}\n", encoding="utf-8")
    # The run's own coverage data file, in its folder, so that an outer coverage run's file is never mixed in.
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "COVERAGE_FILE": str(folder / ".coverage")}
    env.pop("PYTEST_ADDOPTS", None)
    command = [sys.executable, "-m", "pytest", "-q", *options, MINE.name]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=120, check=False)


@pytest.fixture(scope="module")
def on_your_code(tmp_path_factory):
    return run_mine(tmp_path_factory.mktemp("your-code"))


def test_your_tests_pass_on_your_code(on_your_code):
    status = on_your_code.returncode
    assert status == 0, f"test_shifts.py must pass on your code:\n{on_your_code.stdout[-3000:]}"


@pytest.mark.parametrize("bug", BUGS, ids=[bug.name for bug in BUGS])
def test_your_tests_catch_the_planted_bug(on_your_code, tmp_path, bug):
    assert on_your_code.returncode == 0, "first make test_shifts.py pass on your code"
    result = run_mine(tmp_path, bug)
    status = result.returncode
    assert status != 0, f"your tests pass with this bug planted: {bug.what}. Add a case that fails on it."
    assert status == 1, f"pytest stopped with exit status {status}, not a failing test:\n{result.stdout[-3000:]}"
