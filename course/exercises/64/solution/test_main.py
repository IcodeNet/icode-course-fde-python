"""Tests for step 6.5: a job's statuses, the moves between them, and what staff and the duty manager may each do.

Every test migrates its own database file in pytest's tmp_path and calls the service in memory through
httpx.ASGITransport, with the settings, the session factory and the clock replaced. No test reaches the network.
"""

import asyncio
import io
import json

import httpx
import pytest
from pydantic import SecretStr, ValidationError

import main
from main import (
    KEY_HEADER,
    MOVES,
    NO_KEY,
    NO_SUCH_JOB,
    ONLY_THE_MANAGER,
    STATUSES,
    NotAllowed,
    Settings,
    WrongMove,
    check_move,
    configure_logging,
    create_app,
    drift,
    get_rota,
    get_sessions,
    get_settings,
    make_engine,
    make_sessions,
    migrate,
)

STAFF = "staff-key-0123456789"
MANAGER = "manager-key-0123456789"
SETTINGS = Settings(
    staff_api_key=SecretStr(STAFF), manager_api_key=SecretStr(MANAGER), rota_api_key=SecretStr("rota-spec-key")
)
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
ROBIN = {"status": "assigned", "engineer": "Robin Example"}


@pytest.fixture
def lines():
    stream = io.StringIO()
    configure_logging(stream)
    return lambda: [json.loads(line) for line in stream.getvalue().splitlines()]


@pytest.fixture
def url(tmp_path):
    address = f"sqlite+aiosqlite:///{tmp_path / 'maintenance.db'}"
    migrate(address)
    return address


def calls(url, *requests):
    """Send each (method, path, key, keyword arguments for httpx) to one new service, in order. The key is STAFF,
    MANAGER, another text, or None for no X-API-Key header at all."""

    async def run():
        engine = make_engine(url)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        app.dependency_overrides[get_sessions] = lambda: make_sessions(engine)
        app.dependency_overrides[get_rota] = lambda: None
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://spec.test") as client:
                answers = []
                for method, path, key, options in requests:
                    headers = {KEY_HEADER: key} if key is not None else {}
                    answers.append(await client.request(method, path, headers=headers, **options))
                return answers
        finally:
            await engine.dispose()

    return asyncio.run(run())


def report(key=STAFF):
    return ("POST", "/reports", key, {"json": GOOD})


def move(body, key=MANAGER, job="job-0001"):
    return ("PATCH", f"/jobs/{job}", key, {"json": body})


def read(job="job-0001"):
    return ("GET", f"/jobs/{job}", STAFF, {})


# Who is calling.


@pytest.mark.parametrize("key", [STAFF, MANAGER], ids=["staff", "manager"])
def test_both_keys_can_report_and_read(url, key):
    made, found = calls(url, report(key), ("GET", "/jobs/job-0001", key, {}))
    assert (made.status_code, found.status_code) == (201, 200)
    assert found.json()["assigned_to"] is None


@pytest.mark.parametrize("key", [None, "a-wrong-key-0123456789"], ids=["missing", "wrong"])
def test_any_other_key_is_401_unauthorized(url, key):
    [response] = calls(url, ("GET", "/jobs", key, {}))
    assert (response.status_code, response.json()) == (401, {"detail": NO_KEY})
    assert response.headers["WWW-Authenticate"] == "APIKey"


def test_the_key_is_compared_with_both_keys_every_time(url, monkeypatch):
    # Stopping at the first match makes one role's requests quicker than the other's.
    real = main.secrets.compare_digest
    seen = []

    def spy(sent, expected):
        seen.append((type(sent), type(expected)))
        return real(sent, expected)

    monkeypatch.setattr(main.secrets, "compare_digest", spy)
    calls(url, ("GET", "/jobs", MANAGER, {}), ("GET", "/jobs", STAFF, {}), ("GET", "/jobs", None, {}))
    assert seen == [(bytes, bytes)] * 6, "call secrets.compare_digest on bytes, with both keys, for every request"


def test_the_two_keys_must_differ():
    with pytest.raises(ValidationError, match="must differ"):
        Settings(staff_api_key=SecretStr(STAFF), manager_api_key=SecretStr(STAFF), rota_api_key=SecretStr("rota"))


# The moves themselves.

ALLOWED = sorted(MOVES)
NOT_LISTED = sorted((current, target) for current in STATUSES for target in STATUSES if (current, target) not in MOVES)


def test_the_moves_are_the_life_of_a_job():
    assert MOVES == {
        ("reported", "assigned"): {"manager"},
        ("assigned", "assigned"): {"manager"},
        ("assigned", "reported"): {"manager"},
        ("assigned", "in_progress"): {"staff", "manager"},
        ("in_progress", "done"): {"staff", "manager"},
    }


@pytest.mark.parametrize(("current", "target"), NOT_LISTED)
@pytest.mark.parametrize("role", ["staff", "manager"])
def test_a_move_that_is_not_listed_is_wrong_for_everybody(current, target, role):
    with pytest.raises(WrongMove, match=f"a job that is {current} cannot become {target}"):
        check_move(current, target, role)


