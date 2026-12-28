# No lost updates, and an audit trail of every change

## Concept

Step 6.5 checks every move against the job's status. It does not check that the job is still the one the caller saw. At 07:58 the night duty manager opens job-0007 and decides on Robin; at 07:59 the morning duty manager, on another screen, gives the same job to Kit. Both screens read "reported", both moves are allowed, and the second simply overwrites the first. Kit and Robin both think the leak is theirs, or neither does, and nothing in the service shows that anything happened. That is a **lost update**: a change made on the strength of a reading that was already out of date.

And when the hotel asks "who moved this job back to the queue at three in the morning?", the service cannot say: it keeps only the job as it is now. This step fixes both. Every job carries a **version number** that refuses a change from an out-of-date reading, and every change is written to an **audit trail**, in the same transaction as the change itself.

## Theory

**Optimistic locking.** One way to stop lost updates is to lock the job while someone looks at it, so nobody else can change it; that is pessimistic, and a manager who walks away leaves it locked. **Optimistic locking** lets everyone read, and checks at the moment of writing whether the job changed since. Each job has a `version`, 1 when it is made and one more on every change, and the caller sends back the version it read:

```json
PATCH /jobs/job-0007   {"status": "assigned", "engineer": "Kit Example", "version": 1}
```

When the job is at version 2 by then, the service refuses with **409 Conflict** and the words "the job has changed since you read it: read it again, then decide". The second manager's screen reloads the job, sees Robin, and decides with the facts. HTTP has its own way to say the same, an `ETag` header on the answer and `If-Match` on the change, refused with **412 Precondition Failed** ([RFC 9110: If-Match](https://www.rfc-editor.org/rfc/rfc9110#section-13.1.1)); this service puts the version in the JSON, where every caller sees it.

**Two checks, for two timings.**

1. **The caller read long ago.** `move_job` compares `record.version` with `move.version` and raises `StaleJob` when they differ.
2. **Two requests read at the same moment.** Both pass the first check. SQLAlchemy's `version_id_col` stops the second: it writes every update as `UPDATE jobs SET ..., version = 2 WHERE number = 7 AND version = 1`. The first update changes the row; the second finds no row with version 1, and SQLAlchemy raises `StaleDataError` rather than overwrite the change ([SQLAlchemy: configuring a version counter](https://docs.sqlalchemy.org/en/21/orm/versioning.html)). `move_job` turns it into `StaleJob` as well.

**A move that changes nothing still writes the row.** SQLAlchemy writes no `UPDATE` for a record whose values have not changed, and with no `UPDATE` there is no `WHERE version = 1` to check. Assigning the same engineer again changes nothing in the row, so a request that read version 1 could succeed after someone else had moved the job to version 2. `flag_modified(record, "status")` marks the record as changed, so every accepted move writes the row, adds one to its version, and passes through the check. A test with two sessions makes the race certain.

The second check is the one that cannot be skipped: no code of ours can see two requests at once, and the database's `WHERE` can. One test sends two managers' moves together with `asyncio.gather`: one gets 200 OK, the other 409 Conflict. Whether the two reads land before either write depends on timing, so another test makes it certain with two sessions: the first keeps its own copy of the job, still at version 1, while the second moves it to version 2. The first session's `move_job` then reads its kept copy, its version check passes, and only the `WHERE` can catch the change. (A session holds its objects weakly: the test keeps a name for the copy, or the session would forget it and read version 2 from the database.) Migration `0004` adds the column with a server default of 1, so the jobs already in the table start at version 1.

**An audit trail, in the same transaction.** `job_events` gets one row for every change: the job, the time, the role, the status before and after, and the engineer when the move assigns one. A report is the first event, from no status to `reported`. Rows are only ever added, never changed, so the history can be trusted. The column `job_number` is a **foreign key** to the jobs table: SQLite refuses an event for a job that does not exist, because `make_engine` switches foreign keys on (step 6.1).

