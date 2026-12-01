# `src/` - how the reviewer works

Two Python files do all the work. `action.yml` (in the repository root) starts the first one; the first one starts the second.

```text
action.yml ──runs──> python src/agent.py ──stdio (MCP)──> src/mcp_server.py
                           │                                  │ get_pr_diff              -> GitHub API
                           │                                  │ read_repo_file           -> checked-out code
                           │                                  └ search_symbol_references -> git grep
                           ├──HTTPS──> Gemini API (reasoning)
                           └──HTTPS──> GitHub API  POST /pulls/{n}/reviews  (the review)
```

## `agent.py` - the brain and the publisher

Reads the configuration, runs a small LangGraph workflow, and posts the result.

**The workflow** (`build_graph`):

```text
START -> investigator <-> tools (at most 6 rounds) -> finalizer -> publisher -> END
```

1. **investigator** - Gemini with the three MCP tools attached. It is told to call `get_pr_diff` first, find the changed symbols, look up their callers, and read only the relevant lines. When it stops asking for tools it has finished investigating.
2. **tools** - executes the tool calls through the MCP session and counts a "round". After `MAX_TOOL_ROUNDS` (6) the graph moves on, even if Gemini wants more.
3. **finalizer** - a second Gemini call **without tools**. It receives only the collected evidence (wrapped in `<untrusted_evidence>`) and writes the review in the fixed Markdown structure.
4. **publisher** - posts the review to the pull request.

Splitting investigation from writing means the text that appears on the PR can never trigger a tool call, and a prompt injected through the diff cannot reach a tool that publishes anything.

**Important functions**

| Function | Responsibility |
|---|---|
| `load_config()` | Reads and validates environment variables; raises `ConfigError` listing *all* problems at once, never including secret values |
| `make_model_caller()` | Wraps Gemini calls: retries temporary errors (503 and similar) after 15 s and 45 s, then falls back to another free model; model-unavailable errors fall back immediately; other errors are raised |
| `gemini_model_builder()` | Creates the `ChatGoogleGenerativeAI` client (optionally with tools bound) |
| `build_graph()` | Assembles the LangGraph workflow above |
| `build_evidence()` | Turns the conversation into a size-bounded text transcript for the finalizer |
| `ensure_review_format()` | Guarantees the `## RepoGuard Review` heading, handles empty output, and truncates to GitHub's size limit |
| `post_review()` / `make_publisher()` | `POST /repos/{repo}/pulls/{n}/reviews` with `{"event": "COMMENT", "body": ...}`; turns HTTP failures into clear messages |
| `mcp_server_connection()` | Describes how to start `mcp_server.py` over stdio and which environment variables it receives |
| `run_review()` | Starts the MCP server, loads the tools, runs the graph; the server is always shut down afterwards |
| `annotate_error()` | Prints a `::error ...` workflow command so a failure is shown as a red annotation on the Actions run page |
| `main()` | Entry point; exit code `0` success, `1` review failed, `2` configuration problem |

## `mcp_server.py` - three read-only tools

