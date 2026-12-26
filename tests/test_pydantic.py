"""What the Module 2 lessons say about Pydantic and pydantic-settings, checked against the installed libraries.

Each test names the step whose lesson makes the claim. They run offline.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def first_error(model, payload):
    with pytest.raises(ValidationError) as caught:
        model.model_validate(payload)
    return caught.value


# Step 2.1


def test_backslash_d_matches_digits_beyond_0_to_9_and_the_list_does_not():
    class Loose(BaseModel):
        room: str = Field(pattern=r"^\d{3}$")

    class Exact(BaseModel):
        room: str = Field(pattern=r"^[0-9]{3}$")

    assert Loose.model_validate({"room": "٢١٤"}).room == "٢١٤"
    assert first_error(Exact, {"room": "٢١٤"}).errors()[0]["type"] == "string_pattern_mismatch"


def test_lax_mode_reads_yes_as_true_and_refuses_a_number_for_text():
    class Report(BaseModel):
        room: str
        guest_in_room: bool = False

    assert Report.model_validate({"room": "214", "guest_in_room": "yes"}).guest_in_room is True
    assert first_error(Report, {"room": 214}).errors()[0]["type"] == "string_type"


def test_unknown_fields_are_dropped_by_default_and_named_with_forbid():
    class Loose(BaseModel):
        urgency: str

    class Strict(BaseModel):
        model_config = ConfigDict(extra="forbid")
        urgency: str

    payload = {"urgancy": "normal"}
    assert [e["type"] for e in first_error(Loose, payload).errors()] == ["missing"]
    assert [(e["loc"], e["type"]) for e in first_error(Strict, payload).errors()] == [
        (("urgency",), "missing"),
        (("urgancy",), "extra_forbidden"),
    ]


def test_spaces_are_stripped_before_the_length_rule():
    class Report(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        issue: str = Field(min_length=3)

    assert first_error(Report, {"issue": "  x  "}).errors()[0]["type"] == "string_too_short"


def test_str_of_an_error_shows_the_input_and_a_documentation_link():
    class Report(BaseModel):
        room: str = Field(pattern=r"^[0-9]{3}$")

    text = str(first_error(Report, {"room": "21a"}))
    assert "String should match pattern '^[0-9]{3}$' [type=string_pattern_mismatch, input_value='21a'" in text
    assert "https://errors.pydantic.dev/" in text


# Step 2.2


def test_strip_whitespace_does_not_apply_to_a_literal():
    class Report(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True)
        urgency: Literal["low", "urgent"]

    assert first_error(Report, {"urgency": " low "}).errors()[0]["type"] == "literal_error"


def test_an_attribute_error_in_a_before_validator_is_not_a_validation_error():
    class Report(BaseModel):
        urgency: Literal["low", "urgent"]

        @field_validator("urgency", mode="before")
        @classmethod
        def lower(cls, value):
            return value.lower()

    with pytest.raises(AttributeError):
        Report.model_validate({"urgency": 3})


def test_a_value_error_becomes_value_error_with_a_prefix():
    class Report(BaseModel):
        room: str

        @field_validator("room")
        @classmethod
        def known(cls, room):
            raise ValueError("this room is not on the hotel's room list")

    detail = first_error(Report, {"room": "999"}).errors()[0]
    assert (detail["type"], detail["msg"]) == ("value_error", "Value error, this room is not on the hotel's room list")


def test_hide_input_in_errors_takes_the_input_out_of_the_text():
    class Report(BaseModel):
        model_config = ConfigDict(hide_input_in_errors=True)
        issue: str = Field(max_length=5)

    text = str(first_error(Report, {"issue": "Ms A. Example"}))
    assert "Ms A. Example" not in text
    assert "input_value" not in text


def test_hide_input_in_errors_leaves_the_input_in_the_errors_data_unless_asked():
    class Report(BaseModel):
        model_config = ConfigDict(hide_input_in_errors=True)
        issue: str = Field(max_length=5)

    error = first_error(Report, {"issue": "Ms A. Example"})
    assert error.errors()[0]["input"] == "Ms A. Example"
    assert "Ms A. Example" in error.json()
    assert "input" not in error.errors(include_input=False)[0]
    assert "Ms A. Example" not in error.json(include_input=False)


# Step 2.3


class RotaSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ACME_")
    rota_api_key: SecretStr = Field(min_length=1)
    max_batch: int = 200


@pytest.fixture
def clean_env(monkeypatch):
    """No ACME_ variables, in any capitals: pydantic-settings matches names whatever their case."""
    for name in list(os.environ):
        if name.upper().startswith("ACME_"):
            monkeypatch.delenv(name)
    return monkeypatch


def test_the_environment_wins_over_dotenv_and_a_missing_file_is_no_error(tmp_path, clean_env):
    env_file = tmp_path / ".env"
    env_file.write_text("ACME_ROTA_API_KEY=from-file\nACME_MAX_BATCH=50\n", encoding="utf-8")
    clean_env.setenv("acme_rota_api_key", "from-env")
    settings = RotaSettings(_env_file=env_file)
    assert (settings.rota_api_key.get_secret_value(), settings.max_batch) == ("from-env", 50)
    assert RotaSettings(_env_file=tmp_path / "absent.env").max_batch == 200


def test_by_default_an_unknown_name_in_dotenv_stops_the_settings(tmp_path, clean_env):
    env_file = tmp_path / ".env"
    env_file.write_text("ACME_ROTA_API_KEY=k\nOTHER_TOOL_TOKEN=abc\n", encoding="utf-8")
    assert first_error_settings(env_file) == [(("other_tool_token",), "extra_forbidden")]


def first_error_settings(env_file):
    with pytest.raises(ValidationError) as caught:
        RotaSettings(_env_file=env_file)
    return [(detail["loc"], detail["type"]) for detail in caught.value.errors()]


def test_an_empty_key_is_refused(tmp_path, clean_env):
    env_file = tmp_path / ".env"
    env_file.write_text("ACME_ROTA_API_KEY=\n", encoding="utf-8")
    assert first_error_settings(env_file) == [(("rota_api_key",), "too_short")]


def test_secretstr_masks_the_value_everywhere_but_get_secret_value(clean_env):
    clean_env.setenv("ACME_ROTA_API_KEY", "the-real-key")
    settings = RotaSettings(_env_file=None)
    assert str(settings.rota_api_key) == "**********"
    assert "SecretStr('**********')" in repr(settings)
    assert '"rota_api_key":"**********"' in settings.model_dump_json()
    assert settings.rota_api_key.get_secret_value() == "the-real-key"


def test_with_the_pydantic_plugin_mypy_strict_passes_on_each_module_2_solution(tmp_path):
    # Without the plugin, mypy reports call-arg for Settings(_env_file=...) in step 2.3.
    exercises = Path(__file__).resolve().parents[1] / "course" / "exercises"
    for step in ("20", "22", "24"):
        solution = exercises / step / "solution"
        result = subprocess.run(
            [sys.executable, "-m", "mypy", "--cache-dir", str(tmp_path / "cache"), "main.py"],
            cwd=solution,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        assert result.returncode == 0, f"step folder {step}: {result.stdout}{result.stderr}"
        assert 'plugins = ["pydantic.mypy"]' in (solution / "pyproject.toml").read_text(encoding="utf-8")


def test_without_the_plugin_mypy_does_not_know_env_file(tmp_path):
    solution = Path(__file__).resolve().parents[1] / "course" / "exercises" / "24" / "solution"
    (tmp_path / "main.py").write_text((solution / "main.py").read_text(encoding="utf-8"), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "mypy", "--strict", "--cache-dir", str(tmp_path / "cache"), "main.py"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert "[call-arg]" in result.stdout
