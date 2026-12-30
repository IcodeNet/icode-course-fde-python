# Property-based tests with Hypothesis

## Concept

Steps 3.1 and 3.2 test the cases you thought of. The cases that break code in production are usually the ones nobody thought of, and a table of examples cannot hold those, because you write every row yourself. Module 2's report model has such a case. Its rule for the issue, `min_length=3`, was written to mean "a few words that a person can read", and its tests try `"x"`, which is too short, and long text. Neither tries three characters that no one can see.

A **property** is a rule that must hold for every input of some kind, such as "an issue that no one can see is refused, whatever it is" or "any request gets a job or a list of problems, never a crash". A **property-based test** states the rule once, and a library generates the inputs: hundreds of them, including empty text, very long text, control characters and letters from every alphabet. [Hypothesis](https://hypothesis.readthedocs.io/en/latest/) is that library for Python. Run against step 2.2's model, the first property above fails at once:

```text
E       Failed: DID NOT RAISE ValidationError
E       Failing test case: test_an_issue_that_no_one_can_see_is_refused(
E           issue='\x7f\x7f\x7f',
E       )
```

`'\x7f'` is DELETE, a control character that shows as nothing. Three of them are three characters, so `min_length=3` accepts them, and the duty manager gets a job whose issue is blank. This step adds the rule the model meant, at least 3 characters that a person can see, and writes the properties that check it.

## Theory

**A test with `@given`.** `@given(st.text())` above a test makes Hypothesis call it many times, each time with a new value from the **strategy** `st.text()`, a description of the inputs to try. By default it tries 100 inputs per test. The test itself is ordinary: it calls the code and asserts the rule. The [Hypothesis quick start](https://hypothesis.readthedocs.io/en/latest/quickstart.html) shows the whole pattern.

**Strategies.** They come from `hypothesis.strategies`, imported as `st`, and they combine:

- `st.text()` is any text, and `st.text(st.characters(categories=["L", "N"]), min_size=3, max_size=200)` is 3 to 200 characters from the categories you name;
- `st.sampled_from(["room", "issue"])` picks one of a list, `st.integers()`, `st.booleans()` and `st.none()` are what they say;
- `st.lists(...)` and `st.dictionaries(keys, values)` build containers from other strategies, and `st.recursive(...)` nests them, as JSON nests lists and objects;
- `a | b` draws from either strategy.

The [strategies reference](https://hypothesis.readthedocs.io/en/latest/reference/strategies.html) lists them all.

**Unicode categories.** Every character has a general category of two letters, which `unicodedata.category` returns: `"Ll"` for a lower-case letter such as `a` or `β`, `"Nd"` for a digit, `"Zs"` for a space, `"Cc"` for a control character such as DELETE, `"Cf"` for a format character such as the zero-width space. The first letter is the group: L letters, N numbers, Z separators, C other. `visible_characters` counts the characters whose group is not C or Z, so `"0 0"` has 2 and `"βρύση"` (Greek for "tap") has 5. The [Python documentation of `unicodedata`](https://docs.python.org/3/library/unicodedata.html) links the table of categories.

**Shrinking.** When an input breaks the rule, Hypothesis does not stop there. It tries simpler and simpler versions of it, shorter text and smaller characters, and reports the simplest one that still fails, as `Failing test case:` above. A failure found in a random 80-character string comes back as three characters you can read and reason about.

**It remembers.** Hypothesis keeps every failing input in a folder named `.hypothesis` next to the tests, and tries those first on the next run, so a bug it found once is checked every time until it is fixed. The course's `.gitignore` leaves the folder out of git. Each run otherwise tries new random inputs; `--hypothesis-seed=0` makes a run try the same inputs every time, which is how the step checks your tests against the planted bugs.

**Choose properties that need no second answer.** A property that works out the expected result the same way the code does tests nothing: both are wrong together. Each property in this step states a fact you know without the code: text made of invisible characters is refused, text of letters and digits is accepted as sent, and no body crashes the service. The third one is the example from step 0.1, "any report at all is either a job or set aside, never a crash", now as a test.

**Examples and properties together.** Properties do not replace the examples of step 3.1. An example pins one known case and documents it, such as `"0 0"` refused. A property searches for the cases nobody listed. `test_main.py` uses both.

## Check questions

```question
id: what-is-a-property
prompt: Which of these is a property of the report model?
options:
  - The report for room 214 with a leaking tap is accepted
  - For any text made only of control, format and space characters, the report is refused
  - The model has four fields
answer: For any text made only of control, format and space characters, the report is refused
explanation: >-
  A property is a rule for every input of a kind, and Hypothesis generates the inputs. The first option is one
  example, and the third is a fact about the code, not about its behaviour.
```

```question
id: shrinking
prompt: Hypothesis finds a failing issue of 80 random characters. What does it report?
options:
  - The 80 characters, exactly as it found them
  - The simplest version it can find that still fails, after shrinking it
  - Only that the test failed, with no input
answer: The simplest version it can find that still fails, after shrinking it
explanation: >-
  Hypothesis shrinks a failing input towards the shortest, simplest one that still breaks the rule, such as
  '\x7f\x7f\x7f', so you can see why it fails.
```

```question
id: min-length-counts
prompt: Why does min_length=3 accept an issue of three DELETE characters?
options:
  - Because Pydantic strips them first
  - Because min_length counts characters, and a control character is a character, although no one can see it
  - Because DELETE is a letter
answer: Because min_length counts characters, and a control character is a character, although no one can see it
explanation: >-
  The rule says how long the text is, not what a person can read. str_strip_whitespace removes spaces and line
  breaks at the ends, not other control characters, so a rule that counts visible characters is needed as well.
```

```question
id: no-oracle
prompt: In your own words, why does the first property not call visible_characters to decide what to expect?
answer: >-
  If the test worked out the answer with the same function, a bug in that function would be in the expected answer
  too, and the test would still pass. The property uses a fact known without the code: text made only of invisible
  characters must be refused, whatever visible_characters says.
explanation: >-
  The planted bugs are in visible_characters, so a property that trusts it cannot catch them.
```

## Hands-on

Read `test_main.py` first: examples of `visible_characters` and of the new rule, then the checks of your own tests and the four bugs. Then:

1. In `main.py`, implement `visible_characters(text)` as its docstring says. The validator `issue_can_be_read` already calls it.
2. In `test_properties.py`, `readable` is any text for now. Leave it as it is at first, write test 2 below, and see the input that Hypothesis reports: any text is not always a readable issue. Then narrow `readable` to 3 to 200 letters and digits, as the comment above it says.
3. Write the three properties that the comments describe.

Press **Run tests**. A message such as `your tests pass with this bug planted: ...` names a bug that your properties miss. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/34    # this step's folder: 34 is step 3.3
python -m pytest test_properties.py --hypothesis-show-statistics
python main.py
```

The statistics say how many inputs each property tried and how long they took. `python main.py` sends tonight's four requests: the three DELETE characters and `"0 0"` are refused, and the Greek issue is accepted. **Experiment:** in `main.py`, make `visible_characters` return `len(text)`, run the tests, and read the input Hypothesis reports. Put it back.

## Recap and next

Your properties state rules for whole kinds of input, Hypothesis generates and shrinks the inputs, and they found an issue that Module 2's rule let through. **Next:** step 3.4 asks how much of the code all these tests run, and what that number does not tell you.
