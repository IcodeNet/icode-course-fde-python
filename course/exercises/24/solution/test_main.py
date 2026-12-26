"""Tests for step 2.3: settings from the environment and .env, a secret that never prints, and a clear stop at start-up.

Every test runs offline. The git test needs Git, which the course already asks for.
"""

import ast
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from main import Settings, SettingsError, load_settings, startup_line

HERE = Path(__file__).parent
KEY = "rota-key-for-tests-only-7f3a"
MISSING_KEY = "- ACME_ROTA_API_KEY is missing: set it in the environment or in .env (.env.example lists every setting)"


@pytest.fixture(autouse=True)
def no_acme_settings(monkeypatch):
    """Each test starts with no ACME_ variables, whatever the computer that runs it has set."""
    for name in list(os.environ):
        if name.upper().startswith("ACME_"):
            monkeypatch.delenv(name)


def write_env(folder, text):
    path = folder / ".env"
    path.write_text(text, encoding="utf-8")
    return path


# The model itself.


def test_the_key_is_a_secret_with_no_default():
    field = Settings.model_fields["rota_api_key"]
    assert field.annotation is SecretStr
    assert field.is_required(), "rota_api_key must have no default: the key comes from the environment"


def test_the_settings_error_text_hides_each_value(monkeypatch):
    monkeypatch.setenv("ACME_MAX_BATCH", "value-marker-5e2b")
    monkeypatch.setenv("ACME_ROTA_API_KEY", KEY)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    assert "value-marker-5e2b" not in str(error.value), "add hide_input_in_errors=True to model_config"


def test_settings_come_from_variables_that_start_with_acme():
    assert Settings.model_config.get("env_prefix") == "ACME_"


