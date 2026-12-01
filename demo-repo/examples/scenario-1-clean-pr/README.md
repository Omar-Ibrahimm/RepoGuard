# Scenario 1 - Clean pull request

**Purpose:** show how the reviewer behaves when a reasonable, correct change is submitted.

**What the change does:** adds a small `format_price()` helper, uses it in a new `receipt()` function in `checkout.py`, and adds tests. Nothing existing is renamed, removed or changed in an incompatible way.

## Files in this scenario

| File (under `files/`) | Action | Purpose |
|---|---|---|
| `src/formatting.py` | new | `format_price(amount)` -> `"$1,234.50"` |
| `src/checkout.py` | modified | adds `receipt()`; `checkout()` is unchanged |
| `tests/test_receipt.py` | new | tests for both new functions |

## Suggested pull request text

**Title:** `Add receipt formatting`

**Description:**

```text
Adds format_price() and a receipt() helper that renders the order total as
"Total: $150.00". checkout() itself is unchanged. Includes unit tests.
```

## Steps (run from the root of your demo repository clone)

```bash
git checkout main
git pull origin main
git checkout -b scenario-1-clean-pr

# copy the scenario's files over src/ and tests/
cp -r examples/scenario-1-clean-pr/files/. .

git add src tests
git commit -m "Add receipt formatting"
git push -u origin scenario-1-clean-pr
```

Windows PowerShell: replace the `cp` line with
`Copy-Item -Path examples\scenario-1-clean-pr\files\* -Destination . -Recurse -Force`.

Open the pull request, either with the GitHub CLI

```bash
gh pr create --base main --head scenario-1-clean-pr \
  --title "Add receipt formatting" \
  --body "Adds format_price() and a receipt() helper that renders the order total as 'Total: \$150.00'. checkout() itself is unchanged. Includes unit tests."
```

or in the browser: GitHub shows a **Compare & pull request** banner after the push.

## Expected reviewer behavior

Within a few minutes of opening the PR, the **Automated PR Review** workflow runs and `github-actions[bot]` posts a review that starts with `## RepoGuard Review`.

For this change you should typically see:

- a short **Summary** describing the new helper and `receipt()`;
- **Critical Bugs / Breaking Changes:** `No issues found.`;
- **Security & Edge Cases:** `No issues found.` or, at most, a labelled **Potential risk** (for example, how negative amounts are formatted);
- a few optional **Actionable Suggestions** at most;
- an **Overall Assessment** that is positive.

AI output varies between runs. The point of this scenario is the *contrast*: a clean PR should not be given invented critical problems.

## How to verify

1. **Actions** tab -> the run for this PR is green; the log of the *Run public PR reviewer* step ends with `Review posted to PR #N`.
2. The **Conversation** tab of the PR shows the review from `github-actions[bot]`.
3. Optional local check of the code itself: `python -m pip install pytest && python -m pytest` -> 7 passed.
