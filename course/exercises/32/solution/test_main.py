"""Tests for step 3.2: engineers_on_shift, and your own tests in test_rota.py, checked on your code and planted bugs."""

import ast
import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import NamedTuple

import httpx
import pytest
from pydantic import SecretStr

from main import (
    FAILED,
    NOT_A_ROTA,
    REFUSED,
    TIMED_OUT,
    UNREACHABLE,
    RotaError,
    engineers_on_shift,
    rota_client,
)

HERE = Path(__file__).resolve().parent
MINE = HERE / "test_rota.py"
DAY = date(2026, 12, 26)
ON_SHIFT = [
    {"name": "Robin", "role": "engineer"},
    {"name": "Sam", "role": "duty manager"},
    {"name": "Kit", "role": "housekeeping"},
    {"name": "Alex", "role": "engineer"},
]


# engineers_on_shift: the specification, with fakes of the rota system that never reach the network.


def ask(handler, day=DAY):
    with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(handler)) as client:
        return engineers_on_shift(client, day)


def refusal(handler):
    with pytest.raises(RotaError) as error:
        ask(handler)
    return str(error.value)


def test_it_asks_for_the_day_and_names_the_engineers_in_order():
    seen = []

    def fake(request):
        seen.append(request)
        return httpx.Response(200, json={"day": "2026-12-26", "on_shift": ON_SHIFT})

    assert ask(fake) == ["Robin", "Alex"]
    assert [(request.method, request.url.path, dict(request.url.params)) for request in seen] == [
        ("GET", "/shifts", {"day": "2026-12-26"})
    ]
    assert seen[0].headers["Authorization"] == "Bearer spec-key"


def test_a_day_with_no_engineers_gives_an_empty_list():
    assert ask(lambda request: httpx.Response(200, json={"day": "2026-12-26", "on_shift": ON_SHIFT[1:3]})) == []


def test_fields_the_rota_system_adds_are_ignored():
    rota = {"day": "2026-12-26", "on_shift": [{"name": "Robin", "role": "engineer", "radio": 4}], "hotel": "riverside"}
    assert ask(lambda request: httpx.Response(200, json=rota)) == ["Robin"]


@pytest.mark.parametrize(
    ("failure", "reason"),
    [(httpx.ConnectTimeout, TIMED_OUT), (httpx.ReadTimeout, TIMED_OUT), (httpx.ConnectError, UNREACHABLE)],
)
def test_a_call_that_fails_becomes_a_rota_error(failure, reason):
    def fake(request):
        raise failure("spec", request=request)

    assert refusal(fake) == reason


@pytest.mark.parametrize(("status", "reason"), [(401, REFUSED), (403, REFUSED), (404, FAILED), (503, FAILED)])
def test_a_status_that_is_not_200_becomes_a_rota_error(status, reason):
    assert refusal(lambda request: httpx.Response(status, json={"day": "2026-12-26", "on_shift": []})) == reason


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html>maintenance</html>",
        b'{"day": "2026-12-26"}',
        b'{"day": "2026-12-26", "on_shift": [{"name": "", "role": "engineer"}]}',
        b'{"day": "2026-12-26", "on_shift": [{"name": "Robin", "role": "chef"}]}',
        b'{"day": "2026-12-25", "on_shift": []}',
    ],
    ids=["empty", "html", "no-staff-list", "empty-name", "unknown-role", "another-day"],
)
def test_an_answer_that_is_not_the_days_rota_becomes_a_rota_error(body):
    assert refusal(lambda request: httpx.Response(200, content=body)) == NOT_A_ROTA


def test_a_body_that_cannot_be_decoded_becomes_a_rota_error():
    # Content-Encoding: gzip says the body is compressed; these bytes are not, so httpx raises httpx.DecodingError.
    headers = {"Content-Encoding": "gzip"}
    assert refusal(lambda request: httpx.Response(200, content=b"not gzip", headers=headers)) == NOT_A_ROTA


def test_a_rota_error_leaves_out_what_httpx_raised():
    def fake(request):
        raise httpx.ReadTimeout("spec", request=request)

    with pytest.raises(RotaError) as error:
        ask(fake)
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


def test_the_key_goes_only_over_https():
    # The key is in every request, so a rota address that starts http:// would send it in clear text.
    seen = []

    def fake(request):
        seen.append(request.url.scheme)
        return httpx.Response(200, json={"day": "2026-12-26", "on_shift": ON_SHIFT})

    ask(fake)
    assert seen == ["https"]


# Your own tests: they must run the code, never skip, and use fakes through the client that production uses.

# Names that skip a test, expect it to fail, or look at files, the environment or the code's text instead of running it.
# A test that uses one can pass without checking the behaviour, so the step refuses them. Names are matched whole.
REFUSED_NAMES = {
    "skip",
    "skipif",
    "xfail",
    "importorskip",
    "inspect",
    "getsource",
    "open",
    "read_text",
    "read_bytes",
    "Path",
    "os",
    "sys",
    "glob",
    "subprocess",
    "importlib",
    "environ",
    "getenv",
}


def tree():
    return ast.parse(MINE.read_text(encoding="utf-8"))


def names(node):
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            yield child.id
        elif isinstance(child, ast.Attribute):
            yield child.attr
        elif isinstance(child, ast.alias):
            yield from child.name.split(".")


