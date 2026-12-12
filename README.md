# Proof Replay

[![Reproduce](https://github.com/Arnav66692/proof-replay/actions/workflows/check.yml/badge.svg)](https://github.com/Arnav66692/proof-replay/actions/workflows/check.yml)

Check a forecast, a model update or a recorded agent action before relying on it. Each tool accepts local files, has an offline failure example and returns a nonzero exit status when a check fails. The tools use the Python standard library. The model experiments have separate dependencies.

## What the public comparisons show

| Evaluation | Measured result | Limits |
|---|---|---|
| [M4 Quarterly Finance](quarterly/) · 5,305 series | Overall weighted average error **0.85480** versus Theta 0.91871 and Naive2 1.00000. Lower is better. | Entry 118 did better at 0.84756. Finance is a subgroup. |
| [All M4 Quarterly](quarterly/scores.json) · 192,000 forecasts | **0.85227** versus Theta 0.91741. The same six of seven reference methods lost on both populations. | Entry 118 scored 0.84719. This includes the finance series. |
| [UCI handwritten digits](digit-check/) · 1,797 examples | **99.11%** versus 98.00% for published and rerun nearest neighbor. Errors fell from 36 to 16. | 26 corrected and six newly wrong. The test has 13 writers. |

Both comparisons are retrospective. We published the [quarterly forecasts](https://github.com/Arnav66692/proof-replay/commit/fc27ed77c675dd6ad2ba05cad45ae9bf2a0cbcf5) and [classifier choice](https://github.com/Arnav66692/proof-replay/commit/ab6ecacbda5b1ce8b655cced818ca9484bac5dbb) before their scoring runs. The [hosted rerun](https://github.com/Arnav66692/proof-replay/actions/runs/48946997581) reproduced the quarterly scores with Python and R, refit the digit classifier and checked two operational simulations. No official contest placement or independent adoption is claimed.

## Choose a check

| Skill | When to run it | Evidence |
|---|---|---|
| [Replay a claim](skills/replay-claim/) | Before accepting a reported gain, verify matched IDs and ask which group could overturn it. | [24,000 series versus Theta](quarterly/paired.json) and a [counterexample](examples/) |
| [Forecast audit](forecast-audit/) | Before trusting a backtest, find the first unavailable input and rescore the corrected windows. | Both models caught [369 injected timing faults](forecast-audit/evidence.json) and accepted 855 clean controls each. Persistence decisions changed 71 times. |
| [Action replay](action-replay/) | After changing an agent SDK, replay explicit approvals and retries without executing tools. | [192 simulations](action-replay/evidence/paired.json) retained all permitted attempts with zero duplicate effects. Inferring approvals from text failed to match any of [229 public proposals](action-replay/REPRODUCE.md#recorded-calls). Use explicit approvals. |
| [Bundle rollback](bundle-rollback/) | Rehearse restoring a tested stack of model patches after a local writer exits. | [Nine interrupted reads](bundle-rollback/results.json) exposed zero unapproved bundles, versus three partial stacks using loose files. |

Use Python 3.12 for all four. The tools run directly from a checkout. To install as agent skills, copy the folders containing SKILL.md into your skills directory. The three project folders include tests and reproduction notes. Bundle rollback needs a local POSIX filesystem and its cross-runtime tests use Node.js.

## Try the benchmark skill


Run this from the repository root with Python 3.10 or newer. It uses the standard library.

```sh
python3 skills/replay-claim/scripts/replay.py check examples/plan.json examples/pairs.csv --show-ids
python3 -m unittest discover -s tests
```

In the four-case example, mean absolute error falls from 6.0 to 4.5. Remove the north group and the candidate loses 5.67 to 4.0. The command identifies that group. Add `--require-gain` for a CI check that exits 1 on this fragile result.

For your own data, first save `id,group` from a trusted evaluation list. Use related cases in the same group. Then export the scores in `id,group,baseline,candidate` order.

```sh
python3 skills/replay-claim/scripts/replay.py freeze cohort.csv my-plan.json --metric MAE --direction lower --minimum 0.01
python3 skills/replay-claim/scripts/replay.py check my-plan.json pairs.csv --require-gain
```

The [skill](skills/replay-claim/SKILL.md) explains the strict thresholds, limitations and workflow for nonlinear scores. Install by copying the `skills/replay-claim` folder into your agent's skills directory. The example is synthetic.

## Independent verification

AI assisted implementation, testing and documentation. Dataset sources, terms and scope are recorded in each experiment plan. Hosted checks are builder-run reproductions. To document an independent rerun, use the [report template](.github/ISSUE_TEMPLATE/reproduction.md) with a public or synthetic example. Keep private inputs local.
