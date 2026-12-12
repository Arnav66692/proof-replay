---
name: forecast-audit
description: Check whether a forecast backtest consumed late, future or revised observations. Use with logged input IDs and release timestamps to recover the first invalid source and rescore matched persistence or trailing-mean forecasts.
---

# Audit forecast inputs

Recover the information boundary first. Which timestamp represents arrival at the actual consumer? Never substitute observation time, an exchange timestamp or the final historical file for an unknown arrival. Separate genuine logs and assumed clocks. Keep source IDs for each revision.

For persistence and trailing means, run the included `audit.py` with Python 3.11 or newer. Resolve script paths relative to this folder. Compare headers with the [example sources](examples/sources.csv) and [example trace](examples/denied.csv). The [file contract](README.md#audit-your-files) explains observation age, exact versus as-of matching, release order and version selection.

```sh
python3 audit.py sources.csv forecasts.csv --model mean22 --text
```

Use `--details` instead of `--text` for individual discrepancies in JSON. Exit 0 means the logged windows matched, 1 means at least one failed, and 2 indicates invalid inputs. Preserve the earliest bad record and the first changed decision. Show the logged and eligible IDs, paired errors, excluded forecasts and changes in review status. Check a clean control and a known late revision before trusting a new importer.

For a trained model, reconstruct the eligible inputs and rerun its frozen prediction function. A persistence score cannot stand in for a trained model score. Without logged inputs or a point-in-time source, explain the missing evidence and limit any test to a labeled simulation. Do not infer trading performance from a corrected forecast error.
