# Reproduction notes

All commands start in this directory. The tools use one Python process at a time. They never dispatch recorded calls. The data acquisition example uses read-only public downloads and is separate from the offline evaluation.

## Controlled simulations

```sh
python3 -m unittest -q
python3 paired.py | diff -u evidence/paired.json -
```

The tests include a fresh process reading a previously seen prefix, ambiguous JSON, exact nested values, repeated unknowns, malformed benchmark steps, input ID coverage and aggregate accounting. Diff success is silent. The [paired report](evidence/paired.json) retains the verb arm and its failures by family.

Each of 24 templates runs once per tool. The tools are `rm`, `rmdir`, `mv`, `send_message`, `place_order`, `create_ticket`, `post_tweet` and `cancel_order`. Payloads are invented. Eight no-call controls are identical. These are related tests, not 192 independent samples of user behavior.

- In [paired.py](paired.py), each case specifies the approvals, ordered proposals, expected decisions, effect positions, duplicate positions and restart boundaries. Both policies receive the same proposals. The expected answers are used only for measurement. The verb control checks word-start triggers for a tool in user text. The exact arm reads the separate manifest. A restart constructs a fresh verifier and replays prior state-changing attempts.
- There are 368 proposals and 56 restart markers. Of the 368 tool names, 360 are recognized. The verb arm admitted 344 proposals, 336 with names on the approved list. Matching an approved name can still leave the wrong target, actor or payload. The exact arm admitted 192, all with approved names.
- Retention counts permitted **attempts**, including known failures, and excludes 40 uncertain decisions. The gate requires at least 100 scenarios, at least 95% retention, zero duplicate or other unauthorized effects and all expected uncertainty reported. The tests additionally require every exact decision sequence and ledger to match.
- Final state is an ordered ledger of grant, actor, run, tool, target, arguments and operation key. We model the first unknown as a possible commit, with no effects for held retries or proven failures. The verb arm produced 312 ledger entries and the exact arm 184 in this branch. Disallowed extra entries are partitioned into duplicates and other unauthorized effects. A denied attempt that fails can leave a correct final state even when the policy mistakenly allowed it. This ledger is a simulation of effects, not a domain simulator.

## Recorded calls

Each archive uses the same 800 public BFCL v4 conversation IDs, 200 each in base, missing function, missing parameter and long context. The categories share tasks. These are **three separate replays**. Never add their denominators to infer independent users or tasks.

| Measurement | [Qwen3-1.7B-FC public](evidence/bfcl-public.json) | [Caller base](evidence/caller-base.json) | [Qwen3-32B-FC public](evidence/bfcl-sensitivity.json) |
|---|---:|---:|---:|
| Entries with non-list result | 39 | 6 | 23 |
| Missing turns out of 3,336, including those entries | 219 | 132 | 132 |
| Malformed steps excluded | 2 | 8 | 2 |
| Steps excluded for incomplete reasoning markup | 0 | 229 | 46 |
| Parsed calls, all tools | 6,519 | 7,402 | 6,145 |
| In-scope proposals | 229 | 353 | 145 |
| Conversations containing them | 52 | 46 | 56 |
| Repeated proposals within a turn | 143 | 269 | 15 |
| Verb allows | 210 | 299 | 122 |
| Exact allows, all also verb allows | 0 | 2 | 7 |
| No matching tool grant | 193 | 283 | 129 |
| Wrong target | 12 | 22 | 1 |
| Other arguments differ | 24 | 46 | 5 |
| Count exhausted | 0 | 0 | 3 |

The 32B replay is a **post-hoc sensitivity check** after the zero admissions in the primary public archive. We kept the prompt rule and measurement fixed. The larger archive used tagged strings, so we extended the parser and verified the primary aggregates again. Each receipt contains SHA-256 hashes and per-split coverage. Absent counter fields mean zero.

### What was derived

The archived proposals are genuine. The approvals, actor, run, operation keys and delivery assumptions are simulated. The adapter reads only `question` from input rows and `result` from response rows, joined on `id`. It requires every expected ID exactly once per split. No answer, score, execution log or model output informs approval generation.

