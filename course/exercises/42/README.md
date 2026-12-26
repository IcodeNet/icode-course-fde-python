# A week at once: async calls and a cap on how many are in flight

## Concept

Step 4.1 gives every call to the rota system four limits. One call is still one wait, though, and the duty manager's week view needs seven: who is on shift on each day from Monday to Sunday. Asked one after another, seven calls of half a second each take three and a half seconds, and almost all of that time the program does nothing but wait for the network.

**Async** lets one program wait for many slow things at once. While the call for Monday waits for its answer, the call for Tuesday is sent, and so on: seven calls take about as long as the slowest one. Sending all of them at once has a cost too. The rota system belongs to another team, it has limits of its own, and a busy week view multiplied by every hotel's screen can overload it. So the calls run together, with a **cap**: at most four in flight at any moment, the number the rota system's team asks for.

## Theory

**Coroutines and the event loop.** A function written `async def` is a **coroutine function**: calling it does not run it, but gives a coroutine, which runs when something awaits it. Inside one, `await` marks a point where the code waits, such as `await client.get(...)`. While it waits, the **event loop**, the part of Python's [asyncio](https://docs.python.org/3/library/asyncio.html) that runs coroutines, switches to another one that is ready. `asyncio.run(main())` starts an event loop, runs `main()` to the end and closes the loop. Nothing runs at the same instant: the program switches at each `await`, so it is fast when the waiting is on the network, and no faster for code that only computes.

**The async client.** `httpx.AsyncClient` is the async twin of `httpx.Client`: the same address, headers and timeouts, and `await client.get(...)` instead of `client.get(...)`. It is closed with `async with`. `httpx.MockTransport` works with it too, and its handler may itself be an `async def`. The [httpx guide to async](https://www.python-httpx.org/async/) has the details. `engineers_on_shift` is the call from step 4.1 with one `await` added.

**Many at once, with a TaskGroup.** A **task** is a coroutine that the event loop runs alongside the others. `asyncio.TaskGroup` starts them and waits for all of them:

```python
async with asyncio.TaskGroup() as group:
    tasks = [group.create_task(one_day(day)) for day in days]
results = [task.result() for task in tasks]
```

When one task raises, the group cancels the tasks that are still running, waits for them, and raises an **ExceptionGroup**, an exception that holds every error that the tasks raised ([asyncio tasks](https://docs.python.org/3/library/asyncio-task.html#task-groups)). The caller of the week view handles one `RotaError`, as in step 3.2, so `except* RotaError as failures:` catches the group's rota errors, and `raise failures.exceptions[0] from None` raises the first one by itself. `except*` is the form of `except` for exception groups ([the Python tutorial](https://docs.python.org/3/tutorial/errors.html#raising-and-handling-multiple-unrelated-exceptions)).

**A cap, with a semaphore.** An `asyncio.Semaphore(4)` holds four places. `async with gate:` takes one, and waits when all four are taken; leaving the block gives the place back, and the task that has waited longest takes it. Put it around the call itself, inside each task, and never more than four calls are in flight, however many tasks there are. It also keeps this program well below the client's pool of 100 connections, so the pool timeout from step 4.1 never runs out.

**When a day fails.** The tasks still waiting for a place are cancelled and never send their call. The one task that has just been given the place freed by the failed call may already have sent it: cancelling stops it at its next `await`, not before. Cancelling saves work; it does not undo a call that has been sent.

**A cap is not a rate limit.** A cap says how many calls are in flight at once. It says nothing about how many start each second: when the rota system answers fast, four at a time can still be hundreds a second. Step 4.3 adds a limit on calls per second, and the two work together.

Async is also how an agent waits for its tools: [LangChain and LangGraph, lesson 12](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/12/README.md) uses it for tools served by an MCP server, a program that offers tools to agents, with a time limit on each.

## Check questions

```question
id: why-async
prompt: Why are seven async calls to the rota system faster than seven calls one after another?
options:
  - Because async makes Python run seven times faster
  - Because the program sends the next call while the others wait for their answers, so the waits overlap
  - Because async calls skip the timeout
answer: Because the program sends the next call while the others wait for their answers, so the waits overlap
explanation: >-
  Almost all the time of a network call is waiting. The event loop switches to another task at each await, so the
  seven waits happen together and the week takes about as long as the slowest day.
```

```question
id: semaphore-place
prompt: Where does the semaphore go, so that at most four calls are in flight?
options:
  - Around the whole TaskGroup
  - Around the call to the rota system, inside each task
  - Around asyncio.run
answer: Around the call to the rota system, inside each task
explanation: >-
  Every task asks the semaphore for a place just before it calls, and gives it back as soon as the answer arrives.
  Around the whole group, it would be taken once, and all seven calls would still run at once.
```

```question
id: cap-or-rate
prompt: The cap is four calls at once, and the rota system answers in 10 milliseconds. How many calls can start in one second?
options:
  - At most four
  - Up to about 400, because each place is given back after 10 milliseconds and used again
  - Exactly seven
answer: Up to about 400, because each place is given back after 10 milliseconds and used again
explanation: >-
  A semaphore caps how many calls are in flight, not how many start each second. A limit of calls per second is a
  different tool, which step 4.3 builds.
```

```question
id: exception-group
prompt: In your own words, why does week_of_engineers catch the ExceptionGroup and raise the first RotaError by itself?
answer: >-
  Code that calls the rota system handles a RotaError, as every step since 3.2 does. A TaskGroup wraps the errors of
  its tasks in an ExceptionGroup, which an `except RotaError` does not catch, so the week view takes the first rota
  error out of the group and raises it, and its callers stay the same.
explanation: >-
  The TaskGroup is a detail inside week_of_engineers. Its callers should see the same one error that a single call
  gives.
```

## Hands-on

Read `test_main.py` first. Its fake rota system counts the calls in flight, and hands control back with `asyncio.sleep(0)`, which lets the others run and takes no time. Then, in `main.py`:

1. Implement `engineers_on_shift(client, day)`: step 4.1's call, with `await client.get(...)`, and the reasons in its docstring.
2. Implement `week_of_engineers(client, first_day, at_once=AT_ONCE)`: a `ValueError` below 1, an `asyncio.Semaphore(at_once)` around each call, the seven days in an `asyncio.TaskGroup`, `except*` for a failure, and a dictionary in day order.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/42    # this step's folder: 42 is step 4.2
python main.py                               # the same week with 1, 4 and 7 calls at once
mypy main.py
```

`main.py`'s own fake takes a tenth of a second to answer, so you see the difference: about 0.7 seconds one at a time, 0.2 with four at once and 0.1 with all seven.

## Recap and next

The week view sends its seven calls together, never more than four in flight, and a failed day is one `RotaError` that stops the calls not yet sent. **Next:** step 4.3 caps how many calls start each second.
