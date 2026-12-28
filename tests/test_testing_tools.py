"""What the Module 3 lessons say about httpx, Hypothesis and coverage, checked against the installed libraries.

Each test names the step whose lesson makes the claim. They run offline.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from hypothesis import settings

ROOT = Path(__file__).resolve().parents[1]
EXERCISES = ROOT / "course" / "exercises"


def pytest_in(folder, *args):
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTEST_ADDOPTS", None)
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=300, check=False)


# Step 3.2


def test_a_client_sends_its_timeout_with_each_request_and_none_means_no_limit():
    seen = []

    def fake(request):
        seen.append(request.extensions["timeout"])
        return httpx.Response(200)

    for timeout in (httpx.Timeout(5.0, connect=2.0), None):
        httpx.Client(transport=httpx.MockTransport(fake), timeout=timeout).get("https://rota.acme-hotels.test/")
    assert seen == [
        {"connect": 2.0, "read": 5.0, "write": 5.0, "pool": 5.0},
        {"connect": None, "read": None, "write": None, "pool": None},
    ]


def test_httpx_gives_a_client_a_five_second_timeout_by_default():
    assert httpx.Client().timeout == httpx.Timeout(5.0)


def test_mock_transport_never_waits_so_a_sleeping_fake_is_not_stopped_by_the_timeout():
    def slow(request):
        time.sleep(0.2)
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(slow), timeout=0.01)
    assert client.get("https://rota.acme-hotels.test/").status_code == 200


def test_an_error_raised_by_a_fake_reaches_the_caller_unchanged():
    def fake(request):
        raise httpx.ReadTimeout("fake", request=request)

    with pytest.raises(httpx.ReadTimeout):
        httpx.Client(transport=httpx.MockTransport(fake)).get("https://rota.acme-hotels.test/")


def test_the_two_families_of_httpx_errors():
    assert issubclass(httpx.ReadTimeout, httpx.TimeoutException)
    assert issubclass(httpx.ConnectTimeout, httpx.TimeoutException)
    assert issubclass(httpx.TimeoutException, httpx.TransportError)
    assert issubclass(httpx.ConnectError, httpx.TransportError)
    assert not issubclass(httpx.ConnectError, httpx.TimeoutException)


# Step 3.3


def load(step, variant="solution"):
    spec = importlib.util.spec_from_file_location(f"step_{step}_{variant}", EXERCISES / step / variant / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_step_2_2s_model_accepts_issues_that_no_one_can_read():
    report = load("22").Report
    for issue in ("\x7f\x7f\x7f", "0 0"):
        assert report.model_validate({"room": "214", "issue": issue, "urgency": "low"}).issue == issue


def test_hypothesis_tries_100_inputs_per_test_by_default():
    assert settings.default.max_examples == 100


def test_hypothesis_finds_and_shrinks_the_invisible_issue_in_step_2_2s_model(tmp_path):
    shutil.copy(EXERCISES / "22" / "solution" / "main.py", tmp_path / "main.py")
    shutil.copy(EXERCISES / "34" / "solution" / "test_properties.py", tmp_path / "test_properties.py")
    test = "test_properties.py::test_an_issue_that_no_one_can_see_is_refused"
    result = pytest_in(tmp_path, "--hypothesis-seed=0", test)
    assert result.returncode == 1
    assert "Failed: DID NOT RAISE ValidationError" in result.stdout
    assert "Failing test case: test_an_issue_that_no_one_can_see_is_refused(" in result.stdout
    assert "issue='\\x7f\\x7f\\x7f'," in result.stdout
    assert (tmp_path / ".hypothesis").is_dir()


def test_str_strip_whitespace_keeps_a_delete_character():
    report = load("22").Report
    assert report.model_validate({"room": "214", "issue": " abc\x7f ", "urgency": "low"}).issue == "abc\x7f"


# Step 3.4

SOLUTION_36 = (EXERCISES / "36" / "solution" / "main.py").read_text(encoding="utf-8")
COLLEAGUE = (EXERCISES / "36" / "problem" / "test_shifts.py").read_text(encoding="utf-8")
CORRECT_LINE = "        return start <= at < end\n"
NIGHT_LINE = "    return at >= start or at < end\n"
BUGGY = {
    "end-included": (CORRECT_LINE, "        return start <= at <= end\n"),
    "start-excluded": (CORRECT_LINE, "        return start < at < end\n"),
    "night-stops-at-midnight": (NIGHT_LINE, "    return at >= start\n"),
    "night-all-day": (NIGHT_LINE, "    return at >= start or at >= end\n"),
}


def coverage_of(folder, source, tests):
    (folder / "main.py").write_text(source, encoding="utf-8")
    (folder / "test_shifts.py").write_text(tests, encoding="utf-8")
    result = pytest_in(folder, "--cov=main", "--cov-branch", "--cov-report=json:coverage.json", "test_shifts.py")
    report = json.loads((folder / "coverage.json").read_text(encoding="utf-8"))["files"]["main.py"]
    return result, report


def test_the_colleagues_tests_cover_all_of_on_shift_and_70_percent_of_the_file(tmp_path):
    result, report = coverage_of(tmp_path, SOLUTION_36, COLLEAGUE)
    assert result.returncode == 0
    summary = report["functions"]["on_shift"]["summary"]
    assert (summary["percent_statements_covered"], summary["percent_branches_covered"]) == (100.0, 100.0)
    assert report["summary"]["percent_covered_display"] == "70"
    assert report["missing_lines"] == [34, 38, 39, 43]
    assert report["summary"]["num_partial_branches"] == 1


@pytest.mark.parametrize("bug", sorted(BUGGY))
def test_with_each_bug_the_colleagues_tests_pass_at_100_percent_of_on_shift(tmp_path, bug):
    old, new = BUGGY[bug]
    assert old in SOLUTION_36
    result, report = coverage_of(tmp_path, SOLUTION_36.replace(old, new, 1), COLLEAGUE)
    assert result.returncode == 0, result.stdout
    summary = report["functions"]["on_shift"]["summary"]
    assert (summary["percent_statements_covered"], summary["percent_branches_covered"]) == (100.0, 100.0)


def test_taking_out_the_asserts_leaves_the_coverage_the_same(tmp_path):
    _, with_asserts = coverage_of(tmp_path, SOLUTION_36, COLLEAGUE)
    _, without = coverage_of(tmp_path, SOLUTION_36, COLLEAGUE.replace("assert not ", "").replace("assert ", ""))
    assert without["executed_lines"] == with_asserts["executed_lines"]
    assert without["executed_branches"] == with_asserts["executed_branches"]


def test_a_part_of_a_condition_that_never_runs_is_not_counted(tmp_path):
    # The colleague's only night-shift case is 23:30, decided by `at >= start` alone: `at < end` never runs.
    assert "time(22, 0), time(6, 0), time(23, 30)" in COLLEAGUE
    assert COLLEAGUE.count("time(22, 0), time(6, 0)") == 1
    _, report = coverage_of(tmp_path, SOLUTION_36, COLLEAGUE)
    assert report["functions"]["on_shift"]["summary"]["percent_covered"] == 100.0


# Every Module 3 solution passes mypy in strict mode, with the Pydantic plugin where the step uses Pydantic.


@pytest.mark.parametrize("step", ["30", "32", "34", "36"])
def test_mypy_strict_passes_on_each_module_3_solution(tmp_path, step):
    solution = EXERCISES / step / "solution"
    command = [sys.executable, "-m", "mypy", "--cache-dir", str(tmp_path / "cache"), "main.py"]
    result = subprocess.run(command, cwd=solution, capture_output=True, text=True, timeout=300, check=False)
    assert result.returncode == 0, f"step folder {step}: {result.stdout}{result.stderr}"
    settings_text = (solution / "pyproject.toml").read_text(encoding="utf-8")
    assert "strict = true" in settings_text
    uses_pydantic = "pydantic" in (solution / "main.py").read_text(encoding="utf-8")
    assert ('plugins = ["pydantic.mypy"]' in settings_text) is uses_pydantic
