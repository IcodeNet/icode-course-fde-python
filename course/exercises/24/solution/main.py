"""The maintenance service's settings, read from the environment and from .env, with the rota key kept secret.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`: without ACME_ROTA_API_KEY it stops at once and says what is missing.
"""

from pathlib import Path

from pydantic import Field, HttpUrl, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """What the service needs to start. Each field is read from an environment variable named ACME_<FIELD>."""

    model_config = SettingsConfigDict(
        env_prefix="ACME_", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    # The staff rota system that says who is on shift (Module 4 calls it).
    rota_url: HttpUrl = HttpUrl("http://127.0.0.1:8001")
    # The key the rota system gives this service. No default, and never empty: the service does not start without it.
    rota_api_key: SecretStr = Field(min_length=1)
    # The most reports the service accepts in one batch.
    max_batch: int = Field(default=200, ge=1, le=1000)


class SettingsError(Exception):
    """The settings are missing or not valid: the message says which, and never shows a value."""


def env_name(field: str) -> str:
    """The environment variable for a field: "rota_api_key" is ACME_ROTA_API_KEY."""
    return f"{Settings.model_config.get('env_prefix', '')}{field}".upper()


def load_settings(env_file: str | Path | None = ".env") -> Settings:
    """Read the settings from the environment, then from env_file (None reads no file). The environment wins.

    When a setting is missing or not valid, raise SettingsError with the message:

        The service cannot start:
        - ACME_ROTA_API_KEY is missing: set it in the environment or in .env (.env.example lists every setting)
        - ACME_MAX_BATCH is not valid: check it against .env.example

    An empty key, as in a copy of .env.example, has its own line: "- ACME_ROTA_API_KEY is empty: put your key in .env".

    one line per problem, in the order Pydantic found them, and never the value itself.
    """
    try:
        return Settings(_env_file=env_file)
    except ValidationError as error:
        lines = ["The service cannot start:"]
        for detail in error.errors(include_input=False, include_url=False):
            name = env_name(str(detail["loc"][0]))
            if detail["type"] == "missing":
                lines.append(
                    f"- {name} is missing: set it in the environment or in .env (.env.example lists every setting)"
                )
            elif detail["type"] == "too_short" and name == env_name("rota_api_key"):
                lines.append(f"- {name} is empty: put your key in .env")
            else:
                lines.append(f"- {name} is not valid: check it against .env.example")
        raise SettingsError("\n".join(lines)) from None


def startup_line(settings: Settings) -> str:
    """The line the service prints when it starts, so that whoever runs it can see what it uses."""
    return f"Rota system: {settings.rota_url}, API key: {settings.rota_api_key}, batch limit: {settings.max_batch}"


def main() -> None:
    try:
        settings = load_settings()
    except SettingsError as error:
        raise SystemExit(str(error)) from None
    print(startup_line(settings))


if __name__ == "__main__":
    main()
