# Forecast cutoff audit

Find the first source row a backtest used too early. Replay each forecast with the version available at its cutoff, then compare the errors and review decisions on the same targets.

**Worked example.** A synthetic consumer reads row `a1` at 10:00 UTC. It arrives at 10:01. Using the eligible row `a0` instead changes the forecast from 9 to 2, raises absolute error from 1 to 6 and moves the decision below the review threshold of 5.

## Try it locally

Use Python 3.11+ and the standard library. All commands run from this directory. The examples are synthetic.

```sh
python3 audit.py examples/sources.csv examples/clean.csv --text
python3 audit.py examples/sources.csv examples/denied.csv --text
```

The second command deliberately exits 1. It finds a late release, a future revision and a future observation in chronological order, even though the forecasts are logged in reverse. Omit `--text` for JSON. Add `--details` to JSON output to see every flagged forecast, both ID windows and all mismatched slots.

| Exit | Meaning |
|---|---|
| 0 | All logged IDs matched the eligible history. |
| 1 | At least one forecast failed. Inspect `first_bad` and `first_change`. |
| 2 | Invalid file, timestamp, number, ordering, key or option. No score is issued. |

## Audit your files

Use one pair of UTF-8 CSVs per model. Series may interleave. See [sources](examples/sources.csv) and [forecast log](examples/denied.csv) for complete examples.

| Source column | Meaning |
|---|---|
| `row_id` | Globally unique ID for this version. Reserve the pipe character for separating IDs. |
| `series` | Instrument or sensor key, matched exactly. |
| `observed_at` | When the observation occurred. |
| `available_at` | When this specific version first became usable by the pipeline. |
| `value` | Finite numeric input, in the same units as the target. |

| Forecast column | Meaning |
|---|---|
| `forecast_id` | Globally unique record ID. Each series, cutoff and target combination must also be unique. |
| `series`, `cutoff` | Which series was forecast and when the prediction was made. |
| `as_of` | Optional column. Latest allowed observation time, defaulting to cutoff. |
| `target_at`, `actual` | Later target time and its realized numeric label, used only for scoring. |
| `threshold` | Review when the forecast is greater than or equal to this fixed value. |
| `used_ids` | IDs actually consumed by the model, oldest first, separated by `|`. |

```sh
python3 audit.py sources.csv forecasts.csv --model mean7 --max-age-seconds 864000 --details
```

- Use `persistence` (default) for the last observation. Use `meanN` for the arithmetic mean of the latest N distinct observations, such as `mean7` or `mean22`. Supply exactly N IDs. The CLI reconstructs these rules from logged inputs. Arbitrary trained models and hidden features are outside its scope.
- Supply ISO timestamps with seconds and a known offset, such as `2025-01-01T09:58:00Z` or `2025-01-01T10:58:00+01:00`. Up to six fractional digits are supported. Unknown availability, naive timestamps and `-00:00` fail validation.
- Keep the source file in nondecreasing **release order within each series**. Late older observations are valid. A revision gets a new ID with the same observation time and a later release. Duplicate series/observation/release triples are ambiguous and fail. Forecasts are inspected by cutoff, series and forecast ID.
- At each cutoff, choose the most recently released eligible vintage per observation. `--mode asof` permits observations through `as_of`. `--mode exact` additionally requires the newest observation to equal `as_of`. Release at the cutoff is eligible. `--max-age-seconds` bounds the age of **every** observation from the cutoff, inclusively.
- Direct violations take precedence over slot shifts caused by a missing row. A missing group, unknown ID or incomplete repair window fails the audit. Unscorable forecasts are excluded from **both** error calculations and counted in `excluded`. If no pairs remain, both metrics are null. Equal values cannot excuse an incorrect ID.

Keep your entire vintage history. This tool trusts the supplied timestamps, thresholds, labels and consumed IDs. It cannot infer arrival times from final values or establish which rows an uninstrumented pipeline used.

