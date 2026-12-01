"""RepoGuard MCP server.

A small, read-only MCP server (stdio transport) that gives the review agent
three controlled ways to look at a repository:

* get_pr_diff              - the pull request's unified diff from the GitHub API
* read_repo_file           - a bounded, line-numbered slice of one repository file
* search_symbol_references - literal `git grep` search for a symbol

The server never writes files, never executes repository code and never runs
arbitrary shell commands. Every tool returns plain text; problems are reported
as text starting with "ERROR:" so the model can react instead of crashing.

The agent starts this server itself as a stdio subprocess; it is not meant to
be run by hand or exposed on a network.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import httpx

from mcp.server.fastmcp import FastMCP  # MCP Python SDK 1.x (pinned in requirements.txt)

# --- Limits (kept small on purpose: every character costs Gemini tokens) ----
MAX_DIFF_CHARS = 60_000
MAX_FILE_LINES = 200
MAX_FILE_BYTES = 2_000_000
MAX_LINE_CHARS = 400
MAX_SEARCH_MATCHES = 80
MAX_SEARCH_OUTPUT_CHARS = 15_000
MAX_SYMBOL_CHARS = 120
GIT_TIMEOUT_SECONDS = 15
HTTP_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
GITHUB_API_VERSION = "2022-11-28"

# Paths the tools refuse to read or search, even inside the repository.
EXCLUDED_DIR_NAMES = {".git", ".venv", "venv", "env", "node_modules", "__pycache__"}
GREP_EXCLUDE_PATHSPECS = [
    ":(exclude,glob)**/.git/**",
    ":(exclude,glob)**/.venv/**",
    ":(exclude,glob)**/venv/**",
    ":(exclude,glob)**/node_modules/**",
    ":(exclude,glob)**/__pycache__/**",
    ":(exclude,glob)**/.env",
    ":(exclude,glob)**/.env.*",
]

REPO_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

mcp = FastMCP("repoguard")


# --- Shared helpers (also used by agent.py for publishing) ------------------
def github_api_url() -> str:
    """GitHub REST API base URL (GitHub Actions sets GITHUB_API_URL)."""
    return os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")


def github_headers(token: str | None, accept: str = "application/vnd.github+json") -> dict[str, str]:
    headers = {
        "Accept": accept,
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
        "User-Agent": "RepoGuard-MCP",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def make_http_client() -> httpx.Client:
    """Single place to create HTTP clients (tests replace this)."""
    return httpx.Client(timeout=HTTP_TIMEOUT)


def validate_repo_and_pr(repository: str, pr_number: str) -> str | None:
    """Return an error message if GITHUB_REPOSITORY / PR_NUMBER look invalid."""
    if not repository or not REPO_NAME_PATTERN.match(repository):
        return "GITHUB_REPOSITORY must look like 'owner/repository'."
    if not pr_number or not pr_number.isdigit() or int(pr_number) <= 0:
        return "PR_NUMBER must be a positive whole number (run the action from a workflow triggered by 'pull_request' events)."
    return None


def explain_http_error(response: httpx.Response, action: str) -> str:
    """Turn a failed GitHub response into a clear message (never includes tokens)."""
    status = response.status_code
    try:
        api_message = str(response.json().get("message", ""))[:300]
    except Exception:
        api_message = ""
    detail = f" GitHub said: {api_message}" if api_message else ""

    if status == 401:
        hint = "authentication failed - the GitHub token is missing, expired or invalid."
    elif status == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in api_message.lower()
    ):
        hint = "the GitHub API rate limit was reached - wait and try again later."
    elif status == 403:
        hint = (
            "permission denied - the token lacks the required permission "
            "(the workflow needs 'pull-requests: write' to post reviews; "
            "pull requests from forks only get a read-only token)."
        )
    elif status == 404:
        hint = "not found - check GITHUB_REPOSITORY, PR_NUMBER and the token's repository access."
    elif status == 429:
        hint = "too many requests - the GitHub API rate limit was reached."
    elif status in (406, 422) and "diff" in api_message.lower():
        hint = "the diff is too large for the GitHub API to return."
    elif status >= 500:
        hint = "GitHub server error - try again later."
    else:
        hint = "unexpected response."
    return f"Could not {action}: HTTP {status}, {hint}{detail}"


def repo_root() -> Path:
    return Path(os.environ.get("REPO_ROOT", ".")).resolve()


def resolve_repo_path(file_path: str, root: Path) -> Path:
    """Resolve a user-supplied relative path safely inside the repository.

    Raises ValueError for absolute paths, traversal, symlink escapes and
    excluded locations such as .git or local .env files.
    """
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError("file_path must be a non-empty relative path.")
    if "\x00" in file_path:
        raise ValueError("file_path contains an invalid character.")

    cleaned = file_path.strip().replace("\\", "/")
    if cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned) or os.path.isabs(cleaned):
        raise ValueError("Absolute paths are not allowed; use a path relative to the repository root.")

    # resolve() follows symlinks, so a link pointing outside the repo is caught here.
    candidate = (root / cleaned).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError("Access denied: the path is outside the repository.")

    relative_parts = candidate.relative_to(root).parts
    if any(part in EXCLUDED_DIR_NAMES for part in relative_parts):
        raise ValueError("Access denied: this location is excluded from inspection.")
    name = candidate.name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        raise ValueError("Access denied: environment files may contain secrets.")
    return candidate


# --- Tool A -----------------------------------------------------------------
@mcp.tool()
def get_pr_diff() -> str:
    """Return the unified diff of the pull request under review.

    Reads GITHUB_REPOSITORY, PR_NUMBER and GITHUB_TOKEN from the environment.
    Large diffs are truncated and clearly marked. Call this first.
    """
    repository = os.environ.get("GITHUB_REPOSITORY", "").strip()
    pr_number = os.environ.get("PR_NUMBER", "").strip()
    token = os.environ.get("GITHUB_TOKEN", "").strip() or None

    problem = validate_repo_and_pr(repository, pr_number)
    if problem:
        return f"ERROR: {problem}"

    url = f"{github_api_url()}/repos/{repository}/pulls/{pr_number}"
    try:
        with make_http_client() as client:
            response = client.get(url, headers=github_headers(token, accept="application/vnd.github.diff"))
    except httpx.TimeoutException:
        return "ERROR: Timed out while downloading the pull request diff from GitHub."
    except httpx.HTTPError as exc:
        return f"ERROR: Network problem while contacting GitHub ({type(exc).__name__})."

    if response.status_code != 200:
        return "ERROR: " + explain_http_error(response, f"download the diff for PR #{pr_number}")

    diff = response.text
    if not diff.strip():
        return f"Pull request #{pr_number} has an empty diff (no file changes)."
    if len(diff) <= MAX_DIFF_CHARS:
        return diff

    cut = diff.rfind("\n", 0, MAX_DIFF_CHARS)
    shown = diff[: cut if cut > 0 else MAX_DIFF_CHARS]
    return (
        f"{shown}\n\n[DIFF TRUNCATED: showing the first {len(shown):,} of {len(diff):,} characters. "
        "Files after this point were not shown; use read_repo_file to inspect them if needed.]"
    )


# --- Tool B -----------------------------------------------------------------
@mcp.tool()
def read_repo_file(file_path: str, start_line: int = 1, end_line: int = MAX_FILE_LINES) -> str:
    """Read lines start_line..end_line (1-based, inclusive) of a repository file.

    file_path must be relative to the repository root. At most 200 lines are
    returned per call; each line is prefixed with its line number.
    """
    root = repo_root()
    try:
        path = resolve_repo_path(file_path, root)
    except ValueError as exc:
        return f"ERROR: {exc}"

    if isinstance(start_line, bool) or isinstance(end_line, bool):
        return "ERROR: start_line and end_line must be whole numbers."
    try:
        start, end = int(start_line), int(end_line)
    except (TypeError, ValueError):
        return "ERROR: start_line and end_line must be whole numbers."
    if start < 1:
        return "ERROR: start_line must be 1 or greater."
    if end < start:
        return "ERROR: end_line must be greater than or equal to start_line."

    display_path = path.relative_to(root).as_posix()
    if not path.exists():
        return f"ERROR: File not found: {display_path}"
    if not path.is_file():
        return f"ERROR: Not a regular file: {display_path}"

    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return f"ERROR: {display_path} is too large to inspect (over {MAX_FILE_BYTES:,} bytes)."
        data = path.read_bytes()
    except OSError as exc:
        return f"ERROR: Could not read {display_path} ({type(exc).__name__})."

    if b"\x00" in data[:8192]:
        return f"ERROR: {display_path} appears to be a binary file and cannot be shown as text."

    lines = data.decode("utf-8", errors="replace").splitlines()
    total = len(lines)
    if total == 0:
        return f"File: {display_path} is empty."
    if start > total:
        return f"ERROR: start_line {start} is beyond the end of {display_path} ({total} lines)."

    notes = []
    last = min(end, total)
    if last - start + 1 > MAX_FILE_LINES:
        last = start + MAX_FILE_LINES - 1
        notes.append(f"[Output limited to {MAX_FILE_LINES} lines; request lines {last + 1}+ separately.]")

    width = len(str(last))
    body = []
    for number in range(start, last + 1):
        text = lines[number - 1]
        if len(text) > MAX_LINE_CHARS:
            text = text[:MAX_LINE_CHARS] + " [line truncated]"
        body.append(f"{number:>{width}} | {text}")

    header = f"File: {display_path} (lines {start}-{last} of {total})"
    return "\n".join([header, *body, *notes])


# --- Tool C -----------------------------------------------------------------
@mcp.tool()
def search_symbol_references(symbol: str) -> str:
    """Find literal occurrences of a function, class or variable name.

    The symbol is matched as plain text (not a regular expression). Returns
    'path:line: code' entries for tracked repository files.
    """
    if not isinstance(symbol, str):
        return "ERROR: symbol must be text."
    symbol = symbol.strip()
    if not symbol:
        return "ERROR: symbol must not be empty."
    if len(symbol) > MAX_SYMBOL_CHARS:
        return f"ERROR: symbol is too long (maximum {MAX_SYMBOL_CHARS} characters)."
    if any(ord(ch) < 32 for ch in symbol):
        return "ERROR: symbol must be a single line of plain text."

    root = repo_root()
    if not root.is_dir():
        return "ERROR: The repository root does not exist."

    # -F: literal text, -I: skip binary files, -n: line numbers, -e: the
    # pattern can never be mistaken for an option. No shell is involved.
    base = ["git", "-c", "core.quotepath=off", "grep", "-n", "-I", "-F", "--full-name"]
    pattern = ["-e", symbol, "--", "."] + GREP_EXCLUDE_PATHSPECS

    try:
        result = _run_git(base + pattern, root)
        if result.returncode not in (0, 1) and "not a git repository" in result.stderr.lower():
            # Plain folder (e.g. a local copy without .git): search files directly.
            result = _run_git(base[:4] + ["--no-index"] + base[4:] + pattern, root)
    except FileNotFoundError:
        return "ERROR: git is not installed or not on PATH."
    except subprocess.TimeoutExpired:
        return f"ERROR: The search timed out after {GIT_TIMEOUT_SECONDS} seconds."

    if result.returncode == 1:
        return f"No references to '{symbol}' were found in the repository."
    if result.returncode != 0:
        return "ERROR: git grep failed: " + result.stderr.strip()[:300]

    matches = [line for line in result.stdout.splitlines() if line.strip()]
    output, used, shown = [], 0, 0
    for line in matches[:MAX_SEARCH_MATCHES]:
        if len(line) > MAX_LINE_CHARS:
            line = line[:MAX_LINE_CHARS] + " [line truncated]"
        if used + len(line) > MAX_SEARCH_OUTPUT_CHARS:
            break
        output.append(line)
        used += len(line) + 1
        shown += 1

    header = f"Found {len(matches)} reference(s) to '{symbol}' (format path:line: code):"
    if shown < len(matches):
        output.append(f"[Results truncated: showing {shown} of {len(matches)} matches.]")
    return "\n".join([header, *output])


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run git without a shell, without prompts and without inherited GIT_* variables.

    GIT_* variables (GIT_DIR, GIT_ASKPASS, ...) could redirect git to another
    repository or make it wait for input, so they are dropped.
    """
    clean_env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.run(
        args,
        cwd=cwd,
        env=clean_env,
        stdin=subprocess.DEVNULL,
        close_fds=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=GIT_TIMEOUT_SECONDS,
        shell=False,
        check=False,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
