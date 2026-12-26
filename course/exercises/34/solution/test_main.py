"""Tests for step 3.3: visible_characters, and your property-based tests, checked on your code and planted bugs."""

import ast
import os
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest
from pydantic import ValidationError

from main import Report, answer, visible_characters

HERE = Path(__file__).resolve().parent
MINE = HERE / "test_properties.py"
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}


# visible_characters and the rule that uses it: the specification, by example.


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("leaking tap", 10),
        ("0 0", 2),
        ("\x7f\x7f\x7f", 0),
        ("\x00\x00\x00", 0),
        ("00\x1f", 2),
        ("a\u200bb\u200bc", 3),
        ("\u3000\u3000\u3000", 0),
        ("βρύση", 5),
        ("€5!", 3),
        ("", 0),
    ],
    ids=[
        "words",
        "two-digits-and-a-space",
        "deletes",
        "nuls",
        "unit-separator",
        "zero-width-spaces",
        "wide-spaces",
        "greek",
        "symbols",
        "empty",
    ],
)
def test_visible_characters(text, count):
    assert visible_characters(text) == count


@pytest.mark.parametrize("issue", ["0 0", "\x7f\x7f\x7f", "ab\u200b\u200b", "a\u00a0\u00a0b"])
def test_an_issue_with_fewer_than_three_visible_characters_is_refused(issue):
    with pytest.raises(ValidationError) as error:
        Report.model_validate({**GOOD, "issue": issue})
    assert [(detail["loc"], detail["type"]) for detail in error.value.errors()] == [(("issue",), "too_few_visible")]


def test_the_answer_says_what_is_wrong_with_the_issue():
    status, reply = answer('{"room": "214", "issue": "0 0", "urgency": "low"}')
    assert (status, reply) == (
        422,
        {"errors": [{"field": "issue", "problem": "must have at least 3 characters that a person can see"}]},
    )


@pytest.mark.parametrize("issue", ["tap", "βρύση που στάζει", "kran cieknie w łazience", "€50 bill"])
def test_an_issue_a_person_can_read_is_accepted(issue):
    assert Report.model_validate({**GOOD, "issue": issue}).issue == issue


# Your own tests: they must run the code, never skip, and be property-based.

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
    assert not found, f"test_properties.py uses {', '.join(found)}: a test must run the code and check what it does"


def test_your_tests_are_property_based():
    functions = [node for node in ast.walk(tree()) if isinstance(node, ast.FunctionDef)]
    # pytest collects only functions whose name starts with test, so a decorated helper is not a property test.
    tests = [function for function in functions if function.name.startswith("test")]
    properties = [function for function in tests if "given" in decorator_names(function)]
    assert len(properties) >= 3, "write at least three tests with @given, one for each property in the lesson"


# Your own tests on planted bugs: each copy of main.py below has one bug, and your tests must fail on every one.


class Bug(NamedTuple):
    name: str
    what: str
    old: str = ""
    new: str = ""
    patch: str = ""


BUGS = [
    Bug(
        "counts-every-character",
        "visible_characters counts every character, as min_length does, so three DELETE characters are an issue",
        patch="main.visible_characters = len",
    ),
    Bug(
        "counts-control-characters",
        "visible_characters counts every character that is not a space, so control characters count as visible",
        patch="main.visible_characters = lambda text: sum(1 for character in text if not character.isspace())",
    ),
    Bug(
        "ascii-only",
        "visible_characters counts only the letters and digits of English (ASCII), so an issue in Greek is refused",
        patch=(
            "main.visible_characters = lambda text: sum(\n"
            "    1 for character in text if character.isascii() and character.isalnum()\n"
            ")"
        ),
    ),
    Bug(
        "crash-on-urgency-that-is-not-text",
        "answer crashes with AttributeError when the urgency is not text, the mistake that step 2.2 warns about",
        patch=(
            "import json\n"
            "real = main.answer\n"
            "def answer(body):\n"
            "    try:\n"
            "        data = json.loads(body)\n"
            "    except ValueError:\n"
            "        data = None\n"
            "    if isinstance(data, dict) and 'urgency' in data:\n"
            "        data['urgency'].lower()\n"
            "    return real(body)\n"
            "main.answer = answer"
        ),
    ),
]


def run_mine(folder, bug=None):
    """Run test_properties.py in its own pytest, on a copy of main.py, with the bug planted when one is given."""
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
    # A fixed seed makes Hypothesis try the same inputs on every run, so the check gives the same result each time.
    command = [sys.executable, "-m", "pytest", "-q", "--hypothesis-seed=0", MINE.name]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=120, check=False)


@pytest.fixture(scope="module")
def on_your_code(tmp_path_factory):
    return run_mine(tmp_path_factory.mktemp("your-code"))


def test_your_tests_pass_on_your_code(on_your_code):
    status = on_your_code.returncode
    assert status == 0, f"test_properties.py must pass on your code:\n{on_your_code.stdout[-3000:]}"


@pytest.mark.parametrize("bug", BUGS, ids=[bug.name for bug in BUGS])
def test_your_tests_catch_the_planted_bug(on_your_code, tmp_path, bug):
    assert on_your_code.returncode == 0, "first make test_properties.py pass on your code"
    result = run_mine(tmp_path, bug)
    status = result.returncode
    assert status != 0, f"your tests pass with this bug planted: {bug.what}. Add a case that fails on it."
    assert status == 1, f"pytest stopped with exit status {status}, not a failing test:\n{result.stdout[-3000:]}"
