# Statuses and permissions: a job's life, and who may move it

## Concept

Step 6.4 makes every report one job, and there the job stays: `reported`, for ever. The hotel needs the rest of its life. The duty manager gives the leak to Robin, Robin starts work, Robin finishes, and the job leaves the queue. Two things can go wrong. A job can make a move that makes no sense, such as straight from reported to done with nobody sent, or back from done. And anyone with the service's one key can do anything, so any member of staff can assign engineers, which is the duty manager's call.

This step gives a job **set statuses** with a list of the moves between them, refuses every other move, and gives staff and the duty manager a key each, so the service knows who may make which move.

## Theory

**Statuses and moves, written down once.** A job's life is a small **state machine**: a set of states, and the moves allowed between them. `MOVES` lists every allowed move, with the roles that may make it:

| From | To | Who |
|---|---|---|
| reported | assigned | the duty manager |
| assigned | assigned | the duty manager (another engineer) |
| assigned | reported | the duty manager (back to the queue) |
| assigned | in_progress | anyone |
| in_progress | done | anyone |

Every pair not in the table is refused, for everybody. Keeping the rules in one table, rather than in `if` statements spread through the code, means one place to read them, one place to change them, and a test that checks the table itself. The database keeps a CHECK rule on the status (step 6.1), so even a bug cannot store a fifth status.

**Two refusals, two status codes.** `check_move` answers two questions in order ([RFC 9110: status codes](https://www.rfc-editor.org/rfc/rfc9110#section-15.5)):

1. **Does the move exist at all?** If not, `WrongMove`, which the endpoint answers with **409 Conflict**: the request is understood, and the job's current state does not allow it. The words name the two statuses, "a job that is reported cannot become done", which are the service's own values, never the caller's input.
2. **May this role make it?** If not, `NotAllowed`, answered with **403 Forbidden**: "only the duty manager can make this move". 403 differs from step 5.2's **401 Unauthorized**: 401 means "who are you?", a missing or wrong key; 403 means "I know who you are, and you may not".

Asking the first question first is safe here because a job's status is not a secret: both roles can read it.

**A key for each role.** The settings hold two keys, `ACME_STAFF_API_KEY` and `ACME_MANAGER_API_KEY`, each of at least 16 characters, and they must differ: with one key for both, every member of staff could act as the duty manager. `caller_role` replaces Module 5's key check. It compares the key sent with **both** keys, as bytes with `secrets.compare_digest` (step 5.2), every time, and only then decides. Stopping at the first match would make one role's requests a little quicker than the other's, and a measured difference tells an attacker which key they hold. A missing key is compared as empty bytes, which never match. The router names `caller_role` as its dependency, so every endpoint needs one of the two keys; an endpoint that needs the role names it again, and FastAPI runs it once per request, as a repository test checks.

A key says which **role** a caller has, not which person. Anyone with the staff key can finish any job; signing in each person is a step for production, which the handover of step 6.8 lists.

**The move, in one transaction.** `move_job` reads the job, checks the move, and changes the status inside `async with session.begin():`. A refused move raises inside the block, which rolls back, so the job is left as it was. Assigning sets `assigned_to`, the engineer's name, added by migration `0003`; going back to `reported` clears it; starting and finishing keep it.

**The body of a move.** `PATCH /jobs/{job_id}` takes `{"status": "assigned", "engineer": "Robin Example"}`. PATCH is HTTP's method for changing part of something that exists. The `Move` model refuses unknown fields, and its validator says that an engineer is needed to assign a job, and only then: an engineer's name with `"done"` is as much a mistake as none with `"assigned"`. The log line `job_moved` gives the job, its new status and the caller's role, never the engineer's name, which is personal data (step 5.5).

## Check questions

```question
id: 403-or-401
prompt: A member of staff sends the right staff key and tries to assign a job. What does the service answer?
options:
  - 401 Unauthorized
  - 403 Forbidden
  - 409 Conflict
answer: 403 Forbidden
explanation: >-
  The key is valid, so the service knows the caller is staff. The move exists, and staff may not make it: that is
  what 403 means.
```

```question
id: 409-wrong-move
prompt: The duty manager tries to move a reported job straight to done. What does the service answer?
options:
  - 403 Forbidden, because only staff finish jobs
  - 409 Conflict, because no move from reported to done exists, for anybody
  - 200 OK
answer: 409 Conflict, because no move from reported to done exists, for anybody
explanation: >-
  The job's state does not allow the move. Nobody may make it, so the role does not matter.
```

```question
id: compare-both-keys
prompt: Why does caller_role compare the key with both keys every time?
options:
  - To find keys that are used twice
  - So the time a request takes does not depend on which key matched, and tells an attacker nothing
  - secrets.compare_digest needs two calls to work
answer: So the time a request takes does not depend on which key matched, and tells an attacker nothing
explanation: >-
  secrets.compare_digest hides how much of one key matched. Stopping after the first comparison would show which
  of the two keys did.
```

```question
id: moves-table
prompt: In your own words, why are the moves a table, MOVES, rather than if statements in move_job?
answer: >-
  The rules of a job's life are in one place, where anyone can read them, change them and test them as a whole. A
  move that is not in the table is refused by default, so a new status cannot be reached by accident.
explanation: >-
  A rule that is data can be checked by one test. Rules spread through if statements are checked only where someone
  remembered to.
```

## Hands-on

Read `MOVES`, `Move` and `test_main.py` first. Then, in `main.py`:

1. Implement `caller_role`.
2. Implement `check_move`, from `MOVES`.
3. Implement `move_job` and the endpoint `change_status`.

Press **Run tests**. Then, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/64    # this step's folder: 64 is step 6.5
python main.py                               # staff try to assign (403), the manager does, then a wrong move (409)
alembic upgrade head                         # brings maintenance.db to revision 0003
```

To serve it, set `ACME_STAFF_API_KEY`, `ACME_MANAGER_API_KEY` and `ACME_ROTA_API_KEY`, then run `uvicorn main:create_app --factory --no-access-log` as in step 6.3. On the `/docs` page, **Authorize** with the manager's key and try a move.

## Recap and next

A job now has a life: four statuses, a table of the moves between them, 409 Conflict for a move that does not exist, a key for each role, and 403 Forbidden for a move a role may not make. **Next:** step 6.6 stops two managers who move the same job at once from overwriting each other, and records every change.
