# Safe to repeat: a POST retried with an idempotency key

## Concept

Step 4.4 retries a GET, which only reads: asking twice who is on shift does no harm. Some calls change data. When water comes through the ceiling of room 214 at three in the morning, the maintenance service asks the rota system to **call out** an engineer: `POST /call-outs`, and the rota system phones the engineer on call. Suppose the rota system makes the call-out, and its answer is lost on the way back. Our side sees a read timeout. Retry, and a second engineer is woken for the same leak. Do not retry, and the duty manager is told that nobody is coming when somebody is.

An **idempotency key** removes the dilemma. It is a unique id that the client makes once for each thing it wants done, such as this call-out, and sends with every attempt. The rota system keeps each key with its answer. When an attempt arrives with a key it has seen, it sends back the first answer instead of doing the work again. The POST becomes safe to repeat, and retrying it is safe too.

## Theory

**Which requests are idempotent.** Step 4.1 explains the word: GET, PUT and DELETE have the same effect when sent twice, and POST does not. Whether a failed POST is safe to send again therefore depends on whether it may have arrived:

- **It certainly never arrived:** a connect timeout, a failure to connect, or a pool timeout. Nothing was done, so even a POST with no key is safe to send again.
- **It may have arrived:** a read timeout, a write timeout, a connection closed in the middle of the answer (`httpx.RemoteProtocolError`), or a status such as 503 Service Unavailable or 504 Gateway Timeout from a gateway that may have passed it on. Without a key, a retry may repeat the work, so the call fails with the reason instead.

With a key, every failure that step 4.4 retries is safe to retry.

**The key.** `new_key()` makes a random **UUID** (universally unique identifier, version 4), such as `f68aba57-e8b0-422a-8e5a-f227ea49df54`: 122 random bits, so two keys are never the same in practice ([the uuid module](https://docs.python.org/3/library/uuid.html)). The request carries it in an `Idempotency-Key` header. This header is being standardised: the [IETF draft on the Idempotency-Key header](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/) describes it, and many payment and messaging services use it. The rota system must support keys for any of this to work, and the two teams agree on it, as they agree on the address and the API key.

**Once per call-out, not once per attempt.** The whole design rests on this line being outside the retry loop:

```python
key = make_key()  # once, before the first attempt
async for attempt in retrying:
    with attempt:
        await limit.wait()
        return await call_out_once(client, job, key)  # the same key every time
```

A key made inside the loop is a new key on each attempt, which the rota system has never seen, and the second engineer is called out after all. Each new call-out, for another job, gets a new key.

**What the rota system answers.** The draft names two answers for keys, besides the first answer itself:

- **409 Conflict:** a request with this key is still being handled. The first attempt is still at work, so wait and try again; with a key, it is safe.
- **422 Unprocessable Content:** this key belongs to a different request, with another body. That is a bug in our code, such as a key reused for another job, and is never retried.

**What the service can and cannot promise.** With the key, the rota system calls out at most one engineer for each call-out, however many attempts reach it. Our side may still end with an error, after the last attempt or at the deadline, when the engineer has in fact been called. The error says that we do not know, which is true. The capstone, Module 6 (planned), uses the same idea from the other side: its service accepts an idempotency key, so two staff reporting the same leak make one job.

## Check questions

```question
id: lost-answer
prompt: The rota system makes the call-out, and its answer is lost. What does our side see, and why is a retry without a key a problem?
options:
  - A 404 Not Found, and the retry finds nothing
  - A read timeout; the retry is a new POST, so a second engineer is called out
  - A connect timeout, so the retry is always safe
answer: A read timeout; the retry is a new POST, so a second engineer is called out
explanation: >-
  The request arrived and the work was done; only the answer was lost. Without a key, the rota system cannot tell a
  retry from a new call-out.
```

```question
id: key-once
prompt: Where is the idempotency key made?
options:
  - Inside the retry loop, so each attempt has a fresh key
  - Once, before the first attempt, and sent with every attempt of the same call-out
  - Once when the service starts, and used for every call-out
answer: Once, before the first attempt, and sent with every attempt of the same call-out
explanation: >-
  The rota system recognises a repeat by its key. A fresh key on each attempt looks like a new call-out every time,
  and one key for every call-out makes the rota system answer every job with the first one's answer.
```

```question
id: no-key-connect
prompt: A POST with no idempotency key fails with httpx.ConnectError. May it be sent again?
options:
  - Yes, because the connection never opened, so the request never reached the rota system
  - No, a POST without a key is never sent twice
  - Only if the rota system sends Retry-After
answer: Yes, because the connection never opened, so the request never reached the rota system
explanation: >-
  Repeating a POST is a problem only when the first one may have been handled. A request that never left cannot
  have been.
```

```question
id: what-error-means
prompt: In your own words, what does a RotaError from call_out_engineer tell the duty manager, when the request carried a key?
answer: >-
  That we could not get an answer, not that no engineer was called. The rota system may have made the call-out and
  failed to tell us, so the duty manager checks before calling out by hand. With the key, the rota system has made at
  most one call-out for the job, however many attempts reached it.
explanation: >-
  Retries and keys remove duplicates; they cannot make a lost answer certain. An honest error says what we know.
```

## Hands-on

Read `test_main.py` first: its fake rota system keeps each key with its first answer, and counts the engineers it calls out, so the tests can see a second call-out. Then, in `main.py`:

1. Implement `call_out_once(client, job, key)`, one attempt, as its docstring says. `never_sent(error)` tells you which failures never reached the rota system.
2. Implement `call_out_engineer(...)`: step 4.4's retries around `call_out_once`, with the key made once before the loop, and no key when `make_key` is `None`.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/48    # this step's folder: 48 is step 4.5
python main.py                               # the first answer is lost; the retry has the same key
mypy main.py
```

**Experiment:** in `call_out_engineer`, move `key = make_key() ...` into the `with attempt:` block and run `python main.py`: two keys, and two engineers called out. Run the tests to see which ones catch it, then put it back.

## Recap and next

A call that changes data now carries one idempotency key for all its attempts, so a lost answer is retried without calling out a second engineer, and a POST with no key is retried only when it never left. **Next:** the Module 4 recap.
