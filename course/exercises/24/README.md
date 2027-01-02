# Settings and secrets from the environment

## Concept

Step 2.2 makes the service's answers safe. The service also needs settings of its own: where the staff rota system is (the system that says who is on shift, which Module 4 calls), the key that the rota system gives it, and the largest batch of reports it accepts. A colleague's version writes them in the code:

```python
ROTA_API_KEY = "acme-demo-rota-key"
```

That key is now in git, in every copy of the repository, and in its history after someone deletes the line. Every computer that runs the code uses the same key, so the test service and the live one cannot have different keys. Changing the key means changing the code. And when the service starts with a wrong setting, nothing says so until the first call to the rota system fails, hours later.

A **setting** is a value that changes between the places the code runs, such as a web address or a limit. A **secret** is a setting that gives access to something, such as an API key (a password that a program sends with each call) or a database password. Both belong outside the code, in the **environment**: the named values, called environment variables, that the operating system gives each program when it starts. The [twelve-factor app guide to config](https://12factor.net/config) explains why.

## Theory

**A settings model.** [pydantic-settings](https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/) adds `BaseSettings`, a Pydantic model whose fields are read from the environment. Each field is a setting, with the type hints and rules of step 2.1, so a setting that is not valid is refused at start-up, with the field named. `env_prefix="ACME_"` in `model_config` reads the field `rota_api_key` from the variable `ACME_ROTA_API_KEY`. The names are not case-sensitive by default.

**A `.env` file for your own computer.** Setting variables by hand in each terminal is tiring, so `Settings(_env_file=".env")` also reads a file of `NAME=value` lines. The rules:

- A variable in the environment wins over the same name in the file. A server sets its real values in the environment; the file is for a developer's own computer.
- A file that does not exist is not an error: there is simply nothing in it to read.
- A `.env` file often holds other tools' settings too. A settings model refuses names it does not know, by default, so `OTHER_TOOL_TOKEN=abc` in the file stops the service from starting. `extra="ignore"` in `model_config` lets it ignore them. The cost: a misspelt optional setting, such as `ACME_MAX_BACTH=50`, is ignored too, without a word, and the default of 200 stays. Copy names from `.env.example` rather than typing them.

The course's repository tests check each of these three rules against the installed pydantic-settings.

**Git never sees `.env`.** The step's `.gitignore` lists `.env` and `.env.*`, so git leaves those files out of every commit, and `!.env.example` brings one back in. `.env.example` lists every setting with no secret values, and is committed: a new member of the team copies it to `.env` and fills in their own key. The workshop's editor does not show files whose names start with a dot, so open these two in the terminal.

**A secret that never prints.** A field of type `SecretStr` holds the key and hides it: `str()` gives `**********`, the settings' `repr` shows `SecretStr('**********')`, and `model_dump_json()` writes `"**********"`. The real value comes out only when the code asks for it by name, with `settings.rota_api_key.get_secret_value()`, at the one place that sends it to the rota system. A start-up line, a log entry or an error report that includes the settings cannot leak the key by accident. The [Pydantic types reference](https://pydantic.dev/docs/validation/latest/api/pydantic/types/) describes `SecretStr`.

**No default for a secret.** `rota_api_key: SecretStr = Field(min_length=1)` has no default, so the service cannot start without a key, and the key cannot be empty: `ACME_ROTA_API_KEY=` with nothing after it, as in `.env.example`, is refused too, with its own line: `ACME_ROTA_API_KEY is empty: put your key in .env`. A default key in the code is the same leak as the colleague's line.

**Fail at start-up, clearly.** `load_settings` turns a `ValidationError` into a `SettingsError` with one line per problem, which names the environment variable, says what to do, and never shows the value. `main` ends the program with `raise SystemExit(message)`: Python prints the message on the error stream and the program stops with exit status 1, which tells whatever started it that something went wrong. `from None` leaves out the `ValidationError` that caused it, so the person starting the service reads two lines, not a page of traceback (the list of calls that Python prints when an error is not handled). `hide_input_in_errors=True` in the settings' `model_config` keeps every value out of the `ValidationError`'s own text too, in case it is logged before `load_settings` handles it.

**mypy and Pydantic.** Pydantic ships a mypy plugin that understands models and settings: without it, mypy in strict mode does not know the `_env_file` argument of `Settings` and reports `call-arg`. This step's `pyproject.toml` turns the plugin on, with `plugins = ["pydantic.mypy"]` under `[tool.mypy]`, so `mypy main.py` in the step's folder checks the code as step 1.3 does. The course's repository tests run it on this module's solutions.

## Check questions

```question
id: env-wins
prompt: The server's environment sets ACME_MAX_BATCH=100, and a .env file in the same folder says ACME_MAX_BATCH=50. What does the service use?
options:
  - "50, because the file is read last"
  - "100, because a variable in the environment wins over the .env file"
  - It refuses to start, because the two disagree
answer: "100, because a variable in the environment wins over the .env file"
explanation: >-
  The environment is where a server sets its real values; .env is a convenience for a developer's own computer. So
  the environment wins, and a stray .env file cannot override production settings.
```

```question
id: secretstr-print
prompt: What does `print(settings.rota_api_key)` show, when the field is a SecretStr?
options:
  - The key
  - "**********"
  - An error, because secrets cannot be printed
answer: "**********"
explanation: >-
  SecretStr masks its value in str(), repr() and JSON output. The key comes out only through get_secret_value(),
  which the code calls on purpose where the key is sent.
```

```question
id: extra-ignore
prompt: Why does this step's settings model set extra="ignore"?
options:
  - So that a misspelt ACME_ variable is ignored
  - Because a .env file often holds other tools' settings, and by default a settings model refuses names it does not know, so the service would not start
  - Because ignore is faster than forbid
answer: Because a .env file often holds other tools' settings, and by default a settings model refuses names it does not know, so the service would not start
explanation: >-
  Unlike the report model, whose input comes from one place, a .env file is shared. The model reads its own ACME_
  settings and leaves the rest alone.
```

```question
id: no-default-key
prompt: In your own words, why does the key have no default value, even a harmless-looking one?
answer: >-
  A default in the code is a key in git, which everyone with the repository can read, and the same key on every
  computer. Worse, the service would start without anyone setting a real key, and fail only later. With no default,
  a missing key stops the service at once with a message that names ACME_ROTA_API_KEY.
explanation: >-
  Failing at start-up, with a clear message, is far cheaper than failing at the first call to the rota system,
  in the middle of the night.
```

## Hands-on

Read `test_main.py` first. Then, in `main.py`:

1. Delete `ROTA_API_KEY`, and make `rota_api_key` a `SecretStr` with no default: `rota_api_key: SecretStr = Field(min_length=1)`.
2. Add `extra="ignore"` and `hide_input_in_errors=True` to `model_config`.
3. Implement `load_settings(env_file)`: create `Settings(_env_file=env_file)`, and turn a `ValidationError` into a `SettingsError` with the message in the docstring. `env_name(field)` gives each variable's name.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/24  # this step's folder: 24 is step 2.3
python main.py                               # stops: ACME_ROTA_API_KEY is missing
cat .env.example                             # Windows: type .env.example
cp .env.example .env                         # Windows: copy .env.example .env
```

Open `.env` in an editor, put any made-up value after `ACME_ROTA_API_KEY=`, save it and run `python main.py` again: the service starts and prints its settings, with the key as `**********`. **Experiment:** run `ACME_MAX_BATCH=5000 python main.py` and read the message; that form sets the variable for one command only. In PowerShell, run `$env:ACME_MAX_BATCH = "5000"`, then `python main.py`, and afterwards remove the variable with `Remove-Item Env:ACME_MAX_BATCH`. Then run `mypy main.py`: with the plugin, it finds nothing.

## Recap and next

The service reads its settings from the environment and from a `.env` file that git never sees, keeps the key masked everywhere it might be printed, and refuses to start, with a clear message, when a setting is missing or wrong. **Next:** the Module 2 recap.
