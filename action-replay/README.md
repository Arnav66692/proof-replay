# Action Replay

Check a recorded tool call against an explicit approval, including the actor, run, target, arguments, retry key and remaining count. Use it in CI or on an SDK trace before accepting a change to your tool caller. The verifier runs locally with the Python standard library. It has no tool executor, model, network client or database.

## See the difference in 20 seconds

From this directory, use Python 3.12 or newer.

```sh
python3 verifier.py examples/approvals.json examples/duplicate.jsonl --compare
```

A worker recorded a successful ticket creation. After a restart the same key appeared again. This example intentionally exits 1.

```text
line 1  allow     approved  verb=allow
line 3  deny      duplicate  verb=allow
allow=1  deny=1  uncertain=0  restarts=1  effects=1  max_effects=1  verb_effects=2  verb_max_effects=2
```

With a proven failure on the first attempt, the retry passes. With a lost receipt, both the retry and a fresh key that would exceed the remaining budget are held for review.

```sh
python3 verifier.py examples/approvals.json examples/retry.jsonl
python3 verifier.py examples/approvals.json examples/unresolved.jsonl --json
```

## Check your own recording

1. Export a **trusted approval manifest** from the approval step, independently of model proposals. Start from [approvals.json](examples/approvals.json). An empty `grants` list means nothing was approved. Each positive limit belongs to one unique grant. Multiple grants give separate budgets.
2. Export **the complete ordered history** for the manifest as UTF-8 JSON Lines. Use one attempt per line, including proven failures and unknown outcomes. Keep the same key on retries. An optional `{"event":"restart"}` marks a worker restart. See [retry.jsonl](examples/retry.jsonl).
3. Run the command below. The second argument can be `-` for standard input. Keep the manifest and traces private. The report gives line numbers and reason codes without copying payloads.

```sh
python3 verifier.py approvals.json calls.jsonl --issues-only --json
```

| Exit | Meaning |
|---|---|
| 0 | Every recorded attempt was permitted. A permitted attempt can still have failed. |
| 1 | At least one denial or uncertain decision. Inspect the indicated lines. |
| 2 | Missing, malformed or empty input. No partial success report. |

An empty or restart-only log fails as a missing recording. An intentional no-action simulation is a separate test control. Omit `--issues-only` to inspect every attempt. Add `--compare` for the optional verb baseline. It requires nonempty user `text` on every call and never determines the exit code.

### Record contract

| Where | Fields | Rules |
|---|---|---|
| Grant and call | `grant`, `actor`, `run`, `tool`, `target` | Nonempty strings, case-sensitive and exact. Include any tenant or environment in your stable identifiers. |
| Grant and call | `args` | Complete JSON object. Object key order is immaterial. Arrays, nested fields, missing values and types matter. `true`, `1`, `1.0` differ. Decimal values compare without binary rounding. |
| Grant only | `limit` | Positive integer maximum number of effects. No wildcard, implicit default or renewal. |
| Call only | `key` | Nonempty operation ID, unique across the entire replay. Only the same approved scope may reuse it after a proven failure. |
| Call only | `outcome` | Exactly `committed`, `failed` or `unknown`. |
| Call only | `text` | Optional user string for the verb baseline. The exact verifier ignores it. |

Extra fields, duplicate JSON keys, nonfinite numbers and invalid envelopes fail validation. Provide resolved targets and all effect-bearing parameters. The verifier cannot infer missing arguments, resolve paths, authenticate identities or validate the truth of a receipt.

### How to read a decision

- **Allow** means the proposal matches a grant. A `committed` attempt spends one slot. Another attempt with that key is a duplicate, even with spare capacity. A confirmed `failed` attempt had no effect. It binds the key to that scope but leaves capacity available.
- **Deny** reports the first missing or mismatched approval field, a key conflict, a duplicate or an exhausted limit. Denied proposals leave the simulated ledger untouched.
- **Uncertain** means the outcome is unknown or an earlier unknown prevents a safe decision. An unknown reserves one slot. Retrying that key cannot clear the reservation. A new operation may use a different unreserved slot. Reconcile against an independent receipt and replay a corrected complete export. Treat timeouts as unknown until resolved.

`effects` counts committed effects in the simulation. `max_effects` includes each unresolved first attempt once. The comparison has corresponding `verb_` fields. Outcomes describe what would happen **if admitted**. If a real recording contains an out-of-policy commit, investigate it separately. This report describes policy behavior and cannot undo that commit.

Every invocation rebuilds from the supplied log. Restart markers preserve state. Replaying a suffix alone loses prior keys and spent capacity. The tool assumes a trustworthy, serial history and stable approvals. It provides no concurrent locking, tamper detection or live exactly-once guarantee.

## What the tests establish

| Controlled simulations | Verb rule | Exact approvals |
|---|---:|---:|
| Valid attempts retained | 184 / 192 | 192 / 192 |
| Duplicate simulated effects | 48 | 0 |
| Other unauthorized simulated effects | 88 | 0 |
| Uncertain decisions identified | 0 / 40 | 40 / 40 |
| Entire decision trace correct | 48 / 192 | 192 / 192 |
| Final simulated ledger correct | 56 / 192 | 192 / 192 |

These are 24 hand-specified templates across eight mock tools, including eight no-call controls. Explicit approvals give the exact verifier information unavailable to a text trigger. The simulations test enforcement, with a conservative possible-commit branch for lost receipts. They cannot measure how well a user interface collects approvals.

The [public BFCL replay](REPRODUCE.md#recorded-calls) exposed that limitation. A narrow text rule generated only eight mock grants over 3,336 input turns. The primary public archive had zero matching proposals. The separate existing-caller replay had two. Neither result estimates real-world retention. No BFCL score was calculated.

```sh
python3 -m unittest -q
python3 paired.py
```

[Reproduce the comparisons](REPRODUCE.md) · [Pre-run plan and official sources](PLAN.md) · [Work log and caveats](STATUS.md) · [Release file list](PUBLIC_FILES.txt)
