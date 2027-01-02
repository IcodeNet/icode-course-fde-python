# Type hints, checked by mypy

## Concept

Step 1.2 gives the project rules for the shape of its code. Ruff reads each line on its own, though: it cannot know that a function can return nothing, or that a value must be one of three words. Those are facts about **types**, the kinds of value that names hold, and a mistake with them is still a crash waiting for the right input.

The night engineer's round at the Acme Riverside Hotel needs directions to each job: "Floor 2, garden wing: room 214". A colleague's `find_room` looks up a room by number, and `directions` uses what it returns. Their tests pass, because every test uses a room that exists. Tonight's list includes room 999, and one job whose urgency is misspelt `"urgnet"`. Room 999 crashes `directions` with `AttributeError: 'NoneType' object has no attribute 'floor'`, and the misspelt urgency goes into the list without a word.

A **type hint** is a note in the code saying what kind of value a name holds: `number: str`, `-> Room | None`. Python itself ignores hints when it runs the code. [mypy](https://mypy.readthedocs.io/en/stable/) reads them, and finds the places where the code and its hints disagree, before the code runs.

## Theory

**`X | None` is a promise to check.** `ROOMS.get(number)` returns the room, or `None` when there is no such room. Written down, that is `def find_room(number: str) -> Room | None`. From then on, mypy refuses `room.floor` until the code has dealt with `None`: `Item "None" of "Room | None" has no attribute "floor"`. After `if room is None: return ...`, mypy knows that `room` is a `Room` below that line. This is called **narrowing**.

**A `Literal` names the only values allowed.** `Urgency = Literal["low", "normal", "urgent"]` says that an urgency is one of exactly three strings. `Job("214", "leaking tap", "urgnet")` is then an error that mypy reports where it is written, long before the handover list goes out. The [mypy guide to literal types](https://mypy.readthedocs.io/en/stable/literal_types.html) has more.

**Strict mode.** By default, mypy does not check a function that has no hints at all, so untyped code passes in silence. Strict mode (`strict = true` under `[tool.mypy]` in `pyproject.toml`) turns on a set of checks; among them, every function must have hints (`no-untyped-def`), and typed code may not call untyped code (`no-untyped-call`). On the starter, mypy without strict mode reports only the misspelt urgency, because `Job` has hints. Strict mode adds the two untyped functions. Once they have hints, mypy finds the room that may be `None`. The course's repository tests check each of these three results against the real mypy. The [mypy configuration file reference](https://mypy.readthedocs.io/en/stable/config_file.html) lists every setting.

**Starting with existing code.** A customer's code base rarely starts typed. The usual path, in the [mypy guide to using mypy with an existing code base](https://mypy.readthedocs.io/en/stable/existing_code.html), is to add hints one module at a time and turn on strictness as each one is done. This step does it for one small module.

**Do not switch the checker off.** `# type: ignore` hides an error on one line, and `Any` means "any type at all": mypy stops checking whatever has it. Each has narrow, honest uses, such as a library that has no hints. Neither belongs in code that you can type properly, and this step's tests check that `main.py` uses neither.

**Hints, tests and lint check different things.** The colleague's tests passed, because none used a missing room. Ruff passed, because every line is well formed. mypy reads every path through the code, including the one where the room is missing, without needing a test that takes it. Module 3 adds the tests that would have found it too.

## Check questions

```question
id: get-returns-none
prompt: What should the return hint of `find_room`, which returns `ROOMS.get(number)`, be?
options:
  - "-> Room"
  - "-> Room | None"
  - "-> dict"
answer: "-> Room | None"
explanation: >-
  `dict.get` returns None when the key is missing. Writing `Room | None` makes mypy insist that every caller deals
  with the missing room, which is exactly the bug in `directions`.
```

```question
id: narrowing
prompt: 'After `room = find_room(job.room)` and `if room is None: return "..."`, why does mypy accept `room.floor` on the next line?'
options:
  - Because mypy stops checking after an if statement
  - Because the code below can only run when room is not None, so mypy narrows its type to Room
  - Because floor is an int
answer: Because the code below can only run when room is not None, so mypy narrows its type to Room
explanation: >-
  mypy follows the code's branches. Once the None case has returned, the only possibility left is Room. This is
  called narrowing.
```

```question
id: strict-mode
prompt: Without strict mode, mypy says nothing about `find_room` and `directions` in the starter. Why?
options:
  - Because they are correct
  - Because by default mypy does not check the inside of a function that has no hints
  - Because mypy only checks classes
answer: Because by default mypy does not check the inside of a function that has no hints
explanation: >-
  Untyped functions are skipped by default, so a code base can adopt mypy gradually. Strict mode turns on, among other
  checks, a rule that every function has hints, so nothing is skipped in silence.
```

```question
id: literal-urgency
prompt: In your own words, what does `Literal["low", "normal", "urgent"]` give you that `str` does not?
answer: >-
  It lists the only three values an urgency may have, so mypy reports a misspelling such as "urgnet" where it is
  written, before the code runs. With `str`, any text is allowed and the mistake only shows when something later
  looks the urgency up.
explanation: >-
  Validation in Module 2 still checks urgencies that arrive from outside while the program runs. The Literal checks
  the ones written in our own code.
```

## Hands-on

Read `test_main.py` first. Then, in a second terminal from the `course` folder:

```sh
source .venv/bin/activate                     # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/14   # this step's folder: 14 is step 1.3
mypy main.py                                  # one error: the misspelt urgency
```

1. Add `strict = true` under `[tool.mypy]` in `pyproject.toml` and run `mypy main.py` again: it asks for hints on the two functions.
2. Add the hints: `find_room(number: str) -> Room | None` and `directions(job: Job) -> str`. Run mypy again and read what it finds now.
3. Make `directions` deal with a missing room: `"Room 999 is not on the room list: check with reception"`. Correct the misspelt urgency in `TONIGHT`.
4. Implement `engineer_round(jobs)`: the directions for each job, ordered by floor and then by room number, with the jobs for rooms that are not on the list at the end.
5. **Run tests**. The last tests run mypy, in strict mode, and ruff on your code.

Then run `python main.py`: floors 1, 2 and 3, and room 999 last, for reception to check.

## Recap and next

The code now says what each value is, and mypy holds it to that: a room that may be missing is dealt with, and an urgency is one of three words. **Next:** the Module 1 recap.
