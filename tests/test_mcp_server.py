"""Tests for the RepoGuard MCP server tools (no network access and no API keys needed)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

import mcp_server

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
SAMPLE_REPO = Path(__file__).resolve().parent / "fixtures" / "sample_repo"
FAKE_TOKEN = "ghs_FAKE_TOKEN_FOR_TESTS_ONLY"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A small git repository based on examples/sample_repo."""
    root = tmp_path / "repo"
    root.mkdir()
    for source in SAMPLE_REPO.glob("*.py"):
        (root / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    (root / "notes.txt").write_text("\n".join(f"line {n}" for n in range(1, 301)), encoding="utf-8")
    (root / "image.bin").write_bytes(b"\x89PNG\x00\x00\x00binary")
    (root / ".env").write_text("GEMINI_API_KEY=secret\n", encoding="utf-8")

    git = ["git", "-c", "user.email=test@example.com", "-c", "user.name=Test"]
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "calculator.py", "checkout.py", "notes.txt", "image.bin"], cwd=root, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "init"], cwd=root, check=True)

    monkeypatch.setenv("REPO_ROOT", str(root))
    return root


# --- read_repo_file ---------------------------------------------------------
def test_read_file_returns_numbered_lines(repo: Path) -> None:
    result = mcp_server.read_repo_file("calculator.py", 1, 10)
    assert result.startswith("File: calculator.py (lines 1-5 of 5)")
    assert "4 | def calculate_total(items: list[float]) -> float:" in result
    assert "5 |     return sum(items)" in result


def test_read_file_line_slicing(repo: Path) -> None:
    result = mcp_server.read_repo_file("notes.txt", 10, 12)
    lines = result.splitlines()
    assert lines[0] == "File: notes.txt (lines 10-12 of 300)"
    assert lines[1:] == ["10 | line 10", "11 | line 11", "12 | line 12"]


def test_read_file_limits_line_count(repo: Path) -> None:
    result = mcp_server.read_repo_file("notes.txt", 1, 300)
    assert "(lines 1-200 of 300)" in result
    assert "line 201" not in result
    assert "Output limited to 200 lines" in result


def test_read_file_accepts_windows_separators(repo: Path) -> None:
    (repo / "pkg").mkdir()
    (repo / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    assert "1 | x = 1" in mcp_server.read_repo_file("pkg\\mod.py", 1, 1)


@pytest.mark.parametrize(
    "path",
    ["../outside.txt", "../../etc/passwd", "sub/../../outside.txt", "/etc/passwd", "C:/Windows/win.ini", "C:\\Windows\\win.ini"],
)
def test_read_file_blocks_path_traversal_and_absolute_paths(repo: Path, path: str) -> None:
    (repo.parent / "outside.txt").write_text("secret", encoding="utf-8")
    result = mcp_server.read_repo_file(path, 1, 5)
    assert result.startswith("ERROR:")
    assert "secret" not in result


def test_read_file_blocks_symlink_escape(repo: Path) -> None:
    outside = repo.parent / "outside_secret.txt"
    outside.write_text("top secret", encoding="utf-8")
    try:
        os.symlink(outside, repo / "link.txt")
    except (OSError, NotImplementedError):
        pytest.skip("Creating symlinks is not permitted on this system.")
    result = mcp_server.read_repo_file("link.txt", 1, 5)
    assert result.startswith("ERROR:") and "outside the repository" in result


@pytest.mark.parametrize("path", [".env", ".git/config"])
def test_read_file_blocks_secrets_and_git_internals(repo: Path, path: str) -> None:
    assert mcp_server.read_repo_file(path, 1, 5).startswith("ERROR: Access denied")


def test_read_file_missing_file(repo: Path) -> None:
    assert mcp_server.read_repo_file("does_not_exist.py", 1, 5) == "ERROR: File not found: does_not_exist.py"


def test_read_file_directory_is_rejected(repo: Path) -> None:
    (repo / "folder").mkdir()
    assert "Not a regular file" in mcp_server.read_repo_file("folder", 1, 5)


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        (0, 5, "start_line must be 1 or greater"),
        (5, 2, "end_line must be greater than or equal to start_line"),
        ("abc", 5, "must be whole numbers"),
        (999, 1000, "beyond the end"),
    ],
)
def test_read_file_invalid_line_numbers(repo: Path, start, end, message: str) -> None:
    result = mcp_server.read_repo_file("calculator.py", start, end)
    assert result.startswith("ERROR:") and message in result


@pytest.mark.parametrize("path", ["", "   "])
def test_read_file_empty_path(repo: Path, path: str) -> None:
    assert mcp_server.read_repo_file(path, 1, 5).startswith("ERROR:")


def test_read_file_binary_is_rejected(repo: Path) -> None:
    assert "binary file" in mcp_server.read_repo_file("image.bin", 1, 5)


# --- search_symbol_references -----------------------------------------------
def test_search_finds_cross_file_references(repo: Path) -> None:
    result = mcp_server.search_symbol_references("calculate_total")
    assert "Found 4 reference(s)" in result
    assert "calculator.py:4:def calculate_total" in result
    assert "checkout.py:3:from calculator import calculate_total" in result
    assert "checkout.py:9:" in result


def test_search_no_matches(repo: Path) -> None:
    assert mcp_server.search_symbol_references("totally_unknown_symbol") == (
        "No references to 'totally_unknown_symbol' were found in the repository."
    )


