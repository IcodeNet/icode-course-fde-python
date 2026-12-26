"""Tests for step 5.4: the queue endpoint, and your own tests in test_service.py, checked on your code and on bugs.

Every call goes to the service in memory, through httpx.ASGITransport. No test reaches the network.
"""

import ast
import asyncio
import os
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import httpx
import pytest
from pydantic import SecretStr

from main import KEY_HEADER, JobStore, Settings, create_app, get_rota, get_settings, get_store

HERE = Path(__file__).resolve().parent
MINE = HERE / "test_service.py"
KEY = "spec-key-0123456789"
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}


# The queue: the specification.


def queue_after(*reports):
    async def run():
        app = create_app()
        settings = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_rota] = lambda: None
        transport = httpx.ASGITransport(app=app)
        headers = {KEY_HEADER: KEY}
        async with httpx.AsyncClient(transport=transport, base_url="http://spec.test", headers=headers) as client:
            for report in reports:
                assert (await client.post("/reports", json=report)).status_code == 201
            response = await client.get("/jobs")
            assert response.status_code == 200
            return response.json()

    return asyncio.run(run())


def test_an_empty_store_is_an_empty_queue():
    assert queue_after() == {"jobs": []}


def test_the_queue_is_in_the_duty_managers_order():
    kinds = [(urgency, guest) for urgency in ("low", "normal", "urgent") for guest in (False, True)]
    reply = queue_after(*({**GOOD, "urgency": urgency, "guest_in_room": guest} for urgency, guest in kinds))
    assert [(job["urgency"], job["guest_in_room"]) for job in reply["jobs"]] == [
        ("urgent", True),
        ("urgent", False),
        ("normal", True),
        ("normal", False),
        ("low", True),
        ("low", False),
    ]


def test_jobs_in_the_same_place_keep_the_order_they_were_reported():
    reply = queue_after({**GOOD, "room": "312"}, {**GOOD, "urgency": "low"}, {**GOOD, "room": "101"})
    assert [job["id"] for job in reply["jobs"]] == ["job-0001", "job-0003", "job-0002"]
    assert reply["jobs"][0] == {**GOOD, "room": "312", "id": "job-0001", "status": "reported", "guest_in_room": False}


def test_the_order_they_were_reported_holds_past_job_9999():
    async def run():
        app = create_app()
        store = JobStore()
        store.made = 9998
        settings = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_store] = lambda: store
        transport = httpx.ASGITransport(app=app)
        headers = {KEY_HEADER: KEY}
        async with httpx.AsyncClient(transport=transport, base_url="http://spec.test", headers=headers) as client:
            for _ in range(2):
                await client.post("/reports", json=GOOD)
            return (await client.get("/jobs")).json()

    assert [job["id"] for job in asyncio.run(run())["jobs"]] == ["job-9999", "job-10000"]


def test_the_queue_needs_the_key():
    async def run():
        app = create_app()
        settings = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
        app.dependency_overrides[get_settings] = lambda: settings
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://spec.test") as client:
            return await client.get("/jobs")

    assert asyncio.run(run()).status_code == 401


# Your own tests: they must call the service in memory, replace its dependencies, and never skip.

# Names that skip a test, expect it to fail, or look at files, the environment or the code's text instead of running it.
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
    "monkeypatch",
}
# Names your tests must use: the in-memory transport, the overrides and the fake rota system's transport.
NEEDED_NAMES = {"ASGITransport", "dependency_overrides", "MockTransport"}


def names(node):
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            yield child.id
        elif isinstance(child, ast.Attribute):
            yield child.attr
        elif isinstance(child, ast.alias):
            yield from child.name.split(".")


def used_names():
    return set(names(ast.parse(MINE.read_text(encoding="utf-8"))))


def test_your_tests_never_skip_or_read_the_code():
    found = sorted({name for name in used_names() if name in REFUSED_NAMES or name.startswith("__")})
    assert not found, f"test_service.py uses {', '.join(found)}: a test must call the service and check its answers"


def test_your_tests_call_the_service_in_memory_with_its_dependencies_replaced():
    missing = sorted(NEEDED_NAMES - used_names())
    assert not missing, f"test_service.py does not use {', '.join(missing)}: the lesson's Hands-on says where each goes"


# Your own tests on planted bugs: each copy of main.py below has one bug, and your tests must fail on every one.


class Bug(NamedTuple):
    name: str
    what: str
    old: str
    new: str


BUGS = [
    Bug(
        "any-key-let-in",
        "a wrong key is let in; only a missing one is refused",
        "if key is None or not secrets.compare_digest(key.encode(), expected):",
        "if key is None:",
    ),
    Bug(
        "report-is-200",
        "a new job is 200 OK instead of 201 Created",
        '@router.post("/reports", status_code=status.HTTP_201_CREATED',
        '@router.post("/reports", status_code=status.HTTP_200_OK',
    ),
    Bug(
        "422-repeats-the-input",
        "each problem in a 422 answer also repeats the value that was sent",
        'answers.append({"field": field, "problem": problem})',
        'answers.append({"field": field, "problem": f"{problem} (sent: {detail.get(\'input\')})"})',
    ),
    Bug(
        "no-body-limit",
        "a body of any size is read: there is no limit",
        "app.include_router(router, max_body_size=MAX_BODY)",
        "app.include_router(router)",
    ),
    Bug(
        "rota-failure-is-500",
        "a rota failure is not caught, so the caller gets 500 Internal Server Error",
        "except RotaError as error:",
        "except LookupError as error:",
    ),
    Bug(
        "rota-asked-for-the-wrong-day",
        "the rota system is asked about the first of the month, not the day asked for",
        "engineers = await rota.engineers(day)",
        "engineers = await rota.engineers(day.replace(day=1))",
    ),
    Bug(
        "guest-ignored-in-the-queue",
        "the queue ignores whether a guest is in the room",
        "return place if job.guest_in_room else place + 1",
        "return place",
    ),
]


def run_mine(folder, bug=None):
    """Run test_service.py in its own pytest, on a copy of main.py, with the bug planted when one is given."""
    source = (HERE / "main.py").read_text(encoding="utf-8")
    if bug:
        assert bug.old in source, f"the step plants a bug by changing {bug.old} in main.py: keep that code as given"
        source = source.replace(bug.old, bug.new, 1)
    (folder / "main.py").write_text(source, encoding="utf-8")
    for name in ("rota.py", MINE.name):
        (folder / name).write_text((HERE / name).read_text(encoding="utf-8"), encoding="utf-8")
    (folder / "pytest.ini").write_text("[pytest]\naddopts = -p no:cacheprovider\n", encoding="utf-8")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTEST_ADDOPTS", None)
    command = [sys.executable, "-m", "pytest", "-q", MINE.name]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=120, check=False)


@pytest.fixture(scope="module")
def on_your_code(tmp_path_factory):
    return run_mine(tmp_path_factory.mktemp("your-code"))


def test_your_tests_pass_on_your_code(on_your_code):
    status = on_your_code.returncode
    assert status == 0, f"test_service.py must pass on your code:\n{on_your_code.stdout[-3000:]}"


@pytest.mark.parametrize("bug", BUGS, ids=[bug.name for bug in BUGS])
def test_your_tests_catch_the_planted_bug(on_your_code, tmp_path, bug):
    assert on_your_code.returncode == 0, "first make test_service.py pass on your code"
    result = run_mine(tmp_path, bug)
    status = result.returncode
    assert status != 0, f"your tests pass with this bug planted: {bug.what}. Add a case that fails on it."
    assert status == 1, f"pytest stopped with exit status {status}, not a failing test:\n{result.stdout[-3000:]}"
