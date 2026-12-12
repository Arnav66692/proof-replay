# Status · 2026-12-11

**Offline pilot complete.** A clean copy of the 21 [release files](PUBLIC_FILES.txt) passed 33 tests on Python 3.12.13 and 3.14.7. The paired report matched byte for byte. Both public archives and the existing caller reproduced their input hashes and counts. Downloaded inputs and staging files were removed after verification.

| Gate | Measured result |
|---|---|
| At least 100 paired scenarios | 192 across 24 templates |
| No unauthorized or duplicate simulated effects | 0 of each, versus 88 other unauthorized and 48 duplicates for the verb rule |
| At least 95% valid attempts retained | 192/192 |
| Explicit uncertainty | 40/40 flagged |
| Separate final-state check | 192/192 expected ledgers, versus 56/192 |

## Work log

2026-12-11 · Read the Tier 1 review and original grant rule. Isolated local replay. Checking the public evaluation protocol and usable inputs before implementation.

Read BFCL scoring, update history, contribution rules and licenses. Pinned four public input and four response files privately. Wrote PLAN.md before scoring. The original trained-arm audit remains outside this project.

First offline CLI ran against a proven failure followed by a retry, and a committed duplicate across a restart. Building the paired suite and archive adapter separately.

Initial paired run passed the predeclared bar on 192 scenarios. The public prompt-only replay admitted 0/229 scoped proposals, with just eight mock grants across 3,336 input turns. The caller archive admitted 2/353. These low-coverage results stay visible. They cannot establish real-world retention or safety. Checking known versus possible effects in the own-file report and verifying reproducibility.

Post-hoc sensitivity plan, before inspecting additional responses. Keep the original narrow policy and all exclusions fixed. Run one additional public archive from the same release, Qwen3-32B-FC, to see whether zero exact admissions persist with another caller. Report any outcome separately. No model will be loaded.

The first sensitivity parse classified all 8,910 steps as text or empty. Its archive stores calls as tagged strings. Extended parsing for this representation with identical strict parsing to the caller. Rechecking the original aggregates after the adapter fix.

Sensitivity replay paired 145 operations and admitted seven under the same prompt policy. Three further proposals exceeded an existing grant. Original public aggregates remained byte-identical. No decoded responses or user texts are part of the release.

Added possible-effect upper bounds for lost receipts. Repeated holds create no extra reservation. The aggregate comparison stayed identical. Verified all three hash-and-count receipts, and an intentional cross-archive mismatch returned exit 1. An ambiguous JSON record returned exit 2 with no partial report.

Local baseline check used the eight relevant trigger literals read as syntax from the caller's grant module (SHA-256 `69a10dd8c6483063a8398ec6d951372aa7b357bd1af4bcd09532eb6215797348`). Compared their case-insensitive word-start searches to the standalone function over 192 scenario texts and 3,336 public turn texts. Zero of 28,224 decisions differed. This checks the tested inputs and supported names only. Reproducing that extra comparison requires the original source.

Review found that tag-like text inside a JSON argument could be removed as reasoning markup. Limited stripping to a leading reasoning block and added a literal-argument regression test. All three archive receipts reproduced unchanged.

## Decision

The controlled replay meets the local pilot thresholds. The prompt-derived benchmark policy has very low coverage. Use the manifest checker with independent approval logs. Leave automated intent inference and generalization claims open. No model training, service calls, submission or adoption measurement.
