# Start here: the goal, the terms and the path

## Concept

An AI engineer spends most of the day on ordinary software: reading a customer's data, checking it, calling other systems, handling failures, testing, and serving an API that other programs call. Many people come to AI from notebooks and short scripts. They can make a model answer once, but their code breaks on the first bad input, the first slow service or the second user. This course teaches that ordinary software as engineering in its own right, in Python, before any AI is added.

**The goal.** By the end of this course, you write Python the way production AI teams do: a project anyone can install the same way, typed and checked code, validated data, tests that fail when the behaviour breaks, calls to other systems with timeouts, limits and retries, and a small API service that a customer's team can run and take over. The last module puts all of it into one service for a synthetic hotel group: the acme-hotels maintenance log, the first version of [hotels portfolio project 5, icode-hotel-ops-log](https://github.com/IcodeNet/icode-hotel-ops-log). Why: hotel staff report broken things on paper and in chat, and jobs get lost; at the end you can show an employer or a customer a tested service, with a handover note, that their team can run.

**Who it is for.** You know basic Python: variables, functions, lists, dictionaries, loops and `if`. You can use a terminal and git at a basic level. You need no AI knowledge.

**How it runs.** Every example follows the Acme Riverside Hotel, part of acme-hotels, an invented hotel group. Every room, report and member of staff is made up. Each lesson runs on your own computer, offline and at no cost: `npm run setup` installs Python's test runner (pytest), the three tools that Module 1 uses (uv, ruff and mypy), and the libraries of the later lessons, such as Pydantic and Hypothesis, into the course's own Python environment, so you install nothing else by hand.

```text
Module 0   start here: the goal, the terms, and a script that breaks
Module 1   a real project: uv, ruff and mypy
Module 2   data you can trust: Pydantic, safe errors, settings and secrets
Module 3   tested code: pytest, fakes of other systems, property-based tests, coverage
Module 4   talking to other systems: timeouts, async, rate limits, retries, idempotency
Module 5   serving it: a FastAPI service, an API-key check, safe errors, in-memory tests, logs and health checks
Module 6   capstone (advanced): the acme-hotels maintenance log, a service for a customer
```

Modules 0 to 6 are written: the course is complete. Each module starts with what the module before it leaves unsolved.

