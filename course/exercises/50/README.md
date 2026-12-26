# A FastAPI service: a report in, a job out

## Concept

Module 4 leaves the maintenance code ready to call other systems, and nothing yet can call it. The tablet app that staff use, the front desk's system and the duty manager's screen are other programs, on other computers. Today the code is a set of Python functions, and a function can only be called by Python code in the same program.

An **API service** (API stands for application programming interface) is a program that other programs call over **HTTP**, the language of the web. A caller sends a **request**: a method, such as `POST` to send something or `GET` to read it, a path such as `/reports`, and often a body of JSON. The service sends back a **response**: a status code, such as **201 Created**, and usually a body of JSON. Any language on any computer can do this, so the service becomes the one place where reports turn into jobs.

[FastAPI](https://fastapi.tiangolo.com/) builds such a service from ordinary Python functions and the Pydantic models from Module 2. This step serves two **endpoints** (one method on one path each): one that turns a report into a job, and one that reads a job back.

## Theory

**An endpoint is a function with a decorator.** The decorator says which method and path call the function:

```python
@app.post("/reports", status_code=status.HTTP_201_CREATED, response_model=Job)
async def report_a_problem(report: Report, response: Response) -> Job:
    job = jobs.add(report)
    response.headers["Location"] = f"/jobs/{job.id}"
    return job
```

FastAPI reads the function's parameters to decide where each value comes from. A parameter whose type is a Pydantic model, such as `report: Report`, is the request's JSON body. A parameter named in the path, such as `job_id` in `/jobs/{job_id}`, comes from the path. A parameter of type `Response` is the response that FastAPI sends, so the function can add a header to it. The function is `async def`, as in step 4.2, so the service can wait for many requests at once ([FastAPI: first steps](https://fastapi.tiangolo.com/tutorial/first-steps/)).

**Validation comes for free, from Module 2's model.** Before the function runs, FastAPI validates the body with `Report`: the room pattern, the room list, the urgency in any capitals. A body that fails gets **422 Unprocessable Content** (the request is well-formed, and its content is not acceptable), and the function never runs. Look at that answer when you run `python main.py`: FastAPI's own 422 repeats what the caller sent, in an `input` field, even though `Report` sets `hide_input_in_errors`. Step 2.2 forbids that, and step 5.3 replaces it with the safe answer from Module 2.

**The status code says what happened.** A new job is **201 Created**, not 200 OK: the request made something new ([RFC 9110, section 15.3.2](https://www.rfc-editor.org/rfc/rfc9110#section-15.3.2)). A 201 answer usually carries a `Location` header with the address of what was made, here `/jobs/job-0001`, so the caller can read it back. A job that does not exist is **404 Not Found**. Raising `HTTPException(status_code=404, detail=...)` stops the function, and FastAPI answers `{"detail": ...}`. The detail never repeats the id that was asked for: an answer that echoes the caller's input is how a service ends up showing a caller something it should not, as step 2.2 explains. FastAPI also answers **405 Method Not Allowed** for a path that exists with another method, such as `GET /reports`.

**The path is validated too.** `job_id: Annotated[str, Path(pattern=JOB_ID)]` gives the path parameter the same kind of rule as a field: an id that is not `job-` and a number of four digits or more, written the way the store writes it (`job-0001`, `job-10000`, never `job-00001`), is 422 before the function runs. The store and the rule must agree, or the store would make a job that nobody can read back; one of the tests checks job 10,000. `Annotated` attaches the rule to the type, so mypy still sees a `str`.

**The response model is a promise.** `response_model=Job` makes FastAPI check what the function returns against `Job`, and send only `Job`'s fields. A field added to the store by mistake never reaches the caller.

**OpenAPI: the service describes itself.** From the endpoints and their models, FastAPI writes an **OpenAPI description**, a machine-readable list of the service's endpoints, what each accepts and what each answers, at `/openapi.json`. The field rules are in it: the room pattern, the urgency's three values, and `additionalProperties: false` from `extra="forbid"`. At `/docs`, a page built from it lets a person try each endpoint in the browser. The other team builds its client from this description instead of from a message that goes out of date ([OpenAPI](https://spec.openapis.org/oas/latest.html)). A status code that the function raises, such as 404, is not in the description unless the decorator lists it: `responses={404: {"description": "No job has this id"}}`.

**One app per call to `create_app`.** The service is made by a function, an **app factory**, rather than a module-level `app = FastAPI()`. Each test makes a new service with an empty store, so no test sees another test's jobs, and the store can be passed in to look at afterwards. `uvicorn`, the program that serves the app to the network, calls the factory itself with `--factory`.

**The store is in memory.** `JobStore` keeps the jobs in a dictionary, so they are gone when the service stops, and two copies of the service each have their own. That is enough to learn the endpoints. The capstone, Module 6 (planned), keeps them in a database.

## Check questions

```question
id: status-for-new-job
prompt: A good report becomes a new job. Which status code does the service answer?
options:
  - 200 OK
  - 201 Created, with a Location header giving the job's address
  - 202 Accepted
answer: 201 Created, with a Location header giving the job's address
explanation: >-
  The request made something new, and 201 Created says so. The Location header tells the caller where to read it
  back. 202 Accepted means the work will be done later, which is not the case here.
```

```question
id: body-from-model
prompt: How does FastAPI know that report in report_a_problem(report, response) is the request's JSON body?
options:
  - From its name
  - From its type, a Pydantic model, which FastAPI reads as the body and validates
  - From a comment in the docstring
answer: From its type, a Pydantic model, which FastAPI reads as the body and validates
explanation: >-
  FastAPI looks at each parameter's type hint. A Pydantic model is the body, a name in the path is a path parameter,
  and Response is the response being sent.
```

```question
id: fastapi-422-input
prompt: FastAPI answers a bad report with 422 Unprocessable Content. What is wrong with its answer, for this service?
options:
  - Nothing, it is the standard answer
  - It repeats what the caller sent, in an input field, which step 2.2 forbids
  - It uses the wrong status code
answer: It repeats what the caller sent, in an input field, which step 2.2 forbids
explanation: >-
  The status is right. The body repeats the input, even with hide_input_in_errors on the model, so a report's text
  could end up in another system's logs. Step 5.3 replaces it with the safe answer.
```

```question
id: why-factory
prompt: In your own words, why does the service come from create_app() rather than a single app made when main.py is imported?
answer: >-
  Each call makes a new service with its own empty store, so every test starts from nothing and no test sees another
  test's jobs. A test can also pass in the store and look at it afterwards.
explanation: >-
  State shared between tests makes them depend on their order. A factory gives each test its own.
```

## Hands-on

Read `test_main.py` first. Then implement `create_app(store)` in `main.py`, as its docstring says: the app, and inside it the two endpoints. `Report`, `Job` and `JobStore` are written for you.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/50    # this step's folder: 50 is step 5.1
python main.py                               # four requests, in memory; look at the 422 answer
mypy main.py
uvicorn main:create_app --factory            # serves it at http://127.0.0.1:8000; Ctrl+C stops it
```

While `uvicorn` runs, open http://127.0.0.1:8000/docs in a browser, choose **POST /reports**, then **Try it out**, and send a report. `127.0.0.1` is your own computer, so nothing leaves it.

**Experiment:** take `status_code=status.HTTP_201_CREATED` out of the decorator and run the tests. Which ones fail, and what does the OpenAPI description say then?

## Recap and next

The maintenance code is now a service: a report in, a job out, validated by Module 2's model and described by its own OpenAPI document. Anyone who can reach it can use it, though, and it cannot yet call the rota system. **Next:** step 5.2 gives the endpoints what they need, the settings, the store and the rota client, as FastAPI dependencies, and refuses a caller without the service's API key.
