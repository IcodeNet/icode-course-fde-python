"""Each lesson's tests catch the mistakes the fixes below guard against.

Every case copies a step's solution, plants one bug in one of its files, runs the step's own tests on the copy and
expects them to fail on a test's own check. A planted bug that the tests do not catch is a gap in the specification.
The cases marked GIVEN plant the bug in a copy of rota.py, the file the Module 5 and 6 steps are given, and run
tests/test_given_rota.py on it.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXERCISES = ROOT / "course" / "exercises"
GIVEN = "given rota.py"
# A line of pytest's report for a test that failed on its own check (an assert, pytest.fail or pytest.raises), not
# on an exception from the code: "E   assert ...", "E   AssertionError: ..." or "E   Failed: ...".
CAUGHT = re.compile(r"^E\s+(assert\b|AssertionError\b|Failed:)", re.MULTILINE)

# (step, what the bug is, the file, text in it, the text that replaces it)
PLANTED = [
    (
        "32",
        "the rota key is sent over http",
        "main.py",
        'ROTA_URL = "https://',
        'ROTA_URL = "http://',
    ),
    (
        "46",
        "a Retry-After year too large for a date raises OverflowError",
        "main.py",
        "except (TypeError, ValueError, OverflowError):",
        "except (TypeError, ValueError):",
    ),
    (
        "60",
        "a job number too large for SQLite is sent to it",
        "main.py",
        "    return number if number <= LARGEST_NUMBER else 0\n",
        "    return number\n",
    ),
    (
        "60",
        "a job id too long for int() is read with int()",
        "main.py",
        '    if len(digits.lstrip("0")) > len(str(LARGEST_NUMBER)):\n        return 0\n',
        "",
    ),
    (
        "62",
        "a job number too large for SQLite is sent to it",
        "main.py",
        "    return number if number <= LARGEST_NUMBER else 0\n",
        "    return number\n",
    ),
    (
        "65",
        "a move that changes nothing in the row skips the version check",
        "main.py",
        '            flag_modified(record, "status")\n',
        "",
    ),
    (
        "66",
        "a job finished before migration 0004 stays open for ever",
        "main.py",
        ' and not (record.status == "done" and record.number not in ever_done)',
        "",
    ),
    (
        "67",
        "the workflow installs the newest uv",
        "ci.yml",
        "          version: '0.14.0'\n",
        "",
    ),
    (
        "67",
        "the handover leaves out the jobs from before migration 0004",
        "HANDOVER.md",
        "- A database upgraded to [migration 0004](migrations/versions/0004_versions_and_history.py)",
        "- A database upgraded to the migration with versions and history",
    ),
    (
        GIVEN,
        "a sleep that ends after the deadline starts the call",
        "rota.py",
        "            if latest is not None and self.clock() > latest:\n                return False\n",
        "",
    ),
    (
        GIVEN,
        "the rota key is sent over http",
        "rota.py",
        'ROTA_URL = "https://',
        'ROTA_URL = "http://',
    ),
    (
        GIVEN,
        "a Retry-After year too large for a date raises OverflowError",
        "rota.py",
        "except (TypeError, ValueError, OverflowError):",
        "except (TypeError, ValueError):",
    ),
]


def planted(path, old, new):
    source = path.read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the text to replace is not in {path.name} once: {old!r}"
    path.write_text(source.replace(old, new), encoding="utf-8")


@pytest.mark.parametrize(
    ("step", "bug", "name", "old", "new"), PLANTED, ids=[f"{step}: {bug}" for step, bug, *_ in PLANTED]
)
def test_the_steps_tests_catch_the_planted_bug(step, bug, name, old, new, tmp_path):
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short"]
    if step == GIVEN:
        copy = tmp_path / name
        shutil.copy(EXERCISES / "52" / "solution" / name, copy)
        planted(copy, old, new)
        options = {"cwd": ROOT, "env": {**os.environ, "GIVEN_ROTA": str(copy)}}
        command.append(str(ROOT / "tests" / "test_given_rota.py"))
    else:
        copy = tmp_path / step
        shutil.copytree(EXERCISES / step / "solution", copy, ignore=shutil.ignore_patterns("__pycache__", ".*"))
        planted(copy / name, old, new)
        options = {"cwd": copy}
    result = subprocess.run(command, capture_output=True, text=True, timeout=300, **options)
    assert result.returncode == 1, f"{step}: the tests pass with the bug '{bug}':\n{result.stdout[-2000:]}"
    # Caught means a test's own check failed: an assertion, or pytest.fail and pytest.raises. A test that only
    # crashes on the bug proves nothing about the specification.
    assert CAUGHT.search(result.stdout), f"{step}: the bug '{bug}' only crashes the tests:\n{result.stdout[-2000:]}"
