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
    raise NotImplementedError("Not implemented: split_requirement")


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
    raise NotImplementedError("Not implemented: lock_problems")


def main() -> None:
    here = Path(__file__).parent
    pyproject = tomllib.loads((here / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((here / "uv.lock").read_text(encoding="utf-8"))
    problems = lock_problems(pyproject, lock)
    print("\n".join(problems) if problems else "uv.lock is in step with pyproject.toml.")


if __name__ == "__main__":
    main()
