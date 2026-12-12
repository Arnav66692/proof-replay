---
name: replay-claim
description: Reproduce or challenge a reported benchmark improvement from a paper, repository, score table or experiment logs. Use for matched model comparisons, benchmark reproduction and deciding whether a reported gain survives a change in evaluation. Includes a local checker for paired mean scores.
---

# Replay a benchmark claim

Start with the decision that would change, the exact quoted claim and its evidence. A small negative reproduction can be more useful than another leaderboard table.

1. Recover the original metric from the official scorer. Pin revision, cohort, split, label budget, units, rounding, sign and comparator. Mark any difference you cannot remove. An aggregate in a paper without rows can be checked arithmetically but cannot support a paired comparison.
2. For a new test, fix the minimum useful improvement and register the expected population from a source independent of the prediction logs. Freeze model outputs and dependencies before revealing labels. For a retrospective check, record previous exposure and reconstruct the protocol without implying a blind test. A digest detects drift only relative to a trusted copy.
3. Join on stable case IDs and report missing, duplicated or invalid cases before computing a score. Keep shared seeds, time cutoffs and budgets aligned. Check that the proposed feature was actually active. Compare against the strongest compatible public reference and show a simple control.
4. Recompute the exact published statistic. For a decision based on mean per-case scores use the helper below. For ratios of means, corpus F1, ranking metrics or other nonlinear scores, recompute the complete statistic inside each resample. Use a time-aware design for dependent sequences. Never silently substitute the helper's mean.
5. Look for the smallest supported counterexample. Inspect a reversing group, a denied action or a timestamp that changes the decision. Retest after correcting a demonstrated fault and preserve the earlier result. Use a separate clean run to verify the scorer and record what remains unverified.

## Local checker

Use Python 3.10 or newer. Resolve the script relative to this skill. Create a two-column CSV with header `id,group` and a four-column CSV with header `id,group,baseline,candidate`. Use one row per case and the same group for dependent cases such as all turns in a conversation. Scores must be finite. IDs and groups are case-sensitive, with no surrounding whitespace. File order can differ.

```sh
python3 scripts/replay.py freeze cohort.csv plan.json --metric MAE --direction lower --minimum 0.01
python3 scripts/replay.py check plan.json pairs.csv --require-gain
```

The gain is positive in the desired direction and uses absolute metric units. The point estimate weights rows equally. Each of 2,000 seeded paired bootstrap draws samples whole groups with replacement and keeps all their rows. The interval is descriptive and assumes exchangeable groups. Each group is also removed once to see if its removal reverses the strict threshold decision. Use `--show-ids` only for a local diagnostic when identifiers are suitable for display.

A gain must strictly exceed the minimum. The helper returns `below_gate` if it does not, `sensitive` if deleting a group overturns a pass, and `uncertain` if fewer than ten groups or the interval prevents support. The conservative `supported` label requires all three checks. Ten groups is a screening convention, never a guarantee of statistical power. With one group neither an interval nor a deletion test is possible. Invalid inputs exit 2. With `--require-gain`, any verdict except `supported` exits 1. Otherwise a valid report exits 0.

## Hand off

Lead with the measured before and after, the test population and the action the evidence supports. Include the source, command, hashes, failures and scope limits. Separate a builder-run replay, hosted rerun, official score and independent adoption. Keep raw client inputs and identifying examples local unless their release is authorized.