## Reproduce the public-data result

1. Save the [original UCI 247 CSV](https://archive.ics.uci.edu/static/public/247/data.csv) as `uci.csv` without opening and resaving it. The benchmark checks SHA-256 before parsing. [PLAN.md](PLAN.md) records the digest, date discrepancy, column mapping, method and scoring protocol.
2. Run the offline checks. The benchmark writes Markdown to stdout. Timing and verification messages go to stderr.

```sh
python3 -m unittest -v
python3 benchmark.py uci.csv --verify --timing
python3 benchmark.py uci.csv --aggregate --verify
```

To inspect the same backtests through the own-file CLI, export into a new private directory. The final command should exit 1.

```sh
python3 benchmark.py uci.csv --verify --export-dir replay > report.md
python3 audit.py replay/clean-sources.csv replay/clean-mean22.csv --model mean22 --text
python3 audit.py replay/seeded-sources.csv replay/seeded-persistence.csv --text
```

[Aggregate evidence](evidence.json) includes per-series scores, a hash of matched series/cutoff/target keys and verification counts. Values are rounded to ten decimal places for comparison. The generated report contains individual derived values and stays local.

### Clean panel

[O. Akbilgic (2013), Istanbul Stock Exchange, UCI](https://doi.org/10.24432/C54P4J), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We separated the two ISE columns, scaled each supplied daily change by 100 and squared it. This is a noisy daily variance proxy. The data cover 536 listed dates across nine series. We used the first 400 dates for history and the following 136 for one-step forecasts, updating after each observation. Lower errors are better.

| Forecast | Matched targets | RMSE | MAE |
|---|---:|---:|---:|
| Persistence | 1,224 | 2.765623 | 1.499405 |
| Trailing 22 observations | 1,224 | 1.953368 | **1.190414** |
| EWMA with decay 0.94 | 1,224 | **1.949069** | 1.204343 |

The published comparator is the daily variance recursion in [J.P. Morgan/Reuters, RiskMetrics Technical Document, 4th edition, table 5.9 and eq. 5.30](https://www.msci.com/documents/10199/5915b101-4206-4ba0-aee2-3449d5c7e95a). Initialize with the first proxy, then weight the previous estimate by 0.94 and each new proxy by 0.06. This is a local implementation on shorter histories. UCI specifies no official scoring split. The narrow RMSE difference is descriptive.

### Injected timing defects

UCI supplies dates. **All release clocks, delays, revisions and faulty reads are simulated.** On a separate copy, each model logged 126 future reads, 126 late reads and 117 unavailable revisions. Both audits caught all 369, passed all 855 controls and excluded zero targets. The repaired histories can differ from the clean panel because the injected releases remain delayed.

| Model | Logged RMSE | Repaired RMSE | Logged MAE | Repaired MAE | Review changes |
|---|---:|---:|---:|---:|---:|
| Persistence | 2.639517 | 2.697402 | 1.340352 | 1.474379 | 71 |
| Trailing 22 | 1.946689 | 1.952810 | 1.184358 | 1.188599 | 0 |

At the simulated 2010-08-03 22:00 UTC cutoff, the first offending ID was `BOVESPA-2010-08-04`. The eligible ID was `BOVESPA-2010-08-03`. Persistence absolute error rose from zero to 0.417481. At that same cutoff, the first changed review decision was NIKKEI, from review to skip. Thresholds were fixed at each series' warm-up mean.

**Exploratory model choice.** After seeing the first scores we recomputed EWMA from the available history under the same injected delays. Its RMSE was 1.947147. The logged mean appeared slightly better, while the repaired mean scored worse. This illustrates how a choice could change. It does not establish a production incident, statistical superiority or investment performance.

See [STATUS.md](STATUS.md) for validation, timing and the initial reporting failure. [PUBLIC_FILES.txt](PUBLIC_FILES.txt) is the release allowlist. It excludes benchmark data, exported logs and generated reports.
