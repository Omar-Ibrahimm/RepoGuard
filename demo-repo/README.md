# RepoGuard demo repository

A tiny Python "shop" project that **consumes the published RepoGuard reviewer as a GitHub Action**. Copy it into a brand-new GitHub repository, point one line of the workflow at your public reviewer repository, add one secret, and every pull request you open gets an automated AI review.

Nothing is installed or hosted for this to work: GitHub starts the reviewer on its own runner whenever a pull request is opened or updated. This repository contains **no copy of the reviewer's source code** - only a workflow that says `uses: <your-account>/pr-reviewer@v1`.

```text
this demo repo                             your public reviewer repo
.github/workflows/pr-review.yml  ──uses──> action.yml  (tag v1)
```

## What is in this folder

```text
demo-repo/
├── README.md                            <- you are here
├── .github/workflows/pr-review.yml      <- the ONLY file that connects to the reviewer
├── src/                                 <- the sample project the reviewer inspects
│   ├── calculator.py
│   └── checkout.py
├── tests/test_checkout.py               <- optional local tests (needs: pip install pytest)
├── pytest.ini, .gitignore
└── examples/                            <- three ready-to-run pull request scenarios
    ├── scenario-1-clean-pr/
    ├── scenario-2-code-quality-issues/
    └── scenario-3-serious-bug/
```

## Before you start

You need:

