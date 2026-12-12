# Status · 2026-12-11

**Local reproduction complete.** [Run the CLI](README.md) or [inspect aggregate evidence](evidence.json). The data and injected faults are separate. No contest submission, deployment or outside adoption.

## Checks

- 13 offline tests passed on CPython 3.12.13 and 3.14.7. Both interpreters reproduced the aggregate JSON. A modified input fails the SHA-256 check before parsing.
- Four replays covered clean and seeded data for persistence and a 22-observation mean. Each used the same 1,224 forecast keys. An exhaustive selector independently checked 56,304 repaired ID positions across these runs. There were zero row-ID disagreements, false accepts or false rejects. Diagnoses matched the programmed fault schedule.
- Both seeded runs detected 369 of 369 defective forecasts and passed 855 controls each. The clean runs passed all 1,224 forecasts each. The release simulation changed 71 threshold decisions for persistence and zero for the moving mean. The exploratory RMSE comparison changed model choice.
- Exported all four traces, then ran them through the file CLI. Exit codes, pair counts and corrected metrics matched. Synthetic tests cover a valid correction, wrong group even with equal values, exact and as-of joins, timezone offsets, unknown times, incomplete windows, duplicates, reordered releases, age boundaries and future reads. An additional randomized fixture compares 720 lookups to exhaustive history selection.

## Local measurements

Median of three serial runs on CPython 3.14.7. The file CLI includes process startup and CSV parsing. Stage timings come from the separate in-memory benchmark after trace construction. Verification includes key hashing, exhaustive lookup and an EWMA replay. The complete offline benchmark with verification took 0.752 seconds median. These are local timings, with no network time or accelerator.

| Replay | File CLI, seconds | Validation, ms | Scoring, ms | Verification, ms |
|---|---:|---:|---:|---:|
| Clean persistence | 0.110 | 12.79 | 1.30 | 119.49 |
| Clean mean22 | 0.127 | 21.20 | 5.19 | 124.84 |
| Seeded persistence | 0.112 | 13.38 | 3.91 | 124.39 |
| Seeded mean22 | 0.136 | 21.06 | 7.57 | 141.72 |

## Work log and limitations

1. Checked the UCI record, metadata, source workbook labels, CC BY terms and the published variance rule. Froze [PLAN.md](PLAN.md) before scoring. Corrected a hand count of the schedule from 378 to 369 before the first run, keeping the original schedule.
2. Built the file CLI. The clean example passed and the flawed example returned exit 1 with a first bad source and changed decision.
3. The first benchmark detected all 369 faulty forecasts but labeled 126 late rows in the rolling model as lag mismatches. One unavailable input shifts every slot. The report now prioritizes the directly invalid ID and retains all slot mismatches in detailed JSON. Initial pooled clean RMSEs and decision counts were unchanged. A separate parser check found malformed timezone offsets could be normalized. Both failures have regression tests.
4. Added the exploratory comparison against EWMA under the same delays after seeing the initial numbers. It is separate from the frozen threshold test. Rechecked the aggregate evidence and private file replays.

Real publication times, historical vintages and independent pipeline logs remain unavailable. This validates replay behavior on specified cases. It cannot estimate real defect prevalence or operational savings. The remaining evidence gap is a repeat run on an independent, instrumented pipeline.
