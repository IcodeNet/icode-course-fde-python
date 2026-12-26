"""The tools the course installs are pinned once, in pyproject.toml, and every other copy of a version agrees."""

import importlib.util
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def pinned():
    dependencies = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    pins = dict(re.fullmatch(r"([a-z0-9-]+)==([0-9.]+)", dependency).groups() for dependency in dependencies)
    assert len(pins) == len(dependencies), "pin every direct dependency exactly, with =="
    return pins


def test_requirements_lock_pins_the_same_versions():
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    for name, version in pinned().items():
        assert re.search(rf"^{name}=={re.escape(version)}\b", lock, re.MULTILINE), f"{name} {version} is not locked"


def test_step_0_1_needs_the_pinned_tools():
    spec = importlib.util.spec_from_file_location("step_01", ROOT / "course/exercises/01/solution/main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pins = pinned()
    for tool in ("uv", "ruff", "mypy"):
        assert ".".join(map(str, module.NEEDED[tool])) == pins[tool], f"NEEDED[{tool!r}] in step 0.1"


def test_the_root_project_is_no_uv_workspace():
    # A workspace here would make `uv init` in a learner's step folder join it (step 1.1 explains why).
    assert "workspace" not in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {}).get(
        "uv", {}
    )