1. **The reviewer published** in a public GitHub repository with a `v1` tag. If you have not done that yet, follow "Publishing the reusable action" in the main `README.md` first. Write down two things: your GitHub account name and the repository name (for example `jane-doe` and `pr-reviewer`). The workflow reference will then be `jane-doe/pr-reviewer@v1`.
2. **A free Gemini API key** from <https://aistudio.google.com/apikey> (sign in with a Google account, click *Create API key*).
3. **Git** installed and signed in to GitHub (`git --version` should work, and you must be able to push to GitHub over HTTPS or SSH).
4. Optional: the [GitHub CLI](https://cli.github.com/) (`gh auth login`) for shorter commands. Everything can also be done in the browser.

## Step 1 - Create a separate, empty GitHub repository

1. Go to <https://github.com/new>.
2. **Repository name:** `pr-reviewer-demo` (any name works).
3. Visibility: **Public** or **Private** (both work; a private repository uses your free Actions minutes).
4. **Do not** tick *Add a README*, *.gitignore* or *license* - the repository must be completely empty.
5. Click **Create repository**. Keep the page open; you will need its URL, e.g. `https://github.com/jane-doe/pr-reviewer-demo.git`.

## Step 2 - Copy the demo files into a new folder

Run this from the folder that contains your clone/unzipped copy of the reviewer project (`pr-reviewer/`):

```bash
mkdir ../pr-reviewer-demo
cp -r pr-reviewer/demo-repo/. ../pr-reviewer-demo/
cd ../pr-reviewer-demo
ls -a          # you should see .github  examples  src  tests  README.md ...
```

(Adjust the paths if your folders are elsewhere. The `/.` after `demo-repo` matters: it also copies the hidden `.github` folder.)

Windows PowerShell:

```powershell
New-Item -ItemType Directory ..\pr-reviewer-demo
Copy-Item -Path pr-reviewer\demo-repo\* -Destination ..\pr-reviewer-demo -Recurse -Force
cd ..\pr-reviewer-demo
Get-ChildItem -Force
```

## Step 3 - Point the workflow at your public reviewer

Open `.github/workflows/pr-review.yml` and find this line:

```yaml
        uses: OWNER/PR-REVIEWER-REPOSITORY@v1
```

Replace `OWNER/PR-REVIEWER-REPOSITORY` with your account and reviewer repository name, keeping `@v1`:

```yaml
        uses: jane-doe/pr-reviewer@v1
```

Or do it with one command (replace `jane-doe/pr-reviewer`):

```bash
# Linux / Git Bash
sed -i 's#OWNER/PR-REVIEWER-REPOSITORY@v1#jane-doe/pr-reviewer@v1#' .github/workflows/pr-review.yml
# macOS
sed -i '' 's#OWNER/PR-REVIEWER-REPOSITORY@v1#jane-doe/pr-reviewer@v1#' .github/workflows/pr-review.yml
```

Check the result: `grep "uses:" .github/workflows/pr-review.yml` must show your reference and no `OWNER` text.

### What the workflow does (so nothing is a mystery)

| Part | Why it is there |
|---|---|
| `on: pull_request` with types `opened`, `synchronize`, `reopened`, `ready_for_review` | Runs when a PR is opened, gets new commits, is reopened, or leaves draft state |
| `permissions: contents: read, pull-requests: write` | The least the reviewer needs: read the code, post a review. No other permission is granted |
| `concurrency` | A new push cancels the still-running review of the older commit |
| `if: ... draft == false && head.repo.full_name == github.repository` | Skips drafts and pull requests from forks (see "Limitations") |
| `actions/checkout@v4` | Puts *this* repository's PR code on the runner so the reviewer can read and search it |
| `uses: jane-doe/pr-reviewer@v1` | Runs the published reviewer |
| `github-token: ${{ secrets.GITHUB_TOKEN }}` | The automatic, short-lived token GitHub creates for each run. You do not create it |
| `gemini-api-key: ${{ secrets.GEMINI_API_KEY }}` | Your Gemini key, stored as a repository secret (Step 6) |

## Step 4 - Commit and push

```bash
git init -b main
git add .
git commit -m "Initial commit: demo project and PR review workflow"
git remote add origin https://github.com/jane-doe/pr-reviewer-demo.git
git push -u origin main
```

Replace the URL with the one from Step 1 (use the `git@github.com:...` form if you use SSH). If `git init -b main` is rejected by an old Git version, run `git init` followed by `git branch -M main`.

## Step 5 - Make sure GitHub Actions is allowed

1. In the demo repository open **Settings -> Actions -> General**.
2. Under **Actions permissions** choose **Allow all actions and reusable workflows**. If you prefer **Allow select actions**, add these patterns to the allow list: `actions/*, jane-doe/pr-reviewer@*` (use your own account and repository name).
3. Under **Workflow permissions** the default (*Read repository contents and packages permissions*) is fine: the workflow's own `permissions:` block requests `pull-requests: write`. Only if your organization restricts that, switch to **Read and write permissions**. You do **not** need to tick *Allow GitHub Actions to create and approve pull requests*.
4. Click **Save**.
5. Open the **Actions** tab. If GitHub shows a button *"I understand my workflows, go ahead and enable them"*, click it.

## Step 6 - Add the Gemini secret

In the browser: **Settings -> Secrets and variables -> Actions -> New repository secret**

- **Name:** `GEMINI_API_KEY` (exactly this, upper case)
- **Secret:** paste your key
- Click **Add secret**.

Or with the GitHub CLI (it prompts for the value, so the key never appears in your shell history):

```bash
gh secret set GEMINI_API_KEY --repo jane-doe/pr-reviewer-demo
```

You do **not** add a `GITHUB_TOKEN` secret: GitHub provides it automatically. Secrets configured in the *reviewer's* repository are never visible here, so this secret must live in the demo repository.

## Step 7 - Open the three pull requests

Each scenario folder has its own `README.md` with the exact commands, ready-to-paste PR title and description, expected results and a way to verify. They are independent: every one starts from `main`.

| # | Scenario | What it demonstrates | Instructions |
|---|---|---|---|
| 1 | Clean PR | A correct change should get a calm review with no invented problems | [examples/scenario-1-clean-pr](examples/scenario-1-clean-pr/README.md) |
| 2 | Code quality issues | Working but messy code: naming, duplication, missing validation | [examples/scenario-2-code-quality-issues](examples/scenario-2-code-quality-issues/README.md) |
| 3 | Serious bug | A signature change that breaks a caller *outside* the diff, plus weakened validation | [examples/scenario-3-serious-bug](examples/scenario-3-serious-bug/README.md) |

Quick version of the pattern all three follow:

```bash
git checkout main
git checkout -b scenario-1-clean-pr
cp -r examples/scenario-1-clean-pr/files/. .
git add src tests && git commit -m "Add receipt formatting"
git push -u origin scenario-1-clean-pr
gh pr create --base main --head scenario-1-clean-pr --title "Add receipt formatting" --body "..."
```

## Step 8 - Watch the reviewer work

1. Open the PR -> the **Checks** area at the bottom shows **Automated PR Review / review** running.
2. Click **Details** (or open the **Actions** tab) to see the log. The step *Run public PR reviewer* prints lines such as `Tool round 1/6: get_pr_diff` and, at the end, `Review posted to PR #1` followed by the review link.
3. After a minute or two the **Conversation** tab shows a review from **github-actions[bot]** that starts with `## RepoGuard Review`, with the sections *Summary, Critical Bugs / Breaking Changes, Security & Edge Cases, Actionable Suggestions, Overall Assessment*.
4. Open all three PRs and compare the reviews. Expect the AI output to differ slightly from the descriptions in the scenario READMEs; it is not deterministic and not guaranteed to find every planted issue.

Good to know:

- Every push to a PR branch creates a **new** review comment (older ones are not edited or deleted).
- The check stays green even when the review reports serious problems. The reviewer comments; it never blocks merging.
- The review is based on the PR's merge commit as checked out by `actions/checkout`, so line numbers refer to the code as it would look after merging.
- Your code diff and the snippets the reviewer reads are sent to Google's Gemini API. Do not use the reviewer on repositories whose content you may not share with that service.

## Limitations: pull requests from forks

For security, GitHub gives workflows triggered by a pull request **from a fork** a read-only `GITHUB_TOKEN` and **no secrets**. The reviewer could neither read your Gemini key nor post a review, so the demo workflow skips fork PRs (the `if:` line). Pull requests from branches inside this same repository, as in the three scenarios, work normally.

This demo deliberately does **not** use `pull_request_target` to work around that: it would run with write access and secrets while checking out code written by a stranger, which is a well-known way for attackers to steal secrets. If you need reviews on fork PRs, a maintainer can push the contributor's branch into the main repository first, or you can design a separate, carefully reviewed two-workflow setup.

## Troubleshooting a failed workflow run

Open **Actions -> the failed run -> the failed step**. The red annotation at the top of the run page and the last lines of the log say what went wrong.

| Symptom | Likely cause and fix |
|---|---|
| Workflow does not start at all | Actions disabled (Step 5); PR is a draft or from a fork (skipped by the `if:`); the workflow file is not on `main` yet; YAML indentation error (the Actions tab shows a red "Invalid workflow file") |
| `Unable to resolve action jane-doe/pr-reviewer@v1, unable to find version v1` | The tag `v1` does not exist in the reviewer repository, or the repository is private/misspelled. Create and push the tag (main `README.md`, "Publishing") and check the spelling of `OWNER/REPO` in the workflow |
| `Can't find 'action.yml'... under .../` | `action.yml` is not at the **root** of the reviewer repository on that tag. Commit it, then move the tag |
| `uses: OWNER/PR-REVIEWER-REPOSITORY@v1` still in the file | You skipped Step 3 |
| `GEMINI_API_KEY is not set` | The secret is missing, misspelled, or the PR comes from a fork (secrets are not passed to forks) |
| `HTTP 403, permission denied ... pull-requests: write` | The workflow lost its `permissions:` block, or an organization policy forces a read-only token (Step 5, point 3) |
| `HTTP 401, authentication failed` | `github-token` input missing or wrong; it must be `${{ secrets.GITHUB_TOKEN }}` |
| `rate limit` from GitHub or Gemini (`429`, `RESOURCE_EXHAUSTED`) | The Gemini free tier is rate limited. Wait and push a new commit (or re-run the job); the reviewer already retries and switches to a fallback model by itself |
| `503 UNAVAILABLE ... high demand` | Temporary Gemini overload; re-run the job later |
| Warning: `... is empty. Add an 'actions/checkout' step` | The checkout step was removed from the workflow |
| Pip errors while installing dependencies | Re-run the job (transient network issue). If it persists, check the reviewer repository's `requirements.txt` at that tag |

To re-run: open the failed run and click **Re-run failed jobs**, or push another commit to the PR branch.
