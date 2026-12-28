# The daily summary in the hotel's time zone

## Concept

Step 6.6 keeps every job and every change, each with its time. What the morning duty manager wants at 06:00 is not a list of rows but one answer: what did the last hotel day bring, what was finished, and what is still open? That is the **daily summary**, and it is harder than it looks for one reason: time.

Every time in the database is in UTC (step 6.1), and the hotel lives in UK time, which is UTC in winter and an hour ahead in summer. A hotel day does not start at midnight either. The early shift starts at 06:00 and the night shift runs from 22:00 to 06:00 (step 3.4), so a leak reported at 02:00 belongs to the night shift's day, the evening before. And twice a year the clocks change in the night, so one hotel day has 23 hours and another 25. This step builds the summary so that all three come out right.

## Theory

**Store in UTC, show in the hotel's zone.** A moment is stored once, in UTC, which never jumps; it is shown in the zone of whoever reads it. Python's [zoneinfo](https://docs.python.org/3/library/zoneinfo.html) knows the rules of every zone by its IANA name (from the time zone database that most computers share), clock changes included:

```python
HOTEL = ZoneInfo("Europe/London")
at.astimezone(HOTEL)  # the same moment, as the hotel's clocks show it
```

`zoneinfo` reads the rules from the computer, or, where there are none, as on Windows, from the `tzdata` package, which the course installs. In 2026 the UK's clocks go forward at 01:00 UTC on 29 March and back at 01:00 UTC on 25 October; a repository test checks both against the installed rules.

**A hotel day, from 06:00 to 06:00.** `hotel_day(day)` gives the start and end of the hotel day `day` in UTC:

```python
starts = datetime.combine(day, DAY_STARTS, tzinfo=HOTEL)
ends = datetime.combine(day + timedelta(days=1), DAY_STARTS, tzinfo=HOTEL)
return starts.astimezone(UTC), ends.astimezone(UTC)
```

Both ends are 06:00 on the hotel's clock, turned into UTC. The tempting shortcut is `starts + timedelta(hours=24)` in UTC, and it is wrong twice a year. The hotel day of 28 March 2026 starts at 06:00 GMT (06:00 UTC) and ends at 06:00 BST on 29 March (05:00 UTC): 23 hours. With the shortcut it would end at 06:00 UTC, and a report at 06:30 BST on the 29th would land on the 28th. The day of 24 October has 25 hours. The summary gives each day's `hours`, so the duty manager sees why a day looks short.

**One clock reading, two moments.** When the clocks go back, 01:00 to 02:00 happens twice: 01:30 on 25 October 2026 is 00:30 UTC the first time and 01:30 UTC the second. A time stored as the hotel's clock reading could not tell the two apart; in UTC they are an hour apart. That is the whole reason to store UTC. `in_hotel_time` shows them as `01:30+01:00` and `01:30+00:00`, so the offset says which one. Pydantic writes an offset of zero as `Z`, so a winter time shows as `2026-12-28T03:12:00Z`: the same clock reading as GMT.

**What the summary holds.** `daily_summary(session, day)` queries in UTC and shows every time in the hotel's zone:

- `reported`: the jobs reported from the day's start (included) to its end (left out), oldest first;
- `done`: the jobs finished in the same window, from the `done` events of the audit trail (step 6.6);
- `still_open`: the jobs reported before the day's end and not finished before it, in the duty manager's order (step 3.1). A job finished the next morning is still open in the earlier day's summary, which is what that day's duty manager saw.

A job finished before migration `0004` has status `done` and no `done` event, because the audit trail starts with that migration. When it finished is not known, so the summary leaves it out of both `done` and `still_open`, rather than show it as open for ever. A test builds such a job in a database at revision `0003`, then upgrades it.

The comparisons in SQL are in UTC: the `UTCDateTime` type of step 6.1 turns the aware UTC bounds into the stored form, so `JobRecord.reported_at < ends` compares like with like. The summary reads every job reported before the day's end; that is fine for a few thousand jobs, and the handover lists it as a limit.

`GET /summary/{day}` takes a date such as `2026-12-28`, for staff and the duty manager alike; anything else is 422 Unprocessable Content.

## Check questions

```question
id: why-utc
prompt: Why are the times stored in UTC rather than in the hotel's own time?
options:
  - UTC is shorter to write
  - UTC never jumps, so every moment has one value; the hotel's clocks repeat an hour in October and skip one in March
  - SQLite can store only UTC
answer: UTC never jumps, so every moment has one value; the hotel's clocks repeat an hour in October and skip one in March
explanation: >-
  01:30 on 25 October 2026 happens twice in London. Stored in UTC, the two are an hour apart; stored as the clock
  reading, they are the same.
```

```question
id: plus-24-hours
prompt: The hotel day of 28 March 2026 starts at 06:00 UTC. Why is its end not 06:00 UTC on 29 March?
options:
  - Because the day ends at midnight
  - Because the clocks go forward that night, so 06:00 on the hotel's clock is 05:00 UTC, and the day has 23 hours
  - Because UTC changes in March
answer: Because the clocks go forward that night, so 06:00 on the hotel's clock is 05:00 UTC, and the day has 23 hours
explanation: >-
  Work out each end on the hotel's clock and turn it into UTC. Adding 24 hours assumes every day is the same length,
  which in London two days a year are not.
```

```question
id: night-report
prompt: A leak is reported at 02:00 on 29 December. Which hotel day's summary lists it?
options:
  - 29 December, because that is the date
  - 28 December, because the night shift's day runs from 06:00 on the 28th to 06:00 on the 29th
  - Neither; night reports are left out
answer: 28 December, because the night shift's day runs from 06:00 on the 28th to 06:00 on the 29th
explanation: >-
  A hotel day follows the shifts. The duty manager who hands over at 06:00 on the 29th is the one who knows about it.
```

```question
id: still-open-meaning
prompt: In your own words, why is a job finished at 07:00 on 29 December still open in the summary of 28 December?
answer: >-
  The summary of a day describes that day, which ended at 06:00 on the 29th, and at that moment the job was not
  finished. Using the job's status now would rewrite what the night shift handed over.
explanation: >-
  The audit trail says when each job was finished, so a summary can be worked out for any day, and it gives the same
  answer whenever it is asked.
```

## Hands-on

Read `test_main.py` first: its `Hotel` helper sets the time before each call. Then, in `main.py`:

1. Implement `hotel_day` and `in_hotel_time`.
2. Implement `daily_summary`, then the endpoint `summary`.

Press **Run tests**. Then, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/66    # this step's folder: 66 is step 6.7
python main.py                               # the summary of 28 March 2026: 23 hours
python -c "from main import hotel_day; from datetime import date; print(hotel_day(date(2026, 10, 24)))"
```

**Experiment:** change `hotel_day` to add 24 hours to the start in UTC, and run the tests: four of them fail, each on a day the clocks change.

## Recap and next

The summary answers the morning's question for any hotel day: times stored in UTC and shown in UK time, a day from 06:00 to 06:00 that knows when it has 23 or 25 hours, and what was reported, finished and left open, worked out from the audit trail. **Next:** step 6.8 hands the service over to the customer's team.
