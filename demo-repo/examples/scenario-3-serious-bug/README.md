# Scenario 3 - Serious bug (breaking change + weakened validation)

**Purpose:** show the reviewer's cross-file investigation. The diff only touches `src/calculator.py`, but the damage is in a file that is *not* part of the diff.

**What the change does** (framed as "add tax support"):

1. `calculate_total(items)` becomes `calculate_total(items, tax_rate)` with **no default**, but `src/checkout.py` line 8 still calls `calculate_total(prices)` -> every checkout now raises `TypeError`.
2. In `apply_discount`, the upper bound check `percent > 100` was dropped (only `percent < 0` is rejected), so a 150 % discount returns a **negative total** instead of raising `ValueError`.

## Files in this scenario

| File (under `files/`) | Action | Purpose |
|---|---|---|
| `src/calculator.py` | modified | signature change and weakened validation |

`src/checkout.py` is intentionally **not** modified.

## Suggested pull request text

**Title:** `Add tax support to calculate_total`

**Description:**

```text
calculate_total() now includes tax: pass tax_rate as a fraction (0.08 = 8 %).
Also simplifies the discount validation.
```

## Steps (run from the root of your demo repository clone)

```bash
git checkout main
git pull origin main
git checkout -b scenario-3-serious-bug

cp -r examples/scenario-3-serious-bug/files/. .

git add src
git commit -m "Add tax support to calculate_total"
git push -u origin scenario-3-serious-bug
```

Windows PowerShell: replace the `cp` line with
`Copy-Item -Path examples\scenario-3-serious-bug\files\* -Destination . -Recurse -Force`.

```bash
gh pr create --base main --head scenario-3-serious-bug \
  --title "Add tax support to calculate_total" \
  --body "calculate_total() now includes tax: pass tax_rate as a fraction (0.08 = 8%). Also simplifies the discount validation."
```

(or use the **Compare & pull request** button in the browser).

## Expected reviewer behavior

The reviewer should call `get_pr_diff`, notice that the signature of `calculate_total` changed, run `search_symbol_references("calculate_total")`, and read `src/checkout.py`. A strong review therefore contains:

- under **Critical Bugs / Breaking Changes**, a **Confirmed** finding that `src/checkout.py:8` still calls `calculate_total(prices)` without `tax_rate`, so `checkout()` will raise `TypeError`, together with a fix (give `tax_rate` a default of `0.0`, or update the caller);
- a finding that `apply_discount` no longer rejects percentages above 100 (negative totals) - labelled **Confirmed** or **Potential risk**;
- an **Overall Assessment** that blocks or strongly cautions against merging.

The first finding is the one that best fits the reviewer's tools. The second is subtler, and an AI review may or may not report it. Do not treat a missing finding as a failure of the setup.

## How to verify

1. The workflow run is green (the reviewer step succeeded) and the review appears on the PR. The check stays green even though the review reports serious problems; the reviewer comments, it does not block.
2. Look for a reference to `checkout.py` in the review - evidence that it followed the call chain beyond the diff.
3. Confirm the bugs yourself:

   ```bash
   python -m pip install pytest
   python -m pytest                      # 4 failed: TypeError: calculate_total() missing ... 'tax_rate'
   cd src && python -c "from calculator import apply_discount; print(apply_discount(100, 150))"   # -50.0
   ```
