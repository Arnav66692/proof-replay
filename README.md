# Proof Replay

Check whether a claimed improvement survives the same cases, groups and scoring rule. This repository contains AI-assisted experiments and tools. The [M4 comparison plan](quarterly/PLAN.md) was published before the forecasts.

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
