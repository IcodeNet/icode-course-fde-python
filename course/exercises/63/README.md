# Safe to repeat: idempotency keys kept in the database

## Concept

Step 6.3 records every report as a new job. Picture the tablet app on the hotel's weakest wifi, in the basement plant room. A porter reports the leak; the service makes job-0007 and answers; the answer is lost on the way back. The app retries, as step 4.4 taught it to, and the service makes job-0008. Two engineers are sent to one leak, and the duty manager's queue fills with copies.

Step 4.5 solves this from the caller's side: an **idempotency key**, a unique id the caller makes once for each thing it wants done and sends with every attempt. This step builds the other side, in our own service. A report that comes with an `Idempotency-Key` header makes one job, however many times it arrives, even when the copies arrive at the same moment.

## Theory

**The key, kept with the job.** Migration `0002` adds two columns to the jobs table: `idempotency_key`, the caller's key, and `report_hash`, a fingerprint of the report it came with. A **unique index** on the key, `ix_jobs_idempotency_key`, makes the database refuse a second row with the same key. SQLite lets any number of rows have no key at all (NULL), so reports without one are unaffected. Read the migration: it uses `op.batch_alter_table` (step 6.2), and both columns may be empty, so the jobs already in the table need no value.

**Insert first, look second.** The obvious code looks first:

```python
first = await find_by_key(session, key)      # no job with this key yet
if first is None:
    add the job                               # ...but another copy may have got here first
```

Two copies that arrive together both find nothing, and both insert. Only the database sees every request, so the database decides. `record_report` inserts first, inside `async with session.begin():`. When the unique index refuses the insert, SQLAlchemy raises `IntegrityError` and the block rolls back; only then does the code look up the job that holds the key, and that job is the one the first copy made. A test sends five copies at once with `asyncio.gather`, and they all get job-0001; written look-first, the same test fails.

`IntegrityError` covers every broken rule, not only the unique index. When the lookup finds no job with the key, the error came from something else, such as a CHECK rule, and `record_report` raises it again rather than hide it.

**Same key, same report?** A key that comes back with a different report is a bug in the caller, such as a key reused for a second leak. The fingerprint tells the two apart: `report_hash` is the SHA-256 of `report.model_dump_json()`, 64 hexadecimal digits that change when any field changes ([hashlib](https://docs.python.org/3/library/hashlib.html)). It is taken **after** validation, so two copies that differ only where Pydantic tidies them, `"URGENT"` and `"urgent"` or spaces around the issue, are the same report.

**What the caller gets back.** The [IETF draft on the Idempotency-Key header](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/) describes these answers, and step 4.5's client already expects them:

- **The same report again:** **201 Created** with the same job and `Location`. The caller repeated the request because it lost the first answer, so that job is what it needs. In this step a job never changes after it is made, so this is the first answer exactly. From step 6.5 on, jobs move, and a repeat that comes after a move gets the job as it is now, with its new status; the draft keeps the first answer itself, and the handover of step 6.8 lists the difference as a known limit. The log says `report_repeated` instead of `job_reported`, so the team can count retries.
- **The key with another report:** **422 Unprocessable Content**, with the field `Idempotency-Key` and the problem "was sent before with a different report".
- **A key that is not plain:** a key must be 8 to 64 letters, digits or `-`, such as a UUID (step 4.5), checked by FastAPI's `Header(pattern=...)`, and refused with 422 in the safe words of step 2.2.
- **No 409 Conflict for "still being handled".** The draft has one for a key whose first request is still at work. Here the key and its job are written in one transaction: either both exist or neither does, so there is never a key without its answer.

**When the report itself changes.** The fingerprint is taken from every field of the `Report` model. A release that adds a field with a default changes the fingerprint of every report, so a retry that spans that release would be refused as a reused key; the handover lists this too.

**How long keys are kept.** These keys stay with their jobs. A service with far more traffic forgets keys after a set time, such as a day, as the draft suggests; the handover of step 6.8 lists this as a known limit.

## Check questions

```question
id: insert-first
prompt: Why does record_report insert first and look second, rather than look first?
options:
  - Inserting is faster than reading
  - Two copies arriving together can both find no job; only the database's unique index sees every request
  - Looking first needs a second session
answer: Two copies arriving together can both find no job; only the database's unique index sees every request
explanation: >-
  Between the look and the insert, another request can do the same. The unique index refuses the second insert
  whatever the timing, and the code then finds the winner.
```

```question
id: hash-after-validation
prompt: The first copy says "urgency":"urgent" and the retry says "urgency":"URGENT". What does the service answer the retry?
options:
  - 422, because the report is different
  - 201 Created with the same job, because the fingerprint is taken after validation tidies the report
  - A second job
answer: 201 Created with the same job, because the fingerprint is taken after validation tidies the report
explanation: >-
  The report means the same thing in both copies. Hashing the validated model, not the raw body, says so.
```

```question
id: reused-key
prompt: A key comes back with a report for room 215, when it first came with room 214. What does the service do?
options:
  - Makes a second job
  - Answers 422 Unprocessable Content, because the key belongs to another report
  - Changes the first job to room 215
answer: Answers 422 Unprocessable Content, because the key belongs to another report
explanation: >-
  It is a bug in the caller. Doing anything else would either hide the second leak or change the first job.
```

```question
id: integrity-other
prompt: In your own words, why does record_report raise the IntegrityError again when no job has the key?
answer: >-
  Then the insert broke some other rule, such as a CHECK rule on the urgency, not the unique index. Answering as if
  it were a repeat would hide a real bug and give the caller a job that does not exist.
explanation: >-
  Catch an error only for the case you mean, and let every other case out.
```

## Hands-on

Read `migrations/versions/0002_idempotency_keys.py` and `test_main.py` first. Then, in `main.py`:

1. Implement `report_hash`.
2. Implement `record_report`: no key, a new job with `add_jobs`; with a key, insert first and look second.
3. Implement `report_a_problem`, which reads the optional `Idempotency-Key` header and answers each case above.

Press **Run tests**. Then, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/63    # this step's folder: 63 is step 6.4
python main.py                               # one report sent twice with one key: one job in the queue
alembic upgrade head                         # brings a maintenance.db from step 6.3 to revision 0002
```

**Experiment:** write `record_report` look-first, with no `try`, and run the tests a few times. The five copies at once fail, with a 500 Internal Server Error from the unique index.

## Recap and next

A report is now safe to repeat: the key and a fingerprint of the report are kept with the job, the database's unique index decides between copies that race, a repeat gets the same job and a reused key is refused. **Next:** step 6.5 gives a job its life after the report, and decides who may move it.
