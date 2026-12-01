"""Static checks of the GitHub Action metadata, the demo workflow and the files
that must stay consistent with them. Pure file inspection: no network needed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / "action.yml"
DEMO_WORKFLOW = ROOT / "demo-repo" / ".github" / "workflows" / "pr-review.yml"
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
ACTION_REFERENCE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[A-Za-z0-9_./-]+$")


def load_yaml(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path.name} must contain a YAML mapping"
    return data


def workflow_triggers(workflow: dict) -> dict:
    # YAML 1.1 parses the bare key `on` as the boolean True.
    return workflow.get("on", workflow.get(True))


@pytest.fixture(scope="module")
def action() -> dict:
    return load_yaml(ACTION)


@pytest.fixture(scope="module")
def demo() -> dict:
    return load_yaml(DEMO_WORKFLOW)


def reviewer_step(workflow: dict) -> dict:
    steps = [
        step
        for job in workflow["jobs"].values()
        for step in job["steps"]
        if "uses" in step and not step["uses"].startswith("actions/")
    ]
    assert len(steps) == 1, "the demo workflow must contain exactly one step that uses the reviewer"
    return steps[0]


# --- action.yml ---------------------------------------------------------------
def test_action_is_a_composite_action_with_metadata(action) -> None:
    assert action["name"] and action["description"]
    assert action["runs"]["using"] == "composite"
    assert action["branding"]["icon"] and action["branding"]["color"]


def test_action_declares_expected_inputs(action) -> None:
    inputs = action["inputs"]
    assert set(inputs) == {"github-token", "gemini-api-key", "gemini-model", "python-version"}
    assert inputs["gemini-api-key"]["required"] is True
    assert inputs["github-token"]["default"] == "${{ github.token }}"
    assert all(spec.get("description") for spec in inputs.values())


def test_action_uses_only_declared_inputs(action) -> None:
    used = set(re.findall(r"\$\{\{\s*inputs\.([\w-]+)\s*\}\}", ACTION.read_text(encoding="utf-8")))
    assert used <= set(action["inputs"])


def test_action_run_steps_declare_a_shell(action) -> None:
    run_steps = [step for step in action["runs"]["steps"] if "run" in step]
    assert run_steps and all(step.get("shell") for step in run_steps)


def test_action_runs_code_from_its_own_directory(action) -> None:
    """Remote consumers have not checked out this repository: paths must use github.action_path."""
    steps = action["runs"]["steps"]
    run_steps = [step for step in steps if "run" in step]
    for step in run_steps:
        assert step["env"]["ACTION_PATH"] == "${{ github.action_path }}"
        assert "$ACTION_PATH/" in step["run"]
    assert any("requirements.txt" in step["run"] for step in run_steps)
    assert any("src/agent.py" in step["run"] for step in run_steps)
    # no relative path that would point into the consuming repository
    assert not any(re.search(r"(^|\s)(\./|src/)", step["run"]) for step in run_steps)


def test_action_files_it_references_exist() -> None:
    for relative in ("requirements.txt", "src/agent.py", "src/mcp_server.py"):
        assert (ROOT / relative).is_file(), relative


def test_action_provides_every_variable_the_agent_needs(action) -> None:
    review_step = [s for s in action["runs"]["steps"] if "src/agent.py" in s.get("run", "")][0]
    env = review_step["env"]
    assert {"GITHUB_TOKEN", "GEMINI_API_KEY", "GEMINI_MODEL", "PR_NUMBER", "REPO_ROOT"} <= set(env)
    assert env["PR_NUMBER"] == "${{ github.event.pull_request.number }}"
    assert env["REPO_ROOT"] == "${{ github.workspace }}"
    assert env["GITHUB_TOKEN"] == "${{ inputs.github-token }}"
    assert env["GEMINI_API_KEY"] == "${{ inputs.gemini-api-key }}"


def test_action_pins_a_python_setup_step(action) -> None:
    setup = action["runs"]["steps"][0]
    assert setup["uses"].startswith("actions/setup-python@v")
    assert setup["with"]["python-version"] == "${{ inputs.python-version }}"


# --- demo workflow ------------------------------------------------------------
def test_demo_workflow_triggers_on_pull_request_events(demo) -> None:
    triggers = workflow_triggers(demo)
    assert set(triggers) == {"pull_request"}  # never pull_request_target
    assert set(triggers["pull_request"]["types"]) == {"opened", "synchronize", "reopened", "ready_for_review"}


def test_demo_workflow_uses_least_privilege_permissions(demo) -> None:
    assert demo["permissions"] == {"contents": "read", "pull-requests": "write"}
    for job in demo["jobs"].values():
        assert "permissions" not in job or job["permissions"] == demo["permissions"]


def test_demo_workflow_references_the_public_action(demo) -> None:
    step = reviewer_step(demo)
    assert ACTION_REFERENCE.match(step["uses"])
    assert step["uses"].endswith("@v1")
    assert step["uses"].split("@")[0] == "OWNER/PR-REVIEWER-REPOSITORY"  # placeholder the user replaces


def test_demo_workflow_inputs_match_action_inputs(demo, action) -> None:
    provided = set(reviewer_step(demo)["with"])
    declared = set(action["inputs"])
    required = {name for name, spec in action["inputs"].items() if spec.get("required")}
    assert provided <= declared, f"unknown inputs: {provided - declared}"
    assert required <= provided, f"missing required inputs: {required - provided}"
    assert "github-token" in provided


def test_demo_workflow_passes_secrets_through_the_secrets_context(demo) -> None:
    values = reviewer_step(demo)["with"]
    assert values["github-token"] == "${{ secrets.GITHUB_TOKEN }}"
    assert values["gemini-api-key"] == "${{ secrets.GEMINI_API_KEY }}"


def test_demo_workflow_checks_out_code_before_the_review(demo) -> None:
    steps = next(iter(demo["jobs"].values()))["steps"]
    uses = [step.get("uses", "") for step in steps]
    checkout = next(i for i, value in enumerate(uses) if value.startswith("actions/checkout@"))
    assert checkout < uses.index(reviewer_step(demo)["uses"])
    assert steps[checkout]["with"]["persist-credentials"] is False


def test_demo_workflow_skips_drafts_and_fork_pull_requests(demo) -> None:
    condition = next(iter(demo["jobs"].values()))["if"]
    assert "draft == false" in condition
    assert "head.repo.full_name == github.repository" in condition


def test_demo_workflow_calls_no_hosted_service() -> None:
    text = DEMO_WORKFLOW.read_text(encoding="utf-8")
    assert "curl" not in text and "webhook" not in text.lower()
    assert not re.search(r"https?://", text.replace("https://github.com/", ""))


def test_ci_workflow_runs_the_tests() -> None:
    ci = load_yaml(CI_WORKFLOW)
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "pytest" in text and "requirements-dev.txt" in text
    assert ci["permissions"] == {"contents": "read"}


# --- dependencies and secrets hygiene -----------------------------------------
def test_runtime_requirements_exclude_test_and_removed_packages() -> None:
    names = {
        re.split(r"[<>=!~\s]", line.strip(), maxsplit=1)[0].lower()
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert {"langgraph", "langchain-core", "langchain-google-genai", "langchain-mcp-adapters", "mcp", "httpx"} == names
    assert not ({"pytest", "pyyaml", "python-dotenv"} & names)


def test_gitignore_protects_env_files_but_allows_the_example() -> None:
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in lines and ".env.*" in lines and "!.env.example" in lines


@pytest.mark.parametrize("name", [".env", ".env.example"])
def test_env_files_contain_only_placeholders(name) -> None:
    path = ROOT / name
    if not path.exists():
        pytest.skip(f"{name} is not present")
    text = path.read_text(encoding="utf-8")
    values = dict(
        line.split("=", 1) for line in text.splitlines() if "=" in line and not line.lstrip().startswith("#")
    )
    assert values["GEMINI_API_KEY"].strip() == "your_gemini_api_key_here"
    assert values["GITHUB_TOKEN"].split("#")[0].strip() == ""
    assert not re.search(r"AIza[0-9A-Za-z_-]{20,}|gh[pousr]_[0-9A-Za-z]{20,}", text)


def test_no_real_credentials_anywhere_in_the_project() -> None:
    pattern = re.compile(r"AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[0-9A-Za-z]{30,}|github_pat_[0-9A-Za-z_]{30,}")
    ignored_dirs = {".git", ".venv", "venv", "env", "__pycache__", ".pytest_cache"}
    for path in ROOT.rglob("*"):
        if path.is_file() and not any(part in ignored_dirs for part in path.parts) and path.suffix in {".py", ".md", ".yml", ".txt", ".ini", ""}:
            assert not pattern.search(path.read_text(encoding="utf-8", errors="ignore")), path
