"""Tests for step 1.3. The behaviour tests come first; the last tests run mypy and ruff on main.py."""

import subprocess
import sys
import tomllib
from pathlib import Path
from typing import get_args

from main import ROOMS, TONIGHT, Job, Room, Urgency, directions, engineer_round, find_room

HERE = Path(__file__).parent


def run(*command):
    return subprocess.run(
        [sys.executable, "-m", *command], cwd=HERE, capture_output=True, text=True, timeout=180, check=False
    )


def test_find_room_returns_the_room_or_none():
    assert find_room("214") == Room("214", 2, "garden")
    assert find_room("999") is None


def test_directions_to_a_room_on_the_list():
    job = Job("214", "leaking tap in the bathroom", "urgent")
    assert directions(job) == "Floor 2, garden wing: room 214, leaking tap in the bathroom (urgent)"


def test_directions_to_a_room_that_is_not_on_the_list():
    job = Job("999", "no hot water", "urgent")
    assert directions(job) == "Room 999 is not on the room list: check with reception"


def test_tonights_jobs_use_only_known_urgencies():
    assert {job.urgency for job in TONIGHT} <= set(get_args(Urgency))


def test_the_round_goes_floor_by_floor_and_ends_with_unknown_rooms():
    assert engineer_round(TONIGHT) == [
        "Floor 1, river wing: room 101, wardrobe door sticks (low)",
        "Floor 2, garden wing: room 214, leaking tap in the bathroom (urgent)",
        "Floor 3, river wing: room 312, air conditioning not working (normal)",
        "Room 999 is not on the room list: check with reception",
    ]


def test_the_round_orders_rooms_on_the_same_floor():
    jobs = [Job("215", "shower drains slowly", "normal"), Job("214", "leaking tap in the bathroom", "low")]
    assert [line.split(": room ")[1][:3] for line in engineer_round(jobs)] == ["214", "215"]
    assert set(ROOMS) >= {"214", "215"}


def test_an_empty_round_is_empty():
    assert engineer_round([]) == []


def test_mypy_runs_in_strict_mode():
    config = tomllib.loads((HERE / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["tool"]["mypy"].get("strict") is True, "Add strict = true to [tool.mypy] in pyproject.toml."


def test_nothing_is_hidden_from_mypy():
    source = (HERE / "main.py").read_text(encoding="utf-8")
    assert "type: ignore" not in source
    assert "Any" not in source


def test_mypy_finds_nothing(tmp_path):
    result = run("mypy", "--config-file", "pyproject.toml", "--cache-dir", str(tmp_path), "main.py")
    assert result.returncode == 0, result.stdout + result.stderr


def test_ruff_finds_nothing():
    result = run("ruff", "check", "--no-cache", "--config", "pyproject.toml", "main.py")
    assert result.returncode == 0, result.stdout + result.stderr
