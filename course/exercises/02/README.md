# A ten-line script meets real reports

## Concept

Step 0.1 sets out the goal: Python that survives a customer's real data. This step shows why that is hard, on the first job the Acme Riverside Hotel asks for.

Staff report maintenance problems on a tablet, as one line each: `Room 214 - leaking tap in the bathroom - urgent`. The maintenance team wants the reports as jobs: a room, an issue and an urgency. A first script does it in ten lines (`first_script` in `main.py`), and it is right for the report it was written for. Tonight's reports also include three that real staff type every week:

| Report | What the first script does |
|---|---|
| `kettle not working - normal`: no room number | Crashes with `ValueError: not enough values to unpack`, and the night's other reports are lost with it |
| `Room 999 - no hot water - urgent`: a room that does not exist | Makes a job for room 999, without a word. Somebody walks to a room that is not there |
| `ROOM 312 - AIR CONDITIONING NOT WORKING`: capital letters, no urgency | Crashes in the same way. Given an urgency, it still reads the room as `ROOM 312` and the urgency as `URGENT`, which no other code expects |

None of these is exotic. Each is what happens when code trusts the shape of data that people type. A crash is the honest failure; the job for room 999 is worse, because nothing says it is wrong.

## Theory

**Two kinds of bad input.** Some reports cannot be read at all: no room number, no urgency. Some can be read and are still wrong: room 999 is a perfectly good number for a room that does not exist. Checking the shape of the text catches the first kind. Only checking the value against what the hotel knows, its list of rooms, catches the second.

**Set aside, do not stop.** A batch of reports is many independent pieces of work. One bad report must not stop the rest, and it must not vanish either. The safe pattern is to return two lists: the jobs, and the reports a person must check, each with a plain reason ("room 999 does not exist"). The duty manager reads the reasons; nobody reads a stack trace at 3 am.

**Be forgiving about form, strict about meaning.** `ROOM 312`, `room 312` and `Room  312` all mean the same room, so the reader accepts any mix of capitals and spaces. `asap` is not one of the hotel's urgencies, so the reader does not guess: it sets the report aside. Guessing is how a "low" leak becomes an "urgent" one, or the other way round.

**Why it is in this order.** Here you check reports by hand, with `str.split`, a regular expression (a pattern for matching text; Python's is the [`re` module](https://docs.python.org/3/library/re.html)) and `if`. Module 2 does the same job with Pydantic, which describes the data once as a class and checks it for you, with field rules and clear errors. Writing the checks by hand first shows what Pydantic saves you, and what it cannot know without being told, such as the hotel's list of rooms.

`Job` and `NeedsCheck` in `main.py` are [dataclasses](https://docs.python.org/3/library/dataclasses.html): small classes that only hold values, with `__init__` and `==` written for you. `frozen=True` stops anyone changing a job after it is made. The return type `Job | NeedsCheck` means "a Job or a NeedsCheck"; step 1.3 explains type hints like this one.

## Check questions

```question
id: worst-failure
prompt: Of the first script's three failures, why is the report for room 999 the most dangerous?
options:
  - Because it crashes the script
  - Because it produces a job that looks right and is wrong, with no error anywhere
  - Because 999 is too large for a room number
answer: Because it produces a job that looks right and is wrong, with no error anywhere
explanation: >-
  A crash is seen at once. A job for a room that does not exist goes to the maintenance team as if it were real, and
  someone only finds out on the third floor. Silent wrong answers cost more than loud failures.
```

```question
id: shape-or-value
prompt: Which check catches "Room 999 - no hot water - urgent"?
options:
  - Checking the shape of the text
  - Checking the value against the hotel's list of rooms
  - Converting the text to lower case
answer: Checking the value against the hotel's list of rooms
explanation: >-
  The report has the right shape: a room, an issue and an urgency. Only the hotel knows which rooms exist, so the
  reader needs the list of rooms (`ROOMS`) to tell that 999 is wrong.
```

```question
id: asap-urgency
prompt: A report ends with "asap". Why does read_report set it aside rather than treat it as "urgent"?
options:
  - Because "asap" is too short
  - Because guessing the meaning of input that is not on the list can send the wrong priority to the team; a person decides instead
  - Because Python cannot compare strings in lower case
answer: Because guessing the meaning of input that is not on the list can send the wrong priority to the team; a person decides instead
explanation: >-
  Be forgiving about form (capitals and spaces) and strict about meaning. When the meaning is not certain, a person
  checks it, with the reason in front of them.
```

```question
id: one-bad-report
prompt: Why does read_all return two lists rather than raise an error on the first bad report?
answer: Each report is independent work. Raising on the first bad one loses every good report after it, which is what the first script does. Two lists keep every job and still show each bad report, with its reason, to a person.
explanation: >-
  The capstone in Module 6 uses the same rule: a report that is unclear is marked for a person to check, and the
  other reports carry on.
```

## Hands-on

Read `test_main.py` first. Its first five tests pass from the start: they show the first script failing in the three ways above. Then implement, in `main.py`:

- `read_report(report, rooms)` returns a `Job`, or a `NeedsCheck` with one of these reasons: `"no room number"`, `"room <number> does not exist"`, `"no urgency"` or `"no issue"`. The docstring gives the rules. Split on `" - "`, strip the spaces from each part, match the first part with `re.fullmatch(r"room\s+(\d+)", ..., flags=re.IGNORECASE)`, and check the last part against `URGENCIES` in lower case. Everything in between is the issue, so an issue may contain `" - "` itself.
- `read_all(reports, rooms)` reads every report in order and returns `(jobs, to_check)`.

Press **Run tests**. When they pass, run it in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/02   # this step's folder: 02 is step 0.2
python main.py
```

It prints three jobs and three reports for the duty manager, each with its reason. **Experiment:** add `"Room 215 - shower drains slowly - asap"` to `TONIGHT` and run it again: it joins the reports to check, as `no urgency`.

## Recap and next

A ten-line script is right for the input it was written for, and wrong for the input people really type. You read each report safely, kept every good one, and set the unclear ones aside with a reason. **Next:** the Module 0 recap, then Module 1, which makes this kind of code into a project that anyone can install and check the same way.
