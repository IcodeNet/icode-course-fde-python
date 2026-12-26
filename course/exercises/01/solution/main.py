"""Start here: is this computer ready for the course?

Module 1 runs three command-line tools, and `npm run setup` installs them into the course's Python environment.
This script asks each one for its version and says what, if anything, to fix. Run it with `python main.py`.
"""

import re
import subprocess
import sys

# The oldest versions this course is tested with: the versions pinned in requirements.lock.
NEEDED = {"python": (3, 12, 0), "uv": (0, 14, 0), "ruff": (0, 17, 8), "mypy": (2, 5, 0)}
FIX = "run `npm run setup` in the course folder"


def parse_version(text: str) -> tuple[int, int, int]:
    """Read the first `major.minor[.patch]` in a tool's `--version` output, such as "uv 0.14.0 (x86_64...)".

    A missing patch is 0. Text with no version raises `ValueError("No version in: <text>")`.
    """
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    if match is None:
        raise ValueError(f"No version in: {text}")
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch or 0)


def readiness(found: dict[str, str | None]) -> list[str]:
    """Compare what each tool printed with NEEDED, in the order of NEEDED, and return one line per problem.

    `found` maps a tool to its `--version` output, or to None when the tool does not run.
    - A tool that is None or not in `found`: "<tool> is missing: <FIX>".
    - A tool older than NEEDED: "<tool> <found version> is older than <needed version>: <FIX>".
    Versions print as "0.14.0". An empty list means the computer is ready.
    """
    problems = []
    for tool, needed in NEEDED.items():
        output = found.get(tool)
        if output is None:
            problems.append(f"{tool} is missing: {FIX}")
            continue
        version = parse_version(output)
        if version < needed:
            problems.append(f"{tool} {'.'.join(map(str, version))} is older than {'.'.join(map(str, needed))}: {FIX}")
    return problems


def ask_tools() -> dict[str, str | None]:
    """Ask this Python, and the uv, ruff and mypy installed with it, for their versions."""
    found: dict[str, str | None] = {"python": sys.version}
    for tool in ("uv", "ruff", "mypy"):
        try:
            result = subprocess.run(
                [sys.executable, "-m", tool, "--version"], capture_output=True, text=True, timeout=60, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            found[tool] = None
            continue
        found[tool] = result.stdout.strip() if result.returncode == 0 else None
    return found


def main() -> None:
    found = ask_tools()
    for tool, output in found.items():
        print(f"{tool:<7} {output.splitlines()[0] if output else 'not found'}")
    problems = readiness(found)
    print("\n".join(problems) if problems else "Ready: every tool that Module 1 uses is here.")


if __name__ == "__main__":
    main()
