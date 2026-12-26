"""Tests for step 0.1. The last test asks the tools on this computer, so it also checks your set-up."""

import pytest

from main import FIX, NEEDED, ask_tools, parse_version, readiness

READY = {
    "python": "3.12.4 (main, Jun  6 2024, 18:26:44) [GCC 11.4.0]",
    "uv": "uv 0.14.0 (x86_64-unknown-linux-gnu)",
    "ruff": "ruff 0.17.8",
    "mypy": "mypy 2.5.0 (compiled: yes)",
}


@pytest.mark.parametrize(
    ("text", "version"),
    [
        ("uv 0.14.0 (x86_64-unknown-linux-gnu)", (0, 14, 0)),
        ("ruff 0.17.8", (0, 17, 8)),
        ("mypy 2.5.0 (compiled: yes)", (2, 5, 0)),
        ("3.12.4 (main, Jun  6 2024, 18:26:44) [GCC 11.4.0]", (3, 12, 4)),
        ("Python 3.13", (3, 13, 0)),
    ],
)
def test_reads_the_version_from_each_tool(text, version):
    assert parse_version(text) == version


def test_text_with_no_version_is_an_error():
    with pytest.raises(ValueError, match="No version in: command not found"):
        parse_version("command not found")


def test_a_computer_with_every_tool_is_ready():
    assert readiness(READY) == []


def test_a_missing_tool_says_what_to_run():
    assert readiness({**READY, "mypy": None}) == [f"mypy is missing: {FIX}"]
    assert readiness({"python": READY["python"]}) == [f"{tool} is missing: {FIX}" for tool in ("uv", "ruff", "mypy")]


def test_versions_compare_as_numbers_not_text():
    # As text, "0.9.30" sorts after "0.14.0", because "9" comes after "1".
    assert readiness({**READY, "uv": "uv 0.9.30"}) == [f"uv 0.9.30 is older than 0.14.0: {FIX}"]
    assert readiness({**READY, "ruff": "ruff 0.100.0"}) == []


def test_an_old_python_is_reported_first():
    old = {**READY, "python": "3.11.9 (main)", "ruff": "ruff 0.16.0"}
    assert readiness(old) == [f"python 3.11.9 is older than 3.12.0: {FIX}", f"ruff 0.16.0 is older than 0.17.8: {FIX}"]


def test_this_computer_is_ready():
    found = ask_tools()
    assert set(found) == set(NEEDED)
    assert readiness(found) == [], "\n".join(readiness(found))
