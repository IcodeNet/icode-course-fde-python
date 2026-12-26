# Course plan: Production Python for AI engineers

This plan follows the seven parts in [AGENTS.md](../AGENTS.md#plan-a-course-from-these-examples). It is reviewed before any lesson is written.

This is course 1 of the **forward deployed AI engineer** track. A forward deployed engineer works inside a customer's organisation: they find the problem, build a working AI system, take it into production and stay until the customer's team has adopted it.

## Problem

AI engineers spend most of their time on ordinary software: reading a customer's data, checking it, calling other systems, handling failures, testing and serving an API. Many people who come to AI from notebooks or scripts can make a model answer once, but their code breaks on the first bad input, slow service or second user. The AI courses on our path assume the learner already writes production Python. None of them teaches it.

## Goal

Write Python the way production AI teams do: a project anyone can install, typed and checked code, validated data, honest tests, safe calls to other systems, and a small API service that a customer can run and hand over.

## Main terms

- **Type hint:** a note in the code saying what kind of value a name holds (`price: float`). A checker such as mypy reads them and finds mistakes before the code runs.
- **Validation:** checking that incoming data has the right shape and values before using it. Pydantic does this from a class that describes the data.
- **Test:** code that runs your code and checks the result. A **fixture** prepares what a test needs. A **fake** stands in for an outside service so the test needs no network.
- **Async:** a way to wait for many slow things (such as network calls) at once instead of one after another.
- **API service:** a program that other programs call over HTTP. FastAPI builds one from Python functions and the Pydantic models of their inputs and outputs.

How they differ: type hints check your own code before it runs; validation checks other people's data while it runs; tests check behaviour you decided on.

## Before

Basic Python: variables, functions, lists, dictionaries, loops and `if`. No AI knowledge is needed.

## Lessons

Learners see step numbers (1.1, 1.2 and so on). Each module ends with a recap.

- **Module 0 · Start here.** The opening, with a first small exercise that shows the problem: a ten-line script that reads hotel maintenance requests and breaks on three realistic inputs.
- **Module 1 · A real project.** The script becomes a project that installs the same way everywhere (uv). It is formatted and linted (ruff), and its type hints are checked (mypy). This answers "it works on my machine".
- **Module 2 · Data you can trust.** Module 1 checks our code, but not the data arriving from outside. Pydantic models validate a request and return clear errors for bad input. Settings and secrets come from the environment (pydantic-settings), never from the code.
- **Module 3 · Tested code.** We now trust the data, but not the behaviour. pytest, fixtures and parametrised cases are added, with fakes for outside services and coverage that means something. Every later module adds tests in this style.
- **Module 4 · Talking to other systems.** Real requests come from a booking system and a staff rota. httpx calls them and async runs many calls at once. Timeouts stop a slow call from hanging. A rate limit (aiolimiter, with an asyncio.Semaphore capping calls in flight) keeps us under what the customer's service allows. Retries with back-off (tenacity) handle the case where it is busy or down anyway, including its "too many requests" replies. Retrying and limiting are different jobs, and the module teaches both. Module 3's fakes test all of this offline.
- **Module 5 · Serving it.** The code becomes a FastAPI service other systems can call. It has request and response models from Module 2, a simple API-key check, structured logs and a health check.
- **Module 6 · Capstone (advanced).** The housekeeping and maintenance log for a synthetic hotel group, acme-hotels. It is a FastAPI service with a SQLite store (SQLAlchemy 2), validation, tests, a CI workflow and a written handover note for the customer's team. This is project 5 of the hotels portfolio in iCode HQ.

Each module uses the one before it: the project from Module 1 holds the models from Module 2, which Module 3 tests. Module 4 adds calls tested with Module 3's fakes, Module 5 serves them, and Module 6 puts it all together for a customer.

## Ends with

A working, tested and documented service for a realistic customer, which the learner can show a hiring manager.

## Next

- **Course 2 of the track (planned), Calling frontier models in production:** adds a language model to the capstone service. It uses its validation, tests, retries and API.
- **[LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course):** its structured output and "running it as a service" lessons build on Modules 2 and 5.

## What's new here

The comparison covers every course in the iCode catalogue.

| Module | Builds on | New? |
|---|---|---|
| 0 to 5 | — | New: no course in the catalogue teaches production Python engineering |
| 6 | Modules 1 to 5 | New. LangChain lesson 15 serves an agent; this capstone serves plain code first, so the engineering is learned before any AI is added |

## Libraries

uv, ruff, mypy, Pydantic v2, pydantic-settings, pytest, pytest-cov, httpx, aiolimiter, tenacity, FastAPI, uvicorn, structlog, SQLAlchemy 2. All are free and run on a laptop. No step costs money.