The event is added inside the same `async with session.begin():` as the change. That is the point of the transaction: the move and its record are kept together or not at all. Written in a second transaction, a crash between the two would leave a change with no record, which is the one an audit is looking for; a refused move rolls back with its event, so the history holds only what happened. A repeated report (step 6.4) writes no event, since nothing changed.

`GET /jobs/{job_id}/history` shows the events, oldest first, with their times in UTC; step 6.7 shows times in the hotel's own zone. The history gives the engineer's name, which the duty manager needs; the logs still never do (step 5.5).

## Check questions

```question
id: lost-update
prompt: Two duty managers read job-0007 at version 1 and assign it to different engineers at the same moment. What happens?
options:
  - The second assignment overwrites the first
  - One gets 200 OK; the other gets 409 Conflict and reads the job again
  - Both get 409 Conflict
answer: One gets 200 OK; the other gets 409 Conflict and reads the job again
explanation: >-
  The first update moves the job to version 2. The second update's WHERE version = 1 then matches no row, and the
  service tells that manager the job has changed.
```

```question
id: why-where-version
prompt: move_job already compares record.version with move.version. Why is version_id_col needed as well?
options:
  - The comparison in Python is slower
  - Two requests that read at the same moment both pass the comparison; only the database's WHERE sees which wrote first
  - SQLite cannot compare numbers
answer: Two requests that read at the same moment both pass the comparison; only the database's WHERE sees which wrote first
explanation: >-
  The comparison catches a caller who read long ago. The WHERE in the UPDATE catches the race between reading and
  writing, which no single request can see.
```

```question
id: same-transaction
prompt: Why is the audit event written in the same transaction as the move?
options:
  - It is faster
  - So the move and its record are kept together or not at all; a crash between two transactions would leave a change with no record
  - SQLite allows one transaction per request
answer: So the move and its record are kept together or not at all; a crash between two transactions would leave a change with no record
explanation: >-
  An audit trail that can miss changes cannot be trusted. One transaction makes the change and its record one thing.
```

```question
id: optimistic-pessimistic
prompt: In your own words, why does a hotel's job service lock optimistically rather than lock a job while someone looks at it?
answer: >-
  Most of the time nobody else is changing the same job, so checking at the moment of writing costs almost nothing.
  A lock held while a manager reads would block everyone else, and a manager who walks away from the screen would
  leave the job locked.
explanation: >-
  Optimistic locking pays only when there is a conflict, and then it tells the caller exactly what to do: read
  again.
```

## Hands-on

Read `migrations/versions/0004_versions_and_history.py`, `JobRecord`, `JobEvent` and `test_main.py` first. Then, in `main.py`:

1. Implement `move_job`: the version check, the move of step 6.5, the event, and `StaleDataError` turned into `StaleJob`.
2. Implement `job_history` and the endpoint `history`.

Press **Run tests**. Then, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/65    # this step's folder: 65 is step 6.6
python main.py                               # one assignment, one refused as stale, and the history
alembic upgrade head                         # brings maintenance.db to revision 0004
```

**Experiment:** take the `except StaleDataError` out of `move_job` and run the tests. `test_a_change_made_after_the_job_was_read_is_never_overwritten`, the test with two sessions, fails with `StaleDataError`, which a caller would see as 500 Internal Server Error; the two managers at once may fail too, when their reads happen to land together. Put it back, and take out the version check `record.version != move.version` instead: the test with two sessions still passes, refused by the `WHERE`, and `test_a_move_from_an_old_version_is_409_and_changes_nothing` fails, because with no explicit check a caller who read long ago gets no 409.

## Recap and next

No update is lost now: every job has a version, an out-of-date move is refused with 409 Conflict whether it read long ago or at the same moment, and every change, the report included, is in an audit trail written in the same transaction. **Next:** step 6.7 builds the duty manager's daily summary, in the hotel's own time.
