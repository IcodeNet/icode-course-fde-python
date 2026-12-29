"""The shape of every step, and the tool behaviour that the Module 1 lessons describe, checked with the real tools."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXERCISES = ROOT / "course" / "exercises"
# A module, course, step or project is never called "planned" or "coming soon" (the wording rule in AGENTS.md);
# one pattern serves the module titles and the text check. The words are matched whole, so "Unplanned" passes.
NOT_WRITTEN = re.compile(r"\b(planned|coming\s+soon)\b", re.IGNORECASE)
HANDS_ON = sorted(path.name for path in EXERCISES.iterdir() if (path / "problem" / "test_main.py").exists())


def run(*args, cwd):
    return subprocess.run([sys.executable, "-m", *args], cwd=cwd, capture_output=True, text=True, timeout=180)


def test_every_listed_step_that_is_not_a_recap_has_tests():
    course = json.loads((ROOT / "course" / "course.json").read_text(encoding="utf-8"))
    listed = [step for module in course["modules"] for exercise in module["exercises"] for step in exercise["steps"]]
    recaps = [step for step in listed if json.loads((EXERCISES / step / "lab.json").read_text()).get("isRecap")]
    assert sorted(set(listed) - set(recaps)) == HANDS_ON


def test_every_module_title_is_numbered_and_names_a_written_module():
    course = json.loads((ROOT / "course" / "course.json").read_text(encoding="utf-8"))
    for number, module in enumerate(course["modules"]):
        steps = [step for exercise in module["exercises"] for step in exercise["steps"]]
        assert module["title"].startswith(f"Module {number} · ")
        # Only written modules are listed; a module not yet written is described in the course plan.
        assert steps and not NOT_WRITTEN.search(module["title"]), module["title"]


@pytest.mark.parametrize("step", HANDS_ON)
def test_problem_and_solution_share_their_tests(step):
    for name in ("test_main.py", "pytest.ini"):
        problem = (EXERCISES / step / "problem" / name).read_text(encoding="utf-8")
        assert problem == (EXERCISES / step / "solution" / name).read_text(encoding="utf-8"), f"{step}: {name}"


@pytest.mark.parametrize("step", HANDS_ON)
def test_every_starter_function_says_not_implemented(step):
    source = (EXERCISES / step / "problem" / "main.py").read_text(encoding="utf-8")
    for name in re.findall(r'raise NotImplementedError\("Not implemented: (\w+)"\)', source):
        assert f"def {name}(" in source
    assert "Not implemented: " in source


# Step 1.2: what ruff reports on the starter.


def ruff_codes(*select):
    problem = EXERCISES / "12" / "problem"
    args = ["ruff", "check", "--no-cache", "--output-format", "json", "--config", str(problem / "pyproject.toml")]
    if select:
        args += ["--select", ",".join(select)]
    result = run(*args, "main.py", cwd=problem)
    return sorted({finding["code"] for finding in json.loads(result.stdout)})


def test_ruff_with_the_starter_rules_misses_the_shared_list():
    assert ruff_codes() == ["E712", "E722", "F401"]


def test_ruff_with_the_full_rules_finds_the_shared_list_and_old_style_hints():
    assert ruff_codes("E", "F", "B", "I", "UP") == ["B006", "E712", "E722", "F401", "I001", "UP006", "UP035"]


def test_ruff_format_would_change_the_starter():
    problem = EXERCISES / "12" / "problem"
    assert run("ruff", "format", "--check", "--no-cache", "main.py", cwd=problem).returncode == 1


# Step 1.3: what mypy reports on the starter, without strict mode, with it, and once the two functions have hints.


def mypy_codes(source, tmp_path, *flags):
    (tmp_path / "main.py").write_text(source, encoding="utf-8")
    cache = tmp_path / "cache"
    result = run("mypy", "--python-version", "3.12", "--cache-dir", str(cache), *flags, "main.py", cwd=tmp_path)
    return sorted(set(re.findall(r"\[([a-z-]+)\]$", result.stdout, re.MULTILINE)))


STARTER_14 = (EXERCISES / "14" / "problem" / "main.py").read_text(encoding="utf-8")


def test_mypy_without_strict_mode_still_finds_the_misspelt_urgency(tmp_path):
    assert mypy_codes(STARTER_14, tmp_path) == ["arg-type"]


def test_mypy_in_strict_mode_asks_for_hints(tmp_path):
    assert mypy_codes(STARTER_14, tmp_path, "--strict") == ["arg-type", "no-untyped-call", "no-untyped-def"]


def test_with_hints_mypy_finds_the_room_that_may_be_none(tmp_path):
    hinted = STARTER_14.replace("def find_room(number):", "def find_room(number: str) -> Room | None:").replace(
        "def directions(job):", "def directions(job: Job) -> str:"
    )
    assert mypy_codes(hinted, tmp_path, "--strict") == ["arg-type", "union-attr"]


# Step 1.1: what uv does with a stale lock file, and inside another project.


def test_uv_lock_check_fails_once_pyproject_changes(tmp_path):
    # An up-to-date lock is checked offline, as step 1.1's tests do. A stale one makes uv resolve again, which reads
    # the package index, so the second check uses the network.
    project = tmp_path / "project"
    shutil.copytree(EXERCISES / "10" / "solution", project)
    assert run("uv", "lock", "--check", "--offline", cwd=project).returncode == 0
    pyproject = project / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace('"httpx>=0.28",', '"httpx>=0.28",\n    "pydantic>=2.14",'))
    result = run("uv", "lock", "--check", cwd=project)
    assert result.returncode != 0
    assert "needs to be updated" in result.stderr


@pytest.mark.parametrize(("flags", "joins"), [([], True), (["--no-workspace"], False)])
def test_uv_init_inside_another_project_joins_it_unless_told_not_to(tmp_path, flags, joins):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "course"\nversion = "0.1.0"\n', encoding="utf-8")
    args = ["uv", "init", "--package", "--vcs", "none", "--author-from", "none", *flags, "step"]
    assert run(*args, cwd=tmp_path).returncode == 0
    assert ("[tool.uv.workspace]" in (tmp_path / "pyproject.toml").read_text(encoding="utf-8")) is joins


# Modules 5 and 6: rota.py, the Module 4 client that the service steps are given, is the same everywhere.

GIVEN_ROTA = sorted(path.name for path in EXERCISES.iterdir() if (path / "solution" / "rota.py").exists())


def test_the_service_steps_are_given_rota_py():
    assert GIVEN_ROTA == ["52", "54", "56", "58", "62", "63", "64", "65", "66", "67"]


@pytest.mark.parametrize("step", GIVEN_ROTA)
def test_rota_py_is_the_same_in_the_starter_the_solution_and_every_step(step):
    first = (EXERCISES / GIVEN_ROTA[0] / "solution" / "rota.py").read_text(encoding="utf-8")
    for variant in ("problem", "solution"):
        assert (EXERCISES / step / variant / "rota.py").read_text(encoding="utf-8") == first, f"{step}/{variant}"


# Module 6: the files every capstone step is given are the same everywhere, and every step's migrations build the
# tables its models describe.

CAPSTONE = ["60", "61", "62", "63", "64", "65", "66", "67"]
MIGRATED = [step for step in CAPSTONE if (EXERCISES / step / "solution" / "alembic.ini").exists()]


@pytest.mark.parametrize(
    ("name", "steps"),
    [
        ("web.py", CAPSTONE),
        ("alembic.ini", MIGRATED),
        ("migrations/env.py", MIGRATED),
        ("migrations/script.py.mako", MIGRATED),
    ],
)
def test_the_given_capstone_files_are_the_same_in_every_step(name, steps):
    first = (EXERCISES / steps[0] / "solution" / name).read_text(encoding="utf-8")
    for step in steps:
        for variant in ("problem", "solution"):
            assert (EXERCISES / step / variant / name).read_text(encoding="utf-8") == first, f"{step}/{variant}/{name}"


def test_a_migration_never_changes_once_a_later_step_has_it():
    # A database that has run a migration never runs it again, so its file stays as it is in every later step.
    seen = {}
    for step in MIGRATED:
        for path in sorted((EXERCISES / step / "solution" / "migrations" / "versions").glob("*.py")):
            seen.setdefault(path.name, path.read_text(encoding="utf-8"))
            assert path.read_text(encoding="utf-8") == seen[path.name], f"{step}: {path.name}"
            if step != "61":
                problem = EXERCISES / step / "problem" / "migrations" / "versions" / path.name
                assert problem.read_text(encoding="utf-8") == seen[path.name], f"{step}/problem: {path.name}"


MIGRATION_CHECK = """
import asyncio, sys
import main
url = sys.argv[1]
main.migrate(url)
assert asyncio.run(main.drift(url)) == [], "the migrations and the models differ"
main.migrate(url, to="base")
main.migrate(url)
assert asyncio.run(main.drift(url)) == [], "the migrations do not go back and forward cleanly"
"""


@pytest.mark.parametrize("step", MIGRATED)
def test_each_steps_migrations_build_the_tables_its_models_describe(step, tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'check.db'}"
    result = subprocess.run(
        [sys.executable, "-c", MIGRATION_CHECK, url],
        cwd=EXERCISES / step / "solution",
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr


def text_files():
    for folder in ("course/exercises", "docs", "tests", "README.md", "AGENTS.md"):
        base = ROOT / folder
        for path in [base] if base.is_file() else base.rglob("*"):
            if (
                path.is_file()
                and path.suffix in {".py", ".json", ".md", ".ini", ".toml"}
                and "__pycache__" not in path.parts
            ):
                yield path


def test_no_text_names_a_course_or_module_planned_or_coming_soon():
    # The wording rule in AGENTS.md: never "planned" or "coming soon"; link the course, module or step instead.
    # The root AGENTS.md and this file state the rule, so they are the only files that may hold the words.
    exempt = {ROOT / "AGENTS.md", ROOT / "tests" / "test_steps.py"}
    for path in text_files():
        if path in exempt:
            continue
        assert not NOT_WRITTEN.search(path.read_text(encoding="utf-8")), path.relative_to(ROOT)