def test_no_key_is_written_in_the_code():
    tree = ast.parse((HERE / "main.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign | ast.AnnAssign) and isinstance(node.value, ast.Constant):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                name = target.id if isinstance(target, ast.Name) else ""
                words = set(name.lower().split("_"))
                if words & {"key", "token", "secret", "password"} and isinstance(node.value.value, str):
                    pytest.fail(f"{name} holds a secret in the code: read it from the environment instead")


# Reading the settings.


def test_the_settings_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("ACME_ROTA_API_KEY", KEY)
    settings = load_settings(env_file=None)
    assert settings.rota_api_key.get_secret_value() == KEY
    assert (str(settings.rota_url), settings.max_batch) == ("http://127.0.0.1:8001/", 200)


def test_variable_names_are_not_case_sensitive(monkeypatch):
    monkeypatch.setenv("acme_rota_api_key", KEY)
    assert load_settings(env_file=None).rota_api_key.get_secret_value() == KEY


def test_the_settings_are_read_from_a_dotenv_file_that_holds_other_tools_settings_too(tmp_path):
    env_file = write_env(tmp_path, f"ACME_ROTA_API_KEY={KEY}\nACME_MAX_BATCH=50\nOTHER_TOOL_TOKEN=abc\n")
    settings = load_settings(env_file=env_file)
    assert (settings.rota_api_key.get_secret_value(), settings.max_batch) == (KEY, 50)


def test_load_settings_reads_dotenv_in_the_current_folder_by_default(tmp_path, monkeypatch):
    write_env(tmp_path, f"ACME_ROTA_API_KEY={KEY}\n")
    monkeypatch.chdir(tmp_path)
    assert load_settings().rota_api_key.get_secret_value() == KEY


def test_the_environment_wins_over_the_file(tmp_path, monkeypatch):
    env_file = write_env(tmp_path, "ACME_ROTA_API_KEY=from-the-file\nACME_MAX_BATCH=50\n")
    monkeypatch.setenv("ACME_ROTA_API_KEY", KEY)
    settings = load_settings(env_file=env_file)
    assert (settings.rota_api_key.get_secret_value(), settings.max_batch) == (KEY, 50)


def test_a_file_that_does_not_exist_is_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("ACME_ROTA_API_KEY", KEY)
    assert load_settings(env_file=tmp_path / "absent.env").max_batch == 200


def test_the_example_file_as_copied_still_needs_a_key(tmp_path):
    shutil.copy(HERE / ".env.example", tmp_path / ".env")
    with pytest.raises(SettingsError) as error:
        load_settings(env_file=tmp_path / ".env")
    assert str(error.value) == "The service cannot start:\n- ACME_ROTA_API_KEY is empty: put your key in .env"


# Failing at start-up, clearly.


def test_a_missing_key_stops_the_service_with_a_clear_message(tmp_path):
    with pytest.raises(SettingsError) as error:
        load_settings(env_file=tmp_path / "absent.env")
    assert str(error.value) == "The service cannot start:\n" + MISSING_KEY


def test_each_setting_that_is_not_valid_is_named_and_its_value_is_not_shown(monkeypatch):
    monkeypatch.setenv("ACME_ROTA_URL", "not-a-web-address-9c1e")
    monkeypatch.setenv("ACME_MAX_BATCH", "5000")
    with pytest.raises(SettingsError) as error:
        load_settings(env_file=None)
    assert str(error.value) == "\n".join(
        [
            "The service cannot start:",
            "- ACME_ROTA_URL is not valid: check it against .env.example",
            MISSING_KEY,
            "- ACME_MAX_BATCH is not valid: check it against .env.example",
        ]
    )
    assert "9c1e" not in str(error.value)


# A secret that never prints.


def test_the_key_never_prints(monkeypatch):
    monkeypatch.setenv("ACME_ROTA_API_KEY", KEY)
    settings = load_settings(env_file=None)
    for shown in (str(settings), repr(settings), f"{settings}", settings.model_dump_json(), startup_line(settings)):
        assert KEY not in shown


def test_the_startup_line_shows_the_settings_with_the_key_masked(monkeypatch):
    monkeypatch.setenv("ACME_ROTA_API_KEY", KEY)
    assert startup_line(load_settings(env_file=None)) == (
        "Rota system: http://127.0.0.1:8001/, API key: **********, batch limit: 200"
    )


def run_main(tmp_path, extra_env):
    shutil.copy(HERE / "main.py", tmp_path / "main.py")
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith("ACME_")}
    return subprocess.run(
        [sys.executable, "main.py"],
        cwd=tmp_path,
        env={**env, **extra_env},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_main_stops_at_once_without_a_key_and_shows_no_traceback(tmp_path):
    result = run_main(tmp_path, {})
    assert result.returncode == 1
    assert result.stderr.strip() == "The service cannot start:\n" + MISSING_KEY
    assert result.stdout == ""


def test_main_starts_with_a_key_and_does_not_print_it(tmp_path):
    result = run_main(tmp_path, {"ACME_ROTA_API_KEY": KEY})
    assert result.returncode == 0, result.stderr
    assert "API key: **********" in result.stdout
    assert KEY not in result.stdout + result.stderr


# The files beside the code.


def test_git_ignores_dotenv_and_keeps_the_example(tmp_path):
    shutil.copy(HERE / ".gitignore", tmp_path / ".gitignore")
    (tmp_path / ".env").write_text(f"ACME_ROTA_API_KEY={KEY}\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("", encoding="utf-8")
    shutil.copy(HERE / ".env.example", tmp_path / ".env.example")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def git(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, env=env, capture_output=True, text=True, check=False)

    assert git("init", "-q").returncode == 0
    assert git("check-ignore", "-q", ".env").returncode == 0, ".gitignore must keep .env out of git"
    assert git("check-ignore", "-q", ".env.local").returncode == 0, ".gitignore must keep .env.local out of git"
    assert git("check-ignore", "-q", ".env.example").returncode == 1, ".env.example must stay in git"


def test_the_example_file_lists_every_setting_and_holds_no_secret():
    lines = (HERE / ".env.example").read_text(encoding="utf-8").splitlines()
    for field in Settings.model_fields:
        name = f"ACME_{field.upper()}"
        assert any(line.lstrip("# ").startswith(f"{name}=") for line in lines), f".env.example must list {name}"
    assert "ACME_ROTA_API_KEY=" in lines, "the key's line has no value: each person puts theirs in .env"
