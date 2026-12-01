# RepoGuard - an AI pull request reviewer as a reusable GitHub Action

RepoGuard reviews pull requests automatically. When a pull request is opened or updated in **any repository that uses it**, RepoGuard reads the diff, follows the changed functions to the code that calls them, and posts a structured review comment on the pull request.

It is distributed as a **reusable GitHub Action**: you publish this repository once, and other repositories add a few lines to their own workflow. There is no server to host, no webhook URL to configure and nothing for those repositories to copy or install.

## Contents

1. [What it does](#what-it-does)
2. [Architecture](#architecture)
3. [Installation and configuration](#installation-and-configuration)
4. [Publishing the reusable action](#publishing-the-reusable-action)
5. [Using the reviewer from another repository](#using-the-reviewer-from-another-repository)
6. [Testing](#testing)
7. [Troubleshooting](#troubleshooting)
8. [Project layout](#project-layout)

## What it does

**Problem:** reviewers miss the damage a change does *outside* the lines it touches - a renamed parameter, a changed return type, a removed function whose callers live in other files.

**Solution:** an AI agent (Google Gemini) that is given three read-only tools and a budget of six tool rounds:

| Tool | Purpose |
|---|---|
| `get_pr_diff` | the pull request's diff from the GitHub API |
| `search_symbol_references` | where a changed function/class/variable is used (`git grep`) |
| `read_repo_file` | a small, numbered slice of a file |

It then writes a review with fixed sections - *Summary, Critical Bugs / Breaking Changes, Security & Edge Cases, Actionable Suggestions, Overall Assessment* - labelling each finding **Confirmed** or **Potential risk**, and posts it as a single `COMMENT` review. It never approves, never requests changes, never blocks a merge.

**Why a reusable GitHub Action?** GitHub Actions already provides everything a reviewer needs: an event when a PR changes, a runner to execute code, a per-run token for the GitHub API, and secret storage. Publishing the reviewer as an action means other repositories "install" it with one `uses:` line, pinned to a version, and GitHub runs it on their own runners. Publishing the repository publicly makes the *source* downloadable by GitHub; it does **not** create a hosted reviewer service.

## Architecture

```text
Public reviewer repository  (this project; contains action.yml, tagged v1)
        │
        │  published as a reusable GitHub Action
        ▼
External repository  ── Pull Request opened / updated ──┐
                                                        ▼
        Its workflow (.github/workflows/pr-review.yml) runs on a GitHub-hosted runner
          1. actions/checkout        -> the PR's code lands in the runner workspace
          2. uses: OWNER/pr-reviewer@v1
                GitHub downloads this repository at tag v1 (github.action_path), then
                  a. actions/setup-python
                  b. pip install -r requirements.txt
                  c. python src/agent.py
                        │
                        ├── stdio ──> src/mcp_server.py   (subprocess, read-only tools)
                        │               ├─ get_pr_diff              ──> GitHub API
                        │               ├─ read_repo_file           ──> workspace files
                        │               └─ search_symbol_references ──> git grep
                        ├── HTTPS ──> Gemini API   (investigation, then writing the review)
                        └── HTTPS ──> GitHub API   POST /repos/{repo}/pulls/{n}/reviews
                                                        │
                                                        ▼
                                      Review comment on the pull request
```

The three pieces and their responsibilities:

| File | Responsibility |
|---|---|
| `action.yml` | The action's public interface. Declares inputs, installs Python and the dependencies, and runs `agent.py` with the right environment (PR number from the event, workspace path, token and key from the inputs). A **composite action**, because the reviewer is plain Python: no Docker image to build and no JavaScript wrapper. A reusable *workflow* was not chosen because workflows cannot be used as a step inside someone else's job, so they would not allow the checkout-then-review pattern shown below |
| `src/agent.py` | The brain: configuration, the LangGraph investigate -> tools -> finalize -> publish workflow, Gemini calls with retry/fallback, posting the review, error handling and exit codes |
| `src/mcp_server.py` | The hands: the three read-only MCP tools with strict input validation and size limits |

Details of each file: [`src/README.md`](src/README.md).

## Installation and configuration

You only need a local copy of this project to **develop or test the reviewer**. To *use* it you never clone it: you reference the published action from a workflow (see [Using the reviewer from another repository](#using-the-reviewer-from-another-repository)).

### Prerequisites

- Python 3.11 or newer
- Git
- A GitHub account
- A free Gemini API key: <https://aistudio.google.com/apikey> (sign in with a Google account -> *Create API key*)

### Clone, virtual environment, dependencies

```bash
git clone https://github.com/YOUR-ACCOUNT/pr-reviewer.git
cd pr-reviewer

python -m venv .venv
source .venv/bin/activate              # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

`requirements.txt` holds only what a review needs (this is what the action installs on every run); `requirements-dev.txt` adds `pytest` and `PyYAML` for the tests.

### Configuration variables

There are three kinds of values. **GitHub Actions is the only supported way to run the reviewer.**

**A. Provided by GitHub (nothing to configure)**

| Variable | What it is |
|---|---|
| `GITHUB_TOKEN` | A short-lived token GitHub creates for every workflow run. The consuming workflow passes it with `github-token: ${{ secrets.GITHUB_TOKEN }}`. Its power is limited by the workflow's `permissions:` block |
| `GITHUB_REPOSITORY` | `owner/name` of the repository where the PR lives; set automatically |
| `GITHUB_API_URL`, `GITHUB_WORKSPACE` | API base URL and checkout folder; set automatically |
| `PR_NUMBER` | Not a GitHub variable: `action.yml` fills it from `github.event.pull_request.number` |

**B. External credentials (you must configure these)**

| Variable | Mandatory | Where it comes from | Where to configure it | How the code accesses it |
|---|---|---|---|---|
| `GEMINI_API_KEY` | **yes** | Google AI Studio (link above) | In the **consuming** repository: *Settings -> Secrets and variables -> Actions -> New repository secret*, name `GEMINI_API_KEY`. The workflow passes it as the input `gemini-api-key` | `agent.py` reads it from the environment; it is not forwarded to the MCP server |
| `GEMINI_MODEL` | no | Google's model list | Optional workflow input `gemini-model` | `agent.py`; default `gemini-3.5-flash` |

> Secrets stored in *this* (the reviewer's) repository are **never** available to repositories that use the action. Each consuming repository must store its own `GEMINI_API_KEY`. The reviewer repository itself needs **no secrets at all**.

**C. Local development configuration**

The tests use fake values and need no configuration. `.env.example` lists every variable with safe placeholders; `.env` is a copy with the same placeholders. They document the environment that `action.yml` sets up; the code does **not** load `.env` files, and there is no offline or dry-run mode. `.gitignore` excludes `.env` (and `.env.*` except `.env.example`) so a real key can never be committed by accident.

### Which setting belongs where

| Setting | Reviewer repository | Consuming repository |
|---|---|---|
| Repository visibility **public** | yes | any |
| `action.yml`, source, `requirements.txt` committed; version tag pushed | yes | - |
| `GEMINI_API_KEY` secret | not needed | **yes** |
| `GITHUB_TOKEN` | not needed | automatic |
| Workflow with `pull_request` trigger and `permissions:` | only the CI workflow | **yes** (`pr-review.yml`) |
| Actions enabled / allowed to use `OWNER/pr-reviewer` | yes (for CI) | **yes** |

## Publishing the reusable action

Do this once, then again for each new version. Replace `YOUR-ACCOUNT` with your GitHub user or organization name.

**1. Create the public repository.** On <https://github.com/new>: name it `pr-reviewer` (any name works), choose **Public**, and leave *Add a README*, *.gitignore* and *license* **unticked** (the repository must be empty). Consider adding a `LICENSE` file before publishing - without one, others have no explicit permission to reuse your code.

**2. Push the source.** From the unzipped project folder:

```bash
cd pr-reviewer
git init -b main
git add .
git status                      # check: .env must NOT be listed (it is git-ignored)
git commit -m "RepoGuard reviewer"
git remote add origin https://github.com/YOUR-ACCOUNT/pr-reviewer.git
git push -u origin main
```

**3. Check the metadata is committed.** `action.yml` must be at the **root** of the repository (not in a sub-folder), together with `requirements.txt` and `src/agent.py` + `src/mcp_server.py`, which the action runs. Verify on GitHub that `action.yml` appears in the file list. (The `demo-repo/` folder is just an ordinary folder here; its workflow does not run in this repository.)

**4. Configure the repository.**
- *Settings -> General -> Danger Zone -> Change visibility*: it must read **Public**. A private action cannot be used by other repositories unless you explicitly share it (*Settings -> Actions -> General -> Access*, and only within the same user/organization).
- *Settings -> Actions -> General*: allow actions so the included CI workflow (`.github/workflows/ci.yml`, runs the tests) works.
- No secrets are required.

**5. Create the first version tag.**

```bash
git tag -a v1.0.0 -m "RepoGuard 1.0.0"
git tag -a v1 -m "RepoGuard v1"
git push origin v1.0.0 v1
```

`v1.0.0` is the exact release; `v1` is the *major version tag* that consumers reference. Optional: on GitHub open *Releases -> Draft a new release*, pick `v1.0.0`, and publish it. Ticking *Publish this Action to the GitHub Marketplace* is optional - the action works from any public repository without it.

**6. Update the major tag for later compatible releases.**

```bash
git add . && git commit -m "Describe the change" && git push
git tag -a v1.0.1 -m "RepoGuard 1.0.1"
git tag -fa v1 -m "RepoGuard v1 (1.0.1)"      # -f moves the existing v1 tag
git push origin v1.0.1
git push origin v1 --force
```

Everyone using `@v1` now gets the update on their next run. Breaking changes (renamed inputs, new required secrets) should go to a new major tag, `v2`.

**7. Reference the action from another repository.**

```yaml
- uses: YOUR-ACCOUNT/pr-reviewer@v1
```

Details and a complete workflow are in the next section.

## Using the reviewer from another repository

Complete workflow, saved as `.github/workflows/pr-review.yml` in the consuming repository:

```yaml
name: Automated PR Review

on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]

permissions:
  contents: read
  pull-requests: write

concurrency:
  group: pr-review-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  review:
    if: >-
      github.event.pull_request.draft == false &&
      github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false

      - uses: YOUR-ACCOUNT/pr-reviewer@v1
        with:
          github-token: ${{ secrets.GITHUB_TOKEN }}
          gemini-api-key: ${{ secrets.GEMINI_API_KEY }}
```

**Referencing the action:** `OWNER/REPOSITORY@VERSION`. `VERSION` can be a major tag (`v1`, convenient), an exact tag (`v1.0.0`), a branch (`main`, not recommended) or a full commit SHA (most secure).

**Action inputs**

| Input | Required | Default | Meaning |
|---|---|---|---|
| `github-token` | no | `${{ github.token }}` | Token used to read the PR and post the review. Pass `${{ secrets.GITHUB_TOKEN }}` explicitly, as above |
| `gemini-api-key` | **yes** | - | Your Gemini API key, from a repository secret |
| `gemini-model` | no | built-in default | Gemini model name |
| `python-version` | no | `3.11` | Python used to run the reviewer (3.11+) |

**Permissions.** `contents: read` (check out the code and read the PR) and `pull-requests: write` (post the review). Nothing else - `issues: write` is **not** needed because the review is posted through the pull request reviews API.

**Required steps.** `actions/checkout` must run *before* the reviewer: the reviewer reads and searches the repository workspace, and without a checkout it can only see the diff (it logs a warning).

**Forks.** For pull requests from forks GitHub provides a read-only token and withholds all secrets, so the reviewer cannot work. The workflow above skips them with the `head.repo.full_name` condition. The workflow deliberately avoids `pull_request_target`, which would run with secrets and write access while processing untrusted code. If you want reviews on fork PRs, have a maintainer push the branch into the main repository.

**Draft PRs.** Skipped by the `draft == false` condition; the review starts when the PR is marked *Ready for review*.

**Verify that it ran.**
1. *Actions* tab -> **Automated PR Review** -> the run for your PR is green.
2. Open the run -> job **review** -> step with the action's name: the log shows `Tool round N/6: ...` lines and ends with `Review posted to PR #N` plus a link.
3. The PR's *Conversation* tab shows a review from `github-actions[bot]` beginning with `## RepoGuard Review`.

Behavior to know about: each push creates a *new* review (old ones remain), the check does not fail because of the review's findings, and the PR's code and diff are sent to Google's Gemini API.

A ready-to-copy example project with three reproducible scenarios is in [`demo-repo/`](demo-repo/README.md).

## Testing

```bash
python -m pip install -r requirements-dev.txt
python -m pytest                          # all 111 tests
python -m pytest tests/test_agent.py      # one file
python -m pytest -v -k "fallback"         # by keyword
```

`111 passed` means everything is consistent. A failure prints the assertion and the file/line. The tests use no credentials and no network (Gemini and GitHub are replaced by scripted fakes). Full details, mocking strategy and how to add tests: [`tests/README.md`](tests/README.md).

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `Unable to resolve action OWNER/REPO@v1, unable to find version v1` | The tag does not exist or was not pushed (`git push origin v1`); the repository name is misspelled; or the repository is private. Check with `git ls-remote --tags origin` |
| `Can't find 'action.yml'` | `action.yml` is not at the repository root at that tag. Commit it and move the tag (`git tag -fa v1`, `git push origin v1 --force`) |
| Red "Invalid workflow file" / workflow never starts | YAML syntax or indentation. Compare with the example above; `on:` and `permissions:` start at column 0, `steps:` items are indented under `jobs.review` |
| `OWNER/PR-REVIEWER-REPOSITORY` still in the workflow | The demo placeholder was not replaced |
| `HTTP 403 ... permission denied` while posting | The workflow lacks `pull-requests: write`, or the organization enforces a read-only token (*Settings -> Actions -> General -> Workflow permissions*), or the PR is from a fork |
| `HTTP 401 ... authentication failed` | `github-token` was not passed or is wrong |
| `GEMINI_API_KEY is not set` | The secret does not exist in the **consuming** repository, has a different name, or the PR is from a fork |
| `429` / `RESOURCE_EXHAUSTED` / `rate limit` | Free-tier limits of Gemini (or the GitHub API). The reviewer retries and switches models; if it still fails, wait and re-run the job |
| `503 UNAVAILABLE ... high demand` | Temporary Gemini overload; re-run later |
| Pip fails while installing dependencies | Transient network error: re-run. Persistent: verify `requirements.txt` at that tag, and that `python-version` is 3.11 or newer |
| Review step succeeds but nothing appears | Check the log for `Review posted`; look for the review under *Conversation* (it is a review, not an inline comment) and make sure you are looking at the right PR |
| Review is posted twice | Two runs happened (e.g. a push and a reopen). The `concurrency` block in the example cancels older runs of the same PR |
| Warning `... is empty. Add an 'actions/checkout' step` | The consuming workflow has no checkout step before the reviewer |
| A tool says `ERROR: ... not found` in the log | Normal: the model asked for a file/symbol that does not exist; it adapts. Only the final `Review failed:` line indicates a real failure |

## Project layout

```text
pr-reviewer/
├── action.yml                  the reusable action (composite)
├── requirements.txt            runtime dependencies (what the action installs)
├── requirements-dev.txt        + pytest, PyYAML
├── pytest.ini
├── .env.example  .env          placeholders only; never loaded by the code
├── .gitignore
├── README.md
├── .github/workflows/ci.yml    runs the tests in this repository
├── src/        agent.py  mcp_server.py  README.md
├── tests/      test_agent.py  test_mcp_server.py  test_action_config.py  README.md  fixtures/
└── demo-repo/  README.md  .github/workflows/pr-review.yml  src/  tests/  examples/ (3 scenarios)
```
