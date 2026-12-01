# Scenario 2 - Code quality issues

**Purpose:** show the reviewer finding maintainability problems in code that mostly *works*.

**What the change does:** adds shipping costs. Shipping is opt-in (only added when a `zone` is passed), so existing behavior and existing tests are unaffected. The new code is deliberately poor:

- cryptic names: `calc`, `w`, `z`, `r`;
- the same "multiply, apply minimum, round" logic copied three times;
- no input validation (negative weight is accepted);
- an unknown zone silently returns `None`, which later crashes `checkout()` with a `TypeError`;
- no docstrings or type hints.

## Files in this scenario

| File (under `files/`) | Action | Purpose |
|---|---|---|
| `src/shipping.py` | new | the poorly written `calc(w, z)` function |
| `src/checkout.py` | modified | `checkout()` gains `weight` and `zone` parameters and calls `calc` |

## Suggested pull request text

**Title:** `Add shipping cost calculation`

**Description:**

```text
Adds shipping costs to checkout. Pass zone="domestic" | "international" |
"express" and a weight to include shipping in the total. Without a zone,
checkout behaves exactly as before.
```

## Steps (run from the root of your demo repository clone)

```bash
git checkout main
git pull origin main
git checkout -b scenario-2-code-quality

cp -r examples/scenario-2-code-quality-issues/files/. .

git add src
git commit -m "Add shipping cost calculation"
git push -u origin scenario-2-code-quality
```

Windows PowerShell: replace the `cp` line with
`Copy-Item -Path examples\scenario-2-code-quality-issues\files\* -Destination . -Recurse -Force`.

```bash
gh pr create --base main --head scenario-2-code-quality \
  --title "Add shipping cost calculation" \
  --body 'Adds shipping costs to checkout. Pass zone="domestic" | "international" | "express" and a weight to include shipping in the total. Without a zone, checkout behaves exactly as before.'
```

(or use the **Compare & pull request** button in the browser).

## Expected reviewer behavior

The review should be noticeably longer than in scenario 1. Typical findings:

- **Actionable Suggestions:** rename `calc`/`w`/`z`/`r`, replace the duplicated branches with a table of `(rate, minimum)` per zone, add type hints and docstrings.
- **Critical Bugs / Edge Cases:** `calc()` returns `None` for an unknown zone, so `checkout()` fails at `total + calc(...)`; negative or zero weights are not validated. A good review labels the `None` problem **Confirmed**, because both files are in the evidence.
- **Overall Assessment:** works for the three happy-path zones but needs cleanup before merging.

AI review is not deterministic and may not mention every issue above; it should, however, clearly be more critical than in scenario 1.

## How to verify

1. The workflow run is green and the review appears from `github-actions[bot]`. (Findings are posted as a *comment* review; they never fail the check.)
2. Compare the **Actionable Suggestions** section with scenario 1's.
3. Reproduce the confirmed bug locally:

   ```bash
   cd src
   python -c "import checkout; checkout.checkout([10.0], zone='moon')"
   # TypeError: unsupported operand type(s) for +: 'float' and 'NoneType'
   ```
