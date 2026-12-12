# Status on 2026-12-11

**Local pilot implemented.** The [plan](PLAN.md) preceded fitting and scoring. [Instructions](README.md) and [aggregate evidence](results.json) cover the command-line utility and local replay. The pilot ran locally. No contest submission, production deployment or external operator trial took place.

## Acceptance checks

| Check | Observed result | Evidence |
|---|---|---|
| Approve exact base and complete update at 80% or better | 708/765 and 711/765 | [Evaluation receipts](results.json) |
| Hide all partial bundles on process restart | 9/9 approved, zero unavailable | [Restart matrix](results.json) |
| Preserve a meaningful baseline | 3/9 interrupted loose reads were partial, including both rollback orders | [Replay](benchmark.py) |
| Accept legal changes and restore approved state | 3/3 clean controls per method, 9/9 successful retries per method | [Control and recovery counts](results.json) |
| Change a correctness decision | Base+B lost 209 and gained 29 versus base | [Paired counts](results.json) |
| Check a second runtime | Python and Node agreed on 7,188 state–row pairs | [Node reader](reader.mjs) and [model](digits.py) |
| Deny wrong order, missing dependencies, stale receipts, denied releases and damaged bytes | 19 tests passed overall, including negative tests and the own-file CLI | [Tests](test_bundle.py) |

## Run history and limitations

The first replay and a repeat matched byte for byte. A reporting review then separated incomplete writer trials from unavailable reads, retained unknown readable fingerprints and clarified the unit of cross-runtime agreement. The final replay preserved all scores, hashes and visible states. Two extra failure tests cover the reporting changes. The reference system used Python 3.14.7 and Node 26.13.0 on macOS arm64, with one writer or inference subprocess at a time.

A retry after an unacknowledged rollback could have moved back twice in the initial design. The CLI now requires the source release ID. A three-release regression test kills the writer after the rename and confirms a retry remains at the intended predecessor.

The original Tier 1 priority estimate was 21/25. Its five ratings were external demand 3, direct evidence 5, reuse potential 5, speed to a free test 3 and fit 5. Those were planning judgments. This pilot adds a second implementation and local interruption measurements. It establishes neither external adoption nor time savings. An independent operator, other model types and a production runtime remain untested.

## Clean-copy verification

A copy built from the 11 entries of [PUBLIC_FILES.txt](PUBLIC_FILES.txt) passed all 19 tests and the full replay using a separately supplied, hash-checked UCI archive. The generated JSON matched [results.json](results.json) byte for byte, SHA-256 `690486f6d4ccfed82f50c62c01335c571c62333cc163da167828c7d54f2ffa16`. No source data, weights or per-row predictions are included.