A small [MCP](https://modelcontextprotocol.io) server using the Python SDK's `FastMCP`. It never writes files, never executes repository code and never runs shell commands built from model output.

| Tool | What it does | Safety limits |
|---|---|---|
| `get_pr_diff()` | Downloads the PR's unified diff (`GET /repos/{repo}/pulls/{n}` with `Accept: application/vnd.github.diff`) | Truncated at 60,000 characters with a visible marker |
| `read_repo_file(file_path, start_line, end_line)` | Returns numbered lines of one file | Relative paths only; blocks `..`, absolute paths, symlinks leaving the repo, `.git`, `.env*` files, binary files, files over 2 MB; max 200 lines and 400 characters per line |
| `search_symbol_references(symbol)` | `git grep -F` for a literal name | Literal match (not a regex), single line, max 120 characters, 80 matches / 15,000 characters of output, 15 s timeout, no shell, `GIT_*` variables removed |

Problems are returned as text starting with `ERROR:` so the model can adapt instead of crashing. The helper functions `github_api_url`, `github_headers`, `make_http_client`, `validate_repo_and_pr` and `explain_http_error` are shared with `agent.py` so both files talk to GitHub the same way.

## How configuration and secrets are accessed

Everything is read from environment variables, which `action.yml` sets from the workflow's inputs. Nothing is read from a file.

| Variable | Set by | Read by | Required |
|---|---|---|---|
| `GEMINI_API_KEY` | action input `gemini-api-key` (a secret in the consuming repository) | `agent.py` only. It is **not** passed to the MCP server | yes |
| `GITHUB_TOKEN` | action input `github-token` (the workflow's `secrets.GITHUB_TOKEN`) | `agent.py` (posts the review) and `mcp_server.py` (downloads the diff) | yes |
| `GITHUB_REPOSITORY` | GitHub Actions itself (`owner/name`) | both | yes (automatic) |
| `PR_NUMBER` | `action.yml`, from `github.event.pull_request.number` | both | yes (automatic on `pull_request` events) |
| `REPO_ROOT` | `action.yml`, from `github.workspace` | `agent.py`, `mcp_server.py` | yes (falls back to `GITHUB_WORKSPACE`, then `.`) |
| `GITHUB_API_URL` | GitHub Actions itself (matters for GitHub Enterprise Server) | both | no (default `https://api.github.com`) |
| `GEMINI_MODEL` | action input `gemini-model` | `agent.py` | no (default `gemini-3.5-flash`) |

`agent.py` starts the MCP server with only the variables it needs (see `mcp_server_connection`). The token and key are masked in error messages and GitHub also masks registered secrets in logs.

## How pull request information reaches the reviewer

1. GitHub starts the consuming workflow on a `pull_request` event.
2. `action.yml` copies the PR number from the event payload into `PR_NUMBER`; the repository name comes from `GITHUB_REPOSITORY`; the code location is `github.workspace` (the consumer's `actions/checkout`).
3. `get_pr_diff` fetches the diff through the GitHub API; `read_repo_file` and `search_symbol_references` read the checked-out workspace.
4. The review is posted back as one `COMMENT` review via the GitHub API using the same token.

The reviewer's own code is located through `github.action_path` (the folder GitHub downloads the action into), never through the consumer's workspace: `agent.py` finds `mcp_server.py` through its own `__file__` path.

## Where to change the reviewer's behavior

| I want to... | Change |
|---|---|
| Change what the reviewer looks for or how it investigates | `SYSTEM_PROMPT` in `agent.py` |
| Change the review layout or tone | `FINALIZER_PROMPT` (and `REVIEW_HEADING`) in `agent.py` |
| Allow more or fewer tool rounds | `MAX_TOOL_ROUNDS` (a test asserts it is 6) |
| Use a different default or fallback model | `DEFAULT_GEMINI_MODEL`, `FREE_FALLBACK_MODELS`; users can also set the `gemini-model` input |
| Change retry waits for an overloaded model | `TRANSIENT_RETRY_DELAYS` |
| Read bigger diffs or files | `MAX_DIFF_CHARS`, `MAX_FILE_LINES`, `MAX_FILE_BYTES`, `MAX_SEARCH_MATCHES` in `mcp_server.py` (every character costs model tokens) |
| Add a tool | Add an `@mcp.tool()` function in `mcp_server.py`, add its name to `REQUIRED_TOOLS` in `agent.py` if it is mandatory, mention it in `SYSTEM_PROMPT`, and update the tool-list test |
| Add a new input or environment variable | `action.yml` (input + `env:`), `load_config()`, this table, and `tests/test_action_config.py` |

After any change run `python -m pytest` (see `tests/README.md`), then publish a new version (root `README.md`, "Publishing the reusable action").