**New to Icode Workshop?** Watch how it works before you go on: the [short video](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-90s.mp4) (1 minute 24 seconds) or the [full tour](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-3min.mp4) (3 minutes 20 seconds). Both show how to read a lesson, run the tests, reset your code and compare it with the solution. They are filmed in another iCode course, so the lessons look different and the buttons are the same. The voice is AI-generated, and [captions](https://github.com/IcodeNet/Icode-workshop/tree/main/docs/video) are available.

## Theory

**The main terms.** These come up in every module.

| Term | What it means | At the Acme Riverside Hotel |
|---|---|---|
| Type hint | A note in the code saying what kind of value a name holds, such as `room: str`. A checker, mypy in this course, reads it and finds mistakes before the code runs | mypy spots that a room looked up by number may not exist |
| Lint | An automatic check for mistakes and untidy code, without running it. ruff does it in this course | ruff spots a list that every call of a function shares by accident |
| Validation | Checking that incoming data has the right shape and values before using it. Pydantic does it from a class that describes the data | A report with no room number is refused with a clear reason |
| Test, fixture and fake | A test runs your code and checks the result. A fixture prepares what a test needs. A fake stands in for an outside service, so the test needs no network | A fake staff rota answers "who is on shift?" in a test |
| Property-based test | A test that tries hundreds of generated inputs against a rule, rather than a few examples chosen by hand | Any report at all is either a job or set aside, never a crash |
| Async | A way to wait for many slow things, such as network calls, at once instead of one after another | Asking the booking system about ten rooms at the same time |
| Rate limit | A cap we put on ourselves, such as at most 5 calls a second to the customer's rota system, so that we never overload it | The service never sends the rota system more than it can take |
| Retry with back-off | Trying a failed call again after a growing wait, with a little randomness (jitter) so that many clients do not all retry at the same moment | A call that times out is tried again after 1 second, then about 2, then about 4 |
| API service | A program that other programs call over HTTP, the language of the web. FastAPI builds one from Python functions | The front desk's system asks the maintenance service for today's open jobs |

How they differ:

- Type hints check **our own code**, before it runs. Validation checks **other people's data**, while it runs. Tests check **the behaviour we decided on**. Lint checks the code for known mistakes and keeps it tidy, so that a reviewer reads the logic and not the layout.
- A rate limit stops **us** sending too much. A retry deals with a call that **has already failed**.

**Where this course fits.** It is course 1 of the **forward deployed AI engineer** track. A forward deployed engineer works inside a customer's organisation: they find the problem, build a working AI system, take it into production, and stay until the customer's team has adopted it. Everything after this course assumes the engineering that this course teaches.

| Course | What it adds | Status |
|---|---|---|
| **1. Production Python for AI engineers (this course)** | The engineering under every AI system: projects, checks, validation, tests, calls to other systems and a service | Complete: Modules 0 to 6 written |
| 2. [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models) | Calling large hosted models safely, reusing this course's validation, fakes, retries and service | Written |
| 3. [MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents) | Giving agents safe access to a customer's systems | Written |
| 4. [Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval) | Finding the right passage in a customer's own documents | Written |
| 5. [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals) | Measuring an AI system before release, and watching it after | Written |
| 6. [Data pipelines for AI](https://github.com/IcodeNet/icode-course-fde-data) | Moving and preparing a customer's data for AI | Modules 0 to 6 written; Modules 7 and 8 coming soon, [its plan](https://github.com/IcodeNet/icode-course-fde-data/blob/main/docs/course-plan.md) |
| 7. [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship) | Containers and deployment where the customer runs things | Written |
| 8. [The field engagement capstone](https://github.com/IcodeNet/icode-course-fde-capstone) | A whole engagement, from first meeting to handover | Written |

Later on the path, [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) builds agents that use tools. Its lessons on structured output and on running a service use, for agents, the validation of Module 2 and the service basics of Module 5. If you want to see inside a language model first, [Homer AI](https://github.com/IcodeNet/homer-ai) builds a small one. Neither is needed here.

**A step.** Each step is a folder with a lesson (this page), a starter (`problem/`, shown as **Starter**), tests and a reference solution (`solution/`, shown as **Solution**). You edit your own copy of the starter in **Your code**, and the tests run with **Run tests**. A starter fails with `Not implemented: <function>` until you write the function. The tests are the specification: read them before you write code. They are practice feedback, not grading. Your work is saved in `.workshop/` in the course folder; **Reset your code to the starter** (in the **More actions** menu) brings back the starter and keeps a backup, and **Compare** shows your code next to the solution.

## Check questions

```question
id: hints-validation-tests
prompt: A report arrives from the hotel's tablet with no room number. Which of these catches it while the program runs?
options:
  - A type hint, because it says the room is a str
  - Validation, because it checks other people's data as it arrives
  - Lint, because it reads the code for mistakes
answer: Validation, because it checks other people's data as it arrives
explanation: >-
  Type hints and lint look at our code before it runs; neither sees the data. Validation checks each report as it
  arrives and refuses the bad one with a reason. Module 2 builds it with Pydantic; step 0.2 does a first version by hand.
```

```question
id: limit-or-retry
prompt: The customer's rota system asks every client to send at most 5 calls a second. What keeps our service within that?
options:
  - A retry with back-off
  - A rate limit
  - A longer timeout
answer: A rate limit
explanation: >-
  A rate limit caps what we send, before anything fails. A retry deals with a call that has already failed, and every
  retry must go through the rate limit too, or the retries themselves overload the system. Module 4 builds both.
```

```question
id: why-jitter
prompt: Why does a retry with back-off add a little randomness (jitter) to each wait?
options:
  - To make the code harder to predict for attackers
  - So that many clients that failed at the same moment do not all retry at the same moment
  - Because computers cannot wait an exact number of seconds
answer: So that many clients that failed at the same moment do not all retry at the same moment
explanation: >-
  When a service fails, every client sees the failure at once. With the same fixed waits they would all retry
  together and knock the service over again. A little randomness spreads the retries out.
```

```question
id: forward-deployed
prompt: In your own words, what does a forward deployed AI engineer do that a lab-only AI engineer does not?
answer: They work inside the customer's organisation, with the customer's real data and systems, take the AI system into production there, and stay until the customer's own team can run and change it.
explanation: >-
  That is why this course comes first on the track: the customer's team inherits the code, so it has to install the
  same way everywhere, be checked and tested, survive slow and failing systems, and be clear enough to take over.
```

## Hands-on

Module 1 runs uv, ruff and mypy. Before you start, check that this computer has them, at the versions the course is tested with. `main.py` holds `NEEDED`, the oldest version of each tool that the course supports, and `ask_tools()`, which asks each tool for its version. Write two functions, and read `test_main.py` first:

- `parse_version(text)` reads the first `major.minor[.patch]` in what a tool prints, such as `uv 0.14.0 (x86_64-unknown-linux-gnu)` or `mypy 2.5.0 (compiled: yes)`. A missing patch is `0`. Text with no version raises `ValueError("No version in: <text>")`.
- `readiness(found)` compares what each tool printed with `NEEDED` and returns one line per problem, saying what to run. Compare versions as tuples of numbers, not as text: as text, `"0.9.30"` sorts after `"0.14.0"`, because `9` comes after `1`.

Press **Run tests**. Red at the start is normal. The last test, `test_this_computer_is_ready`, asks the real tools on this computer: if it still fails once the others pass, its message says what to fix.

**Then run it.** Leave the terminal that runs `npm start` open. Open a second one, go to the `course` folder in it, and run:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/01   # this step's folder: 01 is step 0.1
python main.py
```

On Windows, activate with `.venv\Scripts\activate`. `source .venv/bin/activate` puts the course's Python environment first, so `python`, `uv`, `ruff` and `mypy` are the course's own. `npm run doctor` checks the same tools from the workshop's side.

## Recap and next

You know the goal of the course, its main terms and how they differ, where it sits on the forward deployed AI engineer track, and that your computer is ready. **Next:** step 0.2, a ten-line script that reads the hotel's maintenance reports, and the three reports that break it.
