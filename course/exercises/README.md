Most of an AI engineer's work is ordinary software: reading a customer's data, checking it, calling other systems, handling failures, testing and serving an API. Code that makes a model answer once often breaks on the first bad input, slow service or second user. This course teaches that software as engineering, in Python, before any AI is added, on a synthetic hotel group, offline and at no cost.

**The goal.** Write Python the way production AI teams do: an installable project, typed and checked code, validated data, real tests, calls to other systems with timeouts, limits and retries, and a small API service that a customer's team can take over.

**The main terms.**

| Term | The question it answers |
|---|---|
| Type hint | What kind of value does this name hold, and does the code agree? |
| Lint | Does the code contain a known mistake or an untidy pattern? |
| Validation | Is the data that arrived the right shape, with the right values? |
| Test, fixture and fake | Does the code do what we decided, without needing the real outside service? |
| Async, rate limit and retry with back-off | How do we wait for many slow calls at once, never overload a system, and try again safely after a failure? |
| API service | How do other programs call our code over HTTP? |

**Where this course fits.** It is course 1 of the forward deployed AI engineer track: engineers who build AI systems inside a customer's organisation and stay until the customer's team runs them.

1. **This course:** the engineering under every AI system.
2. [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models).
3. [MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents).
4. [Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval).
5. [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals).
6. [Data pipelines for AI](https://github.com/IcodeNet/icode-course-fde-data).
7. [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship).
8. [The field engagement capstone](https://github.com/IcodeNet/icode-course-fde-capstone).

Later on the path, [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) builds agents that use tools.

**What is ready:** the whole course, Modules 0 to 6, from the opening to the capstone: the acme-hotels maintenance log ([icode-hotel-ops-log](https://github.com/IcodeNet/icode-hotel-ops-log)), a FastAPI service on its own SQLite database, with migrations, set statuses, permissions, no lost updates, an audit trail, a daily summary, a CI workflow and a handover note.

**Before you start:** you need basic Python, and Python 3.12 or later from [python.org](https://www.python.org/downloads/) (`python3 --version` checks it). `npm run setup` installs pytest, uv, ruff, mypy and the libraries the lessons use into the course's own environment, and `npm run doctor` checks them. Step 0.1, **Start here**, explains everything in full.

**Not sure what is set up?** Run `npm run help` in the `course` folder. It shows what is done, explains each step and gives the next command. It changes nothing.

**New to Icode Workshop?** Watch the [short video](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-90s.mp4) (1 minute 24 seconds).
