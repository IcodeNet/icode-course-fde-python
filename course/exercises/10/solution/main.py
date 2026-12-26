"""Is uv.lock in step with pyproject.toml? A small check, written by hand, of what `uv lock --check` answers.

pyproject.toml says what the acme-maintenance project asks for, such as "pydantic>=2.14.4". uv.lock records the exact
versions uv chose, and also a copy of what pyproject.toml asked for when it made them. When the two copies differ,
the lock file is stale: it no longer describes the project. Run it with `python main.py` in this folder.
"""

import re
import tomllib
from pathlib import Path
from typing import Any

PROJECT = "acme-maintenance"


def normalise(name: str) -> str:
    """The standard form of a package name: lower case, with each run of "-", "_" and "." as one "-" (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def split_requirement(requirement: str) -> tuple[str, str]:
    """Split a requirement such as "pydantic>=2.14.4" into its normalised name and its version specifier.

    - Extras in square brackets are dropped: "uvicorn[standard]>=0.30" is ("uvicorn", ">=0.30").
    - Spaces are dropped from the specifier: "Typing_Extensions >= 4.12" is ("typing-extensions", ">=4.12").
    - A requirement with no specifier has "" as its specifier: "pytest" is ("pytest", "").
    - Anything after ";" (an environment marker) is out of scope and dropped.
    """
    requirement = requirement.split(";")[0]
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?(.*)", requirement)
    if match is None:
        raise ValueError(f"Not a requirement: {requirement}")
    name, _extras, specifier = match.groups()
    return normalise(name), re.sub(r"\s+", "", specifier)


def lock_problems(pyproject: dict[str, Any], lock: dict[str, Any]) -> list[str]:
    """Compare a parsed pyproject.toml with a parsed uv.lock and return one line per difference, or [] when in step.

    The project's entry in uv.lock is the [[package]] whose name is the project's name. Its `metadata.requires-dist`
    holds the copy of [project] dependencies, and `metadata.requires-dev` the copy of each [dependency-groups] group,
    as tables with `name` and `specifier` (no specifier when there is none). Lines, in this order:
    1. "<project> is not in uv.lock", and nothing else, when the project's entry is missing.
    2. "requires-python is <pyproject's> in pyproject.toml and <lock's> in uv.lock", when they differ.
    3. "<name><specifier> is in pyproject.toml but not in uv.lock", per requirement, in pyproject.toml order.
    4. "<name><specifier> is in uv.lock but not in pyproject.toml", per requirement, in uv.lock order.
    A requirement in a group says so after it: "pytest>=9.2.0 (group dev) is in pyproject.toml but not in uv.lock".
    """
    project = pyproject["project"]
    name = normalise(project["name"])
    entry = next((package for package in lock.get("package", []) if normalise(package["name"]) == name), None)
    if entry is None:
        return [f"{name} is not in uv.lock"]
    problems = []
    if project.get("requires-python") != lock.get("requires-python"):
        problems.append(
            f"requires-python is {project.get('requires-python')} in pyproject.toml"
            f" and {lock.get('requires-python')} in uv.lock"
        )

    def labelled(requirements: list[tuple[str, str]], group: str | None) -> list[str]:
        suffix = f" (group {group})" if group else ""
        return [f"{package}{specifier}{suffix}" for package, specifier in requirements]

    asked = labelled([split_requirement(r) for r in project.get("dependencies", [])], None)
    for group, requirements in pyproject.get("dependency-groups", {}).items():
        asked += labelled([split_requirement(r) for r in requirements], group)
    metadata = entry.get("metadata", {})
    locked = labelled([(normalise(r["name"]), r.get("specifier", "")) for r in metadata.get("requires-dist", [])], None)
    for group, requirements in metadata.get("requires-dev", {}).items():
        locked += labelled([(normalise(r["name"]), r.get("specifier", "")) for r in requirements], group)
    problems += [f"{item} is in pyproject.toml but not in uv.lock" for item in asked if item not in locked]
    problems += [f"{item} is in uv.lock but not in pyproject.toml" for item in locked if item not in asked]
    return problems


def main() -> None:
    here = Path(__file__).parent
    pyproject = tomllib.loads((here / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((here / "uv.lock").read_text(encoding="utf-8"))
    problems = lock_problems(pyproject, lock)
    print("\n".join(problems) if problems else "uv.lock is in step with pyproject.toml.")


if __name__ == "__main__":
    main()
