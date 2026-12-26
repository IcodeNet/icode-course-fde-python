"""The tenacity behaviour that step 4.4 describes, checked with the real library and a fake sleep."""

import asyncio

from tenacity import AsyncRetrying, RetryError, retry_if_exception_type, stop_after_attempt


class Busy(Exception):
    pass


def run(**options):
    sleeps, seen = [], []

    async def sleep(seconds):
        sleeps.append(seconds)

    async def attempts():
        async for attempt in AsyncRetrying(sleep=sleep, **options):
            with attempt:
                raise Busy()

    try:
        asyncio.run(attempts())
    except Exception as error:  # the test looks at which error comes out
        seen.append(error)
    return sleeps, seen[0]


def test_the_stop_function_sees_the_next_wait_already_worked_out():
    asked = []

    def stop(state):
        asked.append((state.attempt_number, state.upcoming_sleep))
        return state.attempt_number >= 3

    sleeps, _ = run(retry=retry_if_exception_type(Busy), wait=lambda state: state.attempt_number * 1.5, stop=stop)
    assert asked == [(1, 1.5), (2, 3.0), (3, 4.5)]
    assert sleeps == [1.5, 3.0]


def test_reraise_gives_the_last_error_itself_and_without_it_a_retry_error():
    options = {"retry": retry_if_exception_type(Busy), "wait": lambda state: 0, "stop": stop_after_attempt(2)}
    assert isinstance(run(reraise=True, **options)[1], Busy)
    assert isinstance(run(**options)[1], RetryError)


def test_an_error_that_is_not_retried_is_raised_at_once():
    sleeps, error = run(retry=retry_if_exception_type(KeyError), stop=stop_after_attempt(5), reraise=True)
    assert isinstance(error, Busy)
    assert sleeps == []