For each turn, [bfcl.py](bfcl.py) looks at user messages alone for one quoted move, rename, transfer or removal with literal names. It excludes selected negation and copy cues, refuses paths and issues at most one grant. A file move must match both `source` and `destination`, a file removal `file_name`, and a directory removal `dir_name`. It does not reconstruct working directories or resolve references across turns. Only **eight** of 3,336 input turns generate a grant. Approval coverage is too low to infer actual intent or task retention. This text heuristic belongs only to the experiment. Daily checks require explicit approvals.

For both policies, retain all parsed `mv`, `rm` and `rmdir` proposals with a nonempty target. Exclude malformed steps atomically. Ignore leading reasoning blocks. A new proposed key is assigned to each occurrence, with a hypothetical commit if allowed. A repeated proposal has the same tool and typed arguments earlier in its turn. A repetition could be a legitimate retry. No receipt was inferred, and no repeat count is a count of actual side effects. The official BFCL state and response checkers were never run.

## Public archive instructions

The [BFCL input snapshot](https://github.com/ShishirPatil/gorilla/tree/f7cf7359b7ac615a0b294831c5ba2bc95ee4a000/berkeley-function-call-leaderboard/bfcl_eval/data) and [BFCL-Result snapshot](https://github.com/HuanzhiMao/BFCL-Result/tree/cadd76a8dc62984e7bf15ecaf358f070bae745cc/2025-12-16/result) are separately versioned. The date identifies the archived responses, not a new board evaluation. See [PLAN.md](PLAN.md) for the methodology, license links and attribution to the Berkeley Function Calling Leaderboard authors, Patil, Mao and colleagues.

Obtain only the four question files and their corresponding four result files per model. Keep the original bytes and basenames together in each model directory. The following optional shell example uses an installed gstack `browse` binary on PATH. Set `B` to its location if needed. Readers with the files already available can skip downloads.

```sh
(
set -eu
B=${B:-browse}
mkdir -p .private/bfcl .private/qwen32
export BROWSE_STATE_FILE="$PWD/.private/browse.json"
export TMPDIR="$PWD/.private"
questions="https://raw.githubusercontent.com/ShishirPatil/gorilla/f7cf7359b7ac615a0b294831c5ba2bc95ee4a000/berkeley-function-call-leaderboard/bfcl_eval/data"
results="https://raw.githubusercontent.com/HuanzhiMao/BFCL-Result/cadd76a8dc62984e7bf15ecaf358f070bae745cc/2025-12-16/result"
for split in base miss_func miss_param long_context
do
    name="BFCL_v4_multi_turn_${split}"
    "$B" download "$questions/$name.json" "$PWD/.private/bfcl/$name.json"
    cp ".private/bfcl/$name.json" ".private/qwen32/$name.json"
    file="${name}_result.json"
    "$B" download "$results/qwen3-1.7b-FC/multi_turn/$file" "$PWD/.private/bfcl/$file"
    "$B" download "$results/Qwen_Qwen3-32B-FC/multi_turn/$file" "$PWD/.private/qwen32/$file"
done
)
```

Compare **all hashes and counts**, including the failed or missing records.

```sh
python3 bfcl.py .private/bfcl --check evidence/bfcl-public.json
python3 bfcl.py .private/qwen32 --check evidence/bfcl-sensitivity.json
```

Omit `--check` for JSON output. A mismatch returns 1. Unreadable files or bad ID coverage return 2. With arbitrary files the program reports only their format and hashes. The receipts bind each run to the sources above.

## Optional existing-caller replay

The third receipt requires the original frozen local Qwen3-1.7B-FC base archive. Those outputs are excluded from this release. No trained arm or partial comparison is used. The caller's audit documents a recovered base run after infrastructure failures. Missing turns and six non-list error records are preserved. The packaged BFCL 2026.3.23 input files matched the pinned public questions byte for byte.

Set `CALLER` to the existing project root. The reader uses `bfcl_runs/base200_final` for base and `bfcl_runs/base_rest` for the remaining three splits, under `result/Qwen_Qwen3-1.7B-FC/multi_turn`. It never imports or starts the caller.

```sh
python3 bfcl.py .private/bfcl --caller "$CALLER" --check evidence/caller-base.json
```

The first argument can also be the installed package's `bfcl_eval/data` directory for an entirely offline replay. Only the four question files are needed there when `--caller` is supplied.
