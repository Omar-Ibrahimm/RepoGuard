# Tests

The test suite checks the reviewer **without any credentials and without network access**: no Gemini key, no GitHub token, no real pull request.

## Files

| File | Tests | What it covers |
|---|---|---|
| `test_agent.py` | 41 | The LangGraph flow (investigate -> tools -> finalize -> publish), the 6-round tool limit, review formatting, Gemini retry/fallback logic, configuration validation, the MCP server connection settings, posting the review (endpoint, payload, headers, error messages), exit codes, secret masking, and that no dry-run/offline code remains |
| `test_mcp_server.py` | 48 | The three MCP tools: `read_repo_file` (line slicing, limits, path traversal, symlink escape, secrets and `.git` blocking, binary files, bad input), `search_symbol_references` (literal matching, no shell injection, limits, no-git folders), `get_pr_diff` (endpoint, headers, truncation, HTTP and network errors, invalid configuration) and one **real MCP session over stdio** that lists the tools |
| `test_action_config.py` | 22 | `action.yml` (composite action, inputs, `github.action_path` usage, environment mapping), the demo workflow (triggers, least-privilege permissions, action reference, inputs match `action.yml`, secrets, checkout, fork/draft guard, no hosted service), runtime dependencies, `.gitignore`, and a scan for leaked credentials |

Supporting files: `fixtures/sample_repo/` (a two-file Python project that `test_mcp_server.py` copies into a temporary git repository) and `../pytest.ini` (`testpaths = tests`, `pythonpath = src`, which lets tests do `import agent`).

## Setup and commands

Python 3.11 or newer and `git` are required (the MCP tests create small temporary git repositories).

```bash
# from the repository root
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt

python -m pytest                      # everything
python -m pytest -v                   # one line per test
python -m pytest tests/test_agent.py
python -m pytest tests/test_mcp_server.py
python -m pytest tests/test_action_config.py
python -m pytest -k "fallback"        # tests whose name contains "fallback"
python -m pytest tests/test_agent.py::test_tool_rounds_are_capped_at_six   # one test
python -m pytest -x --tb=short        # stop at the first failure, short tracebacks
```

Expected result: `111 passed`. (One symlink test is skipped automatically on systems that do not allow creating symlinks.)

## How external services are mocked

| Service | Replaced by |
|---|---|
| Gemini | `ScriptedModel` (an async function returning pre-written `AIMessage`s and recording what it received), `FakeLLM` and `FlakyLLM` (raise chosen errors such as `503`), so retry and fallback logic runs for real |
| GitHub REST API | `httpx.MockTransport`: the real `httpx` client code runs, but requests go to a Python function that returns a canned `httpx.Response` and records the request for assertions |
| MCP tools in the graph tests | Three `@tool` functions with the same names as the real tools |
| Real MCP protocol | Not mocked: one test starts `src/mcp_server.py` as a subprocess and talks to it over stdio |
| Environment variables | `monkeypatch.setenv/delenv`; fake values such as `ghs_FAKE_TOKEN_FOR_TESTS_ONLY` |

## Reading failures

- **`AssertionError` in `test_agent.py::test_config_*`** - the environment variables in `load_config()` or their error messages changed. If you added a variable, update the `base_env` fixture.
- **`test_action_config.py` failures** - `action.yml` and the demo workflow have drifted apart (an input was renamed, a permission added, a path changed). The assertion message names the mismatch; fix the file, not the test, unless the design really changed.
- **`test_no_real_credentials_anywhere_in_the_project`** - a string that looks like a real key or token is committed. Remove it and rotate the credential.
- **`git` not found / `CalledProcessError` in `test_mcp_server.py`** - install Git and make sure it is on `PATH`.
- **`ModuleNotFoundError: agent`** - run `pytest` from the repository root so `pytest.ini` is found.
- **Import errors for `langgraph`, `mcp`, ...** - install `requirements-dev.txt` into the active virtual environment.

## Adding a test

- Reviewer behavior -> `test_agent.py`. Build a `ScriptedModel`, call `run_graph(investigator, finalizer)` and assert on the returned state and the `published` list.
- A tool or path rule -> `test_mcp_server.py`. Use the `repo` fixture (a temporary git repository), call the tool function directly and assert on the returned text. For GitHub calls use `use_mock_github(monkeypatch, handler)` together with `pr_env`.
- Action or workflow rule -> `test_action_config.py`; load the YAML with `load_yaml()` and assert on the parsed structure.
- Keep each test small, name it after the behavior, and never use real credentials or the network.