def test_search_treats_symbol_as_literal_text(repo: Path) -> None:
    # As a regex ".*" would match every line; as literal text it matches nothing.
    assert mcp_server.search_symbol_references(".*").startswith("No references")
    # Shell metacharacters and option-like input are just text.
    assert mcp_server.search_symbol_references("x; rm -rf /").startswith("No references")
    assert mcp_server.search_symbol_references("--version").startswith("No references")


def test_search_skips_untracked_env_file(repo: Path) -> None:
    assert mcp_server.search_symbol_references("GEMINI_API_KEY").startswith("No references")


@pytest.mark.parametrize("symbol", ["", "   ", "a" * 500, "two\nlines"])
def test_search_rejects_invalid_symbols(repo: Path, symbol: str) -> None:
    assert mcp_server.search_symbol_references(symbol).startswith("ERROR:")


def test_search_works_without_git_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a.py").write_text("def helper():\n    pass\n", encoding="utf-8")
    monkeypatch.setenv("REPO_ROOT", str(tmp_path))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert "a.py:1:def helper():" in mcp_server.search_symbol_references("helper")


def test_search_limits_number_of_matches(repo: Path) -> None:
    (repo / "many.py").write_text("\n".join("value = 1" for _ in range(500)), encoding="utf-8")
    subprocess.run(["git", "add", "many.py"], cwd=repo, check=True)
    result = mcp_server.search_symbol_references("value")
    assert "Results truncated" in result
    assert result.count("many.py:") <= mcp_server.MAX_SEARCH_MATCHES


# --- get_pr_diff ------------------------------------------------------------
def use_mock_github(monkeypatch: pytest.MonkeyPatch, handler) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    def recording_handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    monkeypatch.setattr(
        mcp_server, "make_http_client", lambda: httpx.Client(transport=httpx.MockTransport(recording_handler))
    )
    return requests


@pytest.fixture
def pr_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", "octo/demo")
    monkeypatch.setenv("PR_NUMBER", "7")
    monkeypatch.setenv("GITHUB_TOKEN", FAKE_TOKEN)
    monkeypatch.delenv("GITHUB_API_URL", raising=False)


def test_get_pr_diff_uses_correct_endpoint_and_headers(monkeypatch, pr_env) -> None:
    diff = "diff --git a/calculator.py b/calculator.py\n+def calculate_total(items, tax_rate):\n"
    requests = use_mock_github(monkeypatch, lambda request: httpx.Response(200, text=diff))
    assert mcp_server.get_pr_diff() == diff
    request = requests[0]
    assert request.method == "GET"
    assert str(request.url) == "https://api.github.com/repos/octo/demo/pulls/7"
    assert request.headers["Accept"] == "application/vnd.github.diff"
    assert request.headers["Authorization"] == f"Bearer {FAKE_TOKEN}"


def test_get_pr_diff_truncates_large_diffs(monkeypatch, pr_env) -> None:
    big = "".join(f"+line {n}\n" for n in range(20_000))
    use_mock_github(monkeypatch, lambda request: httpx.Response(200, text=big))
    result = mcp_server.get_pr_diff()
    assert "[DIFF TRUNCATED" in result
    assert len(result) < mcp_server.MAX_DIFF_CHARS + 500


@pytest.mark.parametrize(
    ("status", "headers", "expected"),
    [
        (401, {}, "authentication failed"),
        (403, {"x-ratelimit-remaining": "0"}, "rate limit"),
        (403, {}, "permission denied"),
        (404, {}, "not found"),
        (502, {}, "server error"),
    ],
)
def test_get_pr_diff_http_errors(monkeypatch, pr_env, status, headers, expected) -> None:
    use_mock_github(monkeypatch, lambda request: httpx.Response(status, headers=headers, json={"message": "nope"}))
    result = mcp_server.get_pr_diff()
    assert result.startswith("ERROR:") and expected in result
    assert FAKE_TOKEN not in result


def test_get_pr_diff_network_error(monkeypatch, pr_env) -> None:
    def fail(request):
        raise httpx.ConnectError("boom", request=request)

    use_mock_github(monkeypatch, fail)
    result = mcp_server.get_pr_diff()
    assert result.startswith("ERROR: Network problem") and FAKE_TOKEN not in result


def test_get_pr_diff_timeout(monkeypatch, pr_env) -> None:
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    use_mock_github(monkeypatch, slow)
    assert "Timed out" in mcp_server.get_pr_diff()


@pytest.mark.parametrize(
    ("repository", "pr_number"),
    [("", "7"), ("not-a-repo", "7"), ("octo/demo", ""), ("octo/demo", "abc"), ("octo/demo", "0"), ("octo/demo", "-3")],
)
def test_get_pr_diff_invalid_configuration(monkeypatch, pr_env, repository, pr_number) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    monkeypatch.setenv("PR_NUMBER", pr_number)
    use_mock_github(monkeypatch, lambda request: pytest.fail("no request should be sent"))
    assert mcp_server.get_pr_diff().startswith("ERROR:")


# --- Real MCP protocol over stdio -------------------------------------------
def test_server_exposes_exactly_three_tools_over_stdio(repo: Path) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SRC_DIR / "mcp_server.py")],
        env={**os.environ, "REPO_ROOT": str(repo)},
    )

    async def exercise() -> tuple[set[str], str]:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                result = await session.call_tool("search_symbol_references", {"symbol": "calculate_total"})
                return {tool.name for tool in listed.tools}, result.content[0].text

    names, text = asyncio.run(exercise())
    assert names == {"get_pr_diff", "read_repo_file", "search_symbol_references"}
    assert "checkout.py:9:" in text