@pytest.mark.parametrize(("current", "target"), ALLOWED)
def test_the_duty_manager_may_make_every_listed_move(current, target):
    assert check_move(current, target, "manager") is None


@pytest.mark.parametrize(("current", "target"), ALLOWED)
def test_staff_may_make_only_the_moves_open_to_anyone(current, target):
    if "staff" in MOVES[(current, target)]:
        assert check_move(current, target, "staff") is None
    else:
        with pytest.raises(NotAllowed):
            check_move(current, target, "staff")


# The moves through the service.


def test_the_duty_manager_assigns_a_job_to_an_engineer(url):
    _, moved, found = calls(url, report(), move(ROBIN), read())
    assert moved.status_code == 200
    assert (moved.json()["status"], moved.json()["assigned_to"]) == ("assigned", "Robin Example")
    assert found.json() == moved.json()


def test_staff_cannot_assign_and_the_job_does_not_change(url):
    _, refused, found = calls(url, report(), move(ROBIN, key=STAFF), read())
    assert (refused.status_code, refused.json()) == (403, {"detail": ONLY_THE_MANAGER})
    assert (found.json()["status"], found.json()["assigned_to"]) == ("reported", None)


def test_a_wrong_move_is_409_conflict_and_the_job_does_not_change(url):
    _, refused, found = calls(url, report(), move({"status": "done"}), read())
    assert (refused.status_code, refused.json()) == (409, {"detail": "a job that is reported cannot become done"})
    assert found.json()["status"] == "reported"


def test_a_job_that_does_not_exist_is_404_not_found(url):
    [response] = calls(url, move(ROBIN, job="job-0042"))
    assert (response.status_code, response.json()) == (404, {"detail": NO_SUCH_JOB})


def test_the_whole_life_of_a_job_ends_outside_the_queue(url):
    *answers, queue = calls(
        url,
        report(),
        report(),
        move(ROBIN),
        move({"status": "in_progress"}, key=STAFF),
        move({"status": "done"}, key=STAFF),
        ("GET", "/jobs", STAFF, {}),
    )
    assert [answer.status_code for answer in answers] == [201, 201, 200, 200, 200]
    done = answers[-1].json()
    assert (done["status"], done["assigned_to"]) == ("done", "Robin Example")
    assert [job["id"] for job in queue.json()["jobs"]] == ["job-0002"]


def test_the_duty_manager_can_reassign_and_take_the_engineer_off(url):
    _, _, again, back = calls(
        url,
        report(),
        move(ROBIN),
        move({"status": "assigned", "engineer": "Kit Example"}),
        move({"status": "reported"}),
    )
    assert again.json()["assigned_to"] == "Kit Example"
    assert (back.json()["status"], back.json()["assigned_to"]) == ("reported", None)


def test_a_finished_job_stays_finished(url):
    *_, refused = calls(
        url,
        report(),
        move(ROBIN),
        move({"status": "in_progress"}),
        move({"status": "done"}),
        move({"status": "in_progress"}),
    )
    assert (refused.status_code, refused.json()) == (409, {"detail": "a job that is done cannot become in_progress"})


@pytest.mark.parametrize(
    ("body", "errors"),
    [
        ({"status": "assigned"}, [{"field": "engineer", "problem": "is needed to assign a job, and only then"}]),
        (
            {"status": "in_progress", "engineer": "Robin Example"},
            [{"field": "engineer", "problem": "is needed to assign a job, and only then"}],
        ),
        (
            {"status": "lost"},
            [{"field": "status", "problem": "must be one of 'reported', 'assigned', 'in_progress' or 'done'"}],
        ),
        (
            {"status": "assigned", "engineer": "<script>"},
            [{"field": "engineer", "problem": "must be a name: letters, spaces, full stops, apostrophes or hyphens"}],
        ),
        (
            {"status": "assigned", "engineer": "Robin", "by": "me"},
            [{"field": "by", "problem": "is not a field this service accepts"}],
        ),
    ],
    ids=["no-engineer", "engineer-not-needed", "unknown-status", "not-a-name", "extra-field"],
)
def test_a_bad_move_is_422_with_safe_words(url, body, errors):
    _, response = calls(url, report(), move(body))
    assert (response.status_code, response.json()) == (422, {"errors": errors})


def test_the_log_gives_the_move_and_the_role_but_never_the_engineer(url, lines):
    calls(url, report(), move(ROBIN), move({"status": "in_progress"}, key=STAFF))
    moved = [(line["job"], line["status"], line["role"]) for line in lines() if line["event"] == "job_moved"]
    assert moved == [("job-0001", "assigned", "manager"), ("job-0001", "in_progress", "staff")]
    assert "Robin" not in json.dumps(lines())


def test_the_openapi_description_names_every_answer_of_a_move(url):
    [response] = calls(url, ("GET", "/openapi.json", None, {}))
    answers = response.json()["paths"]["/jobs/{job_id}"]["patch"]["responses"]
    assert {"200", "403", "404", "409", "422"} <= set(answers)


def test_the_migrations_match_the_models(url):
    assert asyncio.run(drift(url)) == []
