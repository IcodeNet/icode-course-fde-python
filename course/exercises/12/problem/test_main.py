"""Tests for step 1.2. The behaviour tests catch the bugs that ruff points at; the last tests run ruff itself."""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from main import Job, add_job, handover, handover_lines

HERE = Path(__file__).parent
RULES = {"E", "F", "B", "I", "UP"}


def ruff(*args):
    command = [sys.executable, "-m", "ruff", *args, "--no-cache", "--config", str(HERE / "pyproject.toml")]
    return subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=120, check=False)


def test_add_job_starts_a_new_list_each_time():
    first = add_job(Job("214", "leaking tap in the bathroom", "urgent"))
    second = add_job(Job("101", "wardrobe door sticks", "low"))
    assert second == [Job("101", "wardrobe door sticks", "low")]
    assert first == [Job("214", "leaking tap in the bathroom", "urgent")]


def test_add_job_adds_to_the_list_it_is_given():
    jobs = [Job("214", "leaking tap in the bathroom", "urgent")]
    assert add_job(Job("101", "wardrobe door sticks", "low"), jobs) is jobs
    assert len(jobs) == 2


def test_handover_leaves_out_done_jobs_and_puts_the_most_urgent_first():
    jobs = [
        Job("101", "wardrobe door sticks", "low"),
        Job("202", "TV remote missing", "low", done=True),
        Job("312", "air conditioning not working", "normal"),
        Job("214", "leaking tap in the bathroom", "urgent"),
    ]
    assert [job.room for job in handover(jobs)] == ["214", "312", "101"]


def test_handover_refuses_an_urgency_it_does_not_know():
    with pytest.raises(ValueError, match="Unknown urgency 'urgnet' for room 214"):
        handover([Job("214", "leaking tap in the bathroom", "urgnet"), Job("101", "wardrobe door sticks", "low")])


def test_handover_lines_read_like_the_handover_sheet():
    jobs = [Job("101", "wardrobe door sticks", "low"), Job("214", "leaking tap in the bathroom", "urgent")]
    assert handover_lines(jobs) == [
        "urgent: room 214, leaking tap in the bathroom",
        "low: room 101, wardrobe door sticks",
    ]


def test_a_quiet_night_says_so():
    assert handover_lines([Job("202", "TV remote missing", "low", done=True)]) == ["Nothing open."]
    assert handover_lines([]) == ["Nothing open."]


def test_the_project_turns_on_the_rules_that_find_these_bugs():
    config = tomllib.loads((HERE / "pyproject.toml").read_text(encoding="utf-8"))
    selected = set(config["tool"]["ruff"]["lint"]["select"])
    assert selected >= RULES, f"Add {sorted(RULES - selected)} to select in [tool.ruff.lint]."


def test_the_bugs_are_fixed_not_silenced():
    assert "noqa" not in (HERE / "main.py").read_text(encoding="utf-8")


def test_ruff_check_finds_nothing():
    result = ruff("check", "main.py", "test_main.py")
    assert result.returncode == 0, result.stdout + result.stderr


def test_ruff_format_would_change_nothing():
    result = ruff("format", "--check", "--diff", "main.py", "test_main.py")
    assert result.returncode == 0, result.stdout + result.stderr