def decorator_names(function):
    return {name for decorator in function.decorator_list for name in names(decorator)}


def test_your_tests_never_skip_or_read_the_code():
    found = sorted({name for name in names(tree()) if name in REFUSED_NAMES or name.startswith("__")})
    assert not found, f"test_rota.py uses {', '.join(found)}: a test must run the code and check what it does"


def test_your_tests_use_fakes_through_the_real_client():
    used = set(names(tree()))
    assert "MockTransport" in used, "build each fake with httpx.MockTransport"
    assert "rota_client" in used, "make each client with rota_client(KEY, transport=...), as production does"


# Your own tests on planted bugs: each copy of main.py below has one bug, and your tests must fail on every one.


class Bug(NamedTuple):
    name: str
    what: str
    old: str = ""
    new: str = ""
    patch: str = ""


BUGS = [
    Bug(
        "key-not-sent",
        "the client sends no Authorization header, so the rota system would refuse every call",
        patch=(
            "real = main.rota_client\n"
            "def rota_client(key, transport=None):\n"
            "    client = real(key, transport)\n"
            "    del client.headers['Authorization']\n"
            "    return client\n"
            "main.rota_client = rota_client"
        ),
    ),
    Bug(
        "no-timeout",
        "the client has no timeout, so a rota system that never answers holds the call for ever",
        patch=(
            "import httpx\n"
            "real = main.rota_client\n"
            "def rota_client(key, transport=None):\n"
            "    client = real(key, transport)\n"
            "    client.timeout = httpx.Timeout(None)\n"
            "    return client\n"
            "main.rota_client = rota_client"
        ),
    ),
    Bug(
        "day-before",
        "engineers_on_shift asks for the day before the one it was given",
        patch=(
            "from datetime import timedelta\n"
            "real = main.engineers_on_shift\n"
            "main.engineers_on_shift = lambda client, day: real(client, day - timedelta(days=1))"
        ),
    ),
    Bug(
        "timeout-escapes",
        "a timeout escapes as httpx's own ReadTimeout instead of a RotaError",
        patch=(
            "import httpx\n"
            "real = main.engineers_on_shift\n"
            "def engineers_on_shift(client, day):\n"
            "    try:\n"
            "        return real(client, day)\n"
            "    except main.RotaError as error:\n"
            "        if str(error) == main.TIMED_OUT:\n"
            "            raise httpx.ReadTimeout('planted bug') from None\n"
            "        raise\n"
            "main.engineers_on_shift = engineers_on_shift"
        ),
    ),
    Bug(
        "server-error-means-nobody",
        "a server error from the rota system is read as nobody on shift (an empty list)",
        patch=(
            "real = main.engineers_on_shift\n"
            "def engineers_on_shift(client, day):\n"
            "    try:\n"
            "        return real(client, day)\n"
            "    except main.RotaError as error:\n"
            "        if str(error) == main.FAILED:\n"
            "            return []\n"
            "        raise\n"
            "main.engineers_on_shift = engineers_on_shift"
        ),
    ),
    Bug(
        "not-a-rota-means-nobody",
        "an answer that is not a rota is read as nobody on shift (an empty list)",
        patch=(
            "real = main.engineers_on_shift\n"
            "def engineers_on_shift(client, day):\n"
            "    try:\n"
            "        return real(client, day)\n"
            "    except main.RotaError as error:\n"
            "        if str(error) == main.NOT_A_ROTA:\n"
            "            return []\n"
            "        raise\n"
            "main.engineers_on_shift = engineers_on_shift"
        ),
    ),
]


def run_mine(folder, bug=None):
    """Run test_rota.py in its own pytest, on a copy of main.py, with the bug planted when one is given."""
    source = (HERE / "main.py").read_text(encoding="utf-8")
    if bug and bug.old:
        assert bug.old in source, f"the step plants a bug by changing {bug.old} in main.py: keep that code as given"
        source = source.replace(bug.old, bug.new, 1)
    (folder / "main.py").write_text(source, encoding="utf-8")
    (folder / MINE.name).write_text(MINE.read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "pytest.ini").write_text("[pytest]\naddopts = -p no:cacheprovider\n", encoding="utf-8")
    if bug and bug.patch:
        (folder / "conftest.py").write_text(f"import main\n\n{bug.patch}\n", encoding="utf-8")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTEST_ADDOPTS", None)
    command = [sys.executable, "-m", "pytest", "-q", MINE.name]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=120, check=False)


@pytest.fixture(scope="module")
def on_your_code(tmp_path_factory):
    return run_mine(tmp_path_factory.mktemp("your-code"))


def test_your_tests_pass_on_your_code(on_your_code):
    status = on_your_code.returncode
    assert status == 0, f"test_rota.py must pass on your code:\n{on_your_code.stdout[-3000:]}"


@pytest.mark.parametrize("bug", BUGS, ids=[bug.name for bug in BUGS])
def test_your_tests_catch_the_planted_bug(on_your_code, tmp_path, bug):
    assert on_your_code.returncode == 0, "first make test_rota.py pass on your code"
    result = run_mine(tmp_path, bug)
    status = result.returncode
    assert status != 0, f"your tests pass with this bug planted: {bug.what}. Add a case that fails on it."
    assert status == 1, f"pytest stopped with exit status {status}, not a failing test:\n{result.stdout[-3000:]}"
