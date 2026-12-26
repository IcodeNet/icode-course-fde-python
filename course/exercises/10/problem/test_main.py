"""Tests for step 1.1. The first tests use small examples; the rest check the project you make in this folder.

None of them runs `uv add` or needs the network: they read pyproject.toml and uv.lock, and run `uv lock --check
--offline`, which answers from the lock file alone.
"""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from main import PROJECT, lock_problems, split_requirement

HERE = Path(__file__).parent
MAKE_IT = "Make the project first, in this folder: see the Hands-on section of the lesson."

PYPROJECT = {
    "project": {"name": "acme-maintenance", "requires-python": ">=3.12", "dependencies": ["pydantic>=2.14"]},
    "dependency-groups": {"dev": ["pytest>=9.2.0"]},
}


def lock_for(requires_dist, requires_dev, requires_python=">=3.12"):
    return {
        "version": 1,
        "requires-python": requires_python,
        "package": [
            {"name": "annotated-types", "version": "0.7.0"},
            {
                "name": "acme-maintenance",
                "version": "0.1.0",
                "metadata": {"requires-dist": requires_dist, "requires-dev": requires_dev},
            },
        ],
    }


IN_STEP = lock_for([{"name": "pydantic", "specifier": ">=2.14"}], {"dev": [{"name": "pytest", "specifier": ">=9.2.0"}]})


@pytest.mark.parametrize(
    ("requirement", "parts"),
    [
        ("pydantic>=2.14.4", ("pydantic", ">=2.14.4")),
        ("pytest", ("pytest", "")),
        ("uvicorn[standard]>=0.30", ("uvicorn", ">=0.30")),
        ("Typing_Extensions >= 4.12", ("typing-extensions", ">=4.12")),
        ("httpx>=0.28,<1", ("httpx", ">=0.28,<1")),
        ("tomli>=2; python_version < '3.11'", ("tomli", ">=2")),
    ],
)
def test_splits_a_requirement_into_name_and_specifier(requirement, parts):
    assert split_requirement(requirement) == parts


def test_a_lock_in_step_has_no_problems():
    assert lock_problems(PYPROJECT, IN_STEP) == []


def test_a_dependency_added_after_locking_is_reported():
    pyproject = {**PYPROJECT, "project": {**PYPROJECT["project"], "dependencies": ["pydantic>=2.14", "httpx>=0.28"]}}
    assert lock_problems(pyproject, IN_STEP) == ["httpx>=0.28 is in pyproject.toml but not in uv.lock"]


def test_a_dependency_removed_after_locking_is_reported():
    pyproject = {**PYPROJECT, "project": {**PYPROJECT["project"], "dependencies": []}}
    assert lock_problems(pyproject, IN_STEP) == ["pydantic>=2.14 is in uv.lock but not in pyproject.toml"]


def test_a_changed_specifier_is_reported_both_ways():
    pyproject = {**PYPROJECT, "project": {**PYPROJECT["project"], "dependencies": ["pydantic>=2.15"]}}
    assert lock_problems(pyproject, IN_STEP) == [
        "pydantic>=2.15 is in pyproject.toml but not in uv.lock",
        "pydantic>=2.14 is in uv.lock but not in pyproject.toml",
    ]


def test_a_dependency_group_is_checked_and_named():
    pyproject = {**PYPROJECT, "dependency-groups": {"dev": ["pytest>=9.2.0", "ruff>=0.17.8"]}}
    assert lock_problems(pyproject, IN_STEP) == ["ruff>=0.17.8 (group dev) is in pyproject.toml but not in uv.lock"]


def test_names_are_compared_in_their_standard_form():
    pyproject = {**PYPROJECT, "project": {**PYPROJECT["project"], "dependencies": ["Pydantic >= 2.14"]}}
    assert lock_problems(pyproject, IN_STEP) == []


def test_a_different_python_requirement_is_reported():
    lock = {**IN_STEP, "requires-python": ">=3.11"}
    assert lock_problems(PYPROJECT, lock) == ["requires-python is >=3.12 in pyproject.toml and >=3.11 in uv.lock"]


def test_a_lock_without_the_project_says_so_and_nothing_else():
    lock = {**IN_STEP, "package": [{"name": "annotated-types", "version": "0.7.0"}]}
    assert lock_problems(PYPROJECT, lock) == ["acme-maintenance is not in uv.lock"]


# Your project, in this folder.


def read_toml(name):
    path = HERE / name
    assert path.exists(), f"There is no {name} here. {MAKE_IT}"
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_your_project_is_named_and_needs_python_3_12():
    project = read_toml("pyproject.toml")["project"]
    assert project["name"] == PROJECT
    assert project["requires-python"] == ">=3.12"


def test_your_project_is_a_package_in_the_src_layout():
    pyproject = read_toml("pyproject.toml")
    assert "build-backend" in pyproject.get("build-system", {}), "Make the project with `uv init --package`."
    assert (HERE / "src" / "acme_maintenance" / "__init__.py").exists(), "Make the project with `uv init --package`."


def test_your_project_depends_on_httpx():
    names = [split_requirement(r)[0] for r in read_toml("pyproject.toml")["project"].get("dependencies", [])]
    assert "httpx" in names, "Add it with `uv add httpx`."


def test_your_project_has_its_tools_in_the_dev_group():
    dev = read_toml("pyproject.toml").get("dependency-groups", {}).get("dev", [])
    assert {split_requirement(r)[0] for r in dev} >= {"pytest", "ruff", "mypy"}, "Add them with `uv add --dev`."


def test_your_lock_file_is_in_step_with_pyproject():
    assert lock_problems(read_toml("pyproject.toml"), read_toml("uv.lock")) == []


def test_your_lock_file_pins_one_exact_version_of_each_package():
    packages = read_toml("uv.lock")["package"]
    names = [package["name"] for package in packages]
    assert len(names) == len(set(names))
    assert all(package.get("version") for package in packages)
    assert "httpx" in names


def test_uv_agrees_that_the_lock_file_is_up_to_date():
    read_toml("uv.lock")
    result = subprocess.run(
        [sys.executable, "-m", "uv", "lock", "--check", "--offline"],
        cwd=HERE,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
