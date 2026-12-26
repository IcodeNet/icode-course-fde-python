"""Tests for step 3.1: job_priority, and your own tests in test_report.py, checked on your code and on planted bugs."""

import ast
import os
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

from main import Report, job_priority

HERE = Path(__file__).resolve().parent
MINE = HERE / "test_report.py"
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}


# job_priority: the specification.


def report(urgency, guest_in_room):
    return Report.model_validate({**GOOD, "urgency": urgency, "guest_in_room": guest_in_room})


def test_job_priority_puts_every_kind_of_job_in_its_place():
    kinds = [(urgency, guest) for urgency in ("low", "normal", "urgent") for guest in (False, True)]
    places = {kind: job_priority(report(*kind)) for kind in kinds}
    assert sorted(kinds, key=places.__getitem__) == [
        ("urgent", True),
        ("urgent", False),
        ("normal", True),
        ("normal", False),
        ("low", True),
        ("low", False),
    ]
    assert sorted(places.values()) == [1, 2, 3, 4, 5, 6]


# Your own tests: they must run the code, never skip, and use a fixture and parametrised cases.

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
    assert not found, f"test_report.py uses {', '.join(found)}: a test must run the code and check what it does"


def test_your_tests_use_a_fixture_and_parametrised_cases():
    functions = [node for node in ast.walk(tree()) if isinstance(node, ast.FunctionDef)]
    fixtures = {function.name for function in functions if "fixture" in decorator_names(function)}
    tests = [function for function in functions if function.name.startswith("test_")]
    used = {argument.arg for test in tests for argument in test.args.args} & fixtures
    assert used, "write a fixture with @pytest.fixture and use it in a test, by naming it as a parameter"
    assert any("parametrize" in decorator_names(test) for test in tests), "use @pytest.mark.parametrize in a test"


# Your own tests on planted bugs: each copy of main.py below has one bug, and your tests must fail on every one.


class Bug(NamedTuple):
    name: str
    what: str
    old: str = ""
    new: str = ""
    patch: str = ""


BUGS = [
    Bug(
        "room-list-not-checked",
        "every three-digit room is on the room list, so room 999 becomes a job",
        patch="main.ROOMS = frozenset(f'{number:03d}' for number in range(1000))",
    ),
    Bug(
        "room-pattern-too-loose",
        "the room pattern accepts two to four digits, so room 21 is refused for the wrong reason",
        old='pattern=r"^[0-9]{3}$"',
        new='pattern=r"^[0-9]{2,4}$"',
    ),
    Bug(
        "urgency-not-lower-cased",
        "the urgency is stripped but not lower-cased, so URGENT is refused",
        old="return value.strip().lower()",
        new="return value.strip()",
    ),
    Bug(
        "unknown-field-dropped",
        'an unknown field is dropped without a word (extra="ignore")',
        old='extra="forbid"',
        new='extra="ignore"',
    ),
    Bug(
        "guest-ignored",
        "job_priority ignores whether a guest is in the room",
        patch=(
            "real = main.job_priority\n"
            "main.job_priority = lambda report: real(report.model_copy(update={'guest_in_room': False}))"
        ),
    ),
    Bug(
        "low-and-normal-swapped",
        "job_priority puts low jobs where normal ones go, and normal ones where low ones go",
        patch=(
            "real = main.job_priority\n"
            "swap = {'low': 'normal', 'normal': 'low', 'urgent': 'urgent'}\n"
            "main.job_priority = lambda report: real(report.model_copy(update={'urgency': swap[report.urgency]}))"
        ),
    ),
]


def run_mine(folder, bug=None):
    """Run test_report.py in its own pytest, on a copy of main.py, with the bug planted when one is given."""
    source = (HERE / "main.py").read_text(encoding="utf-8")
    if bug and bug.old:
        assert bug.old in source, f"the step plants a bug by changing {bug.old} in main.py: keep that code as given"
        source = source.replace(bug.old, bug.new, 1)
    (folder / "main.py").write_text(source, encoding="utf-8")
    (folder / MINE.name).write_text(MINE.read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "pytest.ini").write_text("[pytest]\naddopts = -p no:cacheprovider\n", encoding="utf-8")
    if bug and bug.patch:
        (folder / "conftest.py").write_text(f"import main\n\n{bug.patch}\n", encoding="utf-8")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTEST_ADDOPTS", None)
    command = [sys.executable, "-m", "pytest", "-q", MINE.name]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=120, check=False)


@pytest.fixture(scope="module")
def on_your_code(tmp_path_factory):
    return run_mine(tmp_path_factory.mktemp("your-code"))


def test_your_tests_pass_on_your_code(on_your_code):
    status = on_your_code.returncode
    assert status == 0, f"test_report.py must pass on your code:\n{on_your_code.stdout[-3000:]}"


@pytest.mark.parametrize("bug", BUGS, ids=[bug.name for bug in BUGS])
def test_your_tests_catch_the_planted_bug(on_your_code, tmp_path, bug):
    assert on_your_code.returncode == 0, "first make test_report.py pass on your code"
    result = run_mine(tmp_path, bug)
    status = result.returncode
    assert status != 0, f"your tests pass with this bug planted: {bug.what}. Add a case that fails on it."
    assert status == 1, f"pytest stopped with exit status {status}, not a failing test:\n{result.stdout[-3000:]}"
