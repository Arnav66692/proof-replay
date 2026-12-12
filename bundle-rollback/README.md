# Atomic model rollback

**A crash after deleting patch A left patch B running alone with the base.** On 1,797 held-out handwritten digits, that combination got 1,463 right. At the same interruption point the bundle reader kept the approved full stack, which got 1,646 right. Retrying the rollback restored the approved base in both cases, with 1,643 right.

`bundle.py` is a small local utility for model engineers. It stores the exact base and ordered patch bytes, an evaluation receipt and a link to the previous approved release. A reader takes one snapshot. It either gets a verified stack or an error.

## Run in a clean directory

Use Python 3.10+ on a local POSIX filesystem. The benchmark and two interoperability tests also need Node.js 18+. There are no package installs, network calls or GPU requirements in the code. Run the commands from this directory.

```sh
python3 -B -m unittest -v
python3 -B bundle.py --help
```

Download the [official UCI archive](https://archive.ics.uci.edu/static/public/80/optical+recognition+of+handwritten+digits.zip) as `digits.zip` without extracting it. For the complete replay run

```sh
python3 -B benchmark.py digits.zip --check results.json
```

The command checks the archive and member hashes, fits the model, evaluates only on the approval subset, runs the interruption trials and prints aggregate JSON. It exits nonzero on a failed gate or any mismatch with [the saved results](results.json). To make a fresh report, omit `--check results.json` and redirect stdout to a new file. Tests and replay create disposable subdirectories under the working directory.

## Use your own files

Your evaluator must test the exact stack being released. Save the output of `fingerprint` at evaluation time. Each patch also needs the fingerprint of the ordered stack on which it was built. Keep those parent IDs with the patch artifacts.

```sh
python3 -B bundle.py fingerprint base.bin
python3 -B bundle.py fingerprint base.bin A.bin
python3 -B bundle.py fingerprint base.bin A.bin B.bin
```

The evaluator writes one UTF-8 JSON receipt per candidate with exactly four fields. This example is the full model's measured validation receipt from this benchmark. Use the ID, stack hash, decision and measurements from your own evaluator for your files.

```json
{
  "id": "optdigits-v1-base+A+B",
  "stack": "2f565ae99b2dc4e7a771a4ed9df8e9c5767ebe4605e938e0a76aeea737daca29",
  "approved": true,
  "metrics": {"correct": 711, "count": 765}
}
```

Assume `base.json` and `full.json` are your receipts. Set `A_PARENT` and `B_PARENT` to the recorded parent IDs for A and B. Use a new store for the first release. Save the release ID printed by each successful pack.

```sh
set -eu
store=$(mktemp -d ./.models.XXXXXXXX)
old=$(python3 -B bundle.py pack "$store" base.bin base.json)
python3 -B bundle.py activate "$store" "$old"

new=$(python3 -B bundle.py pack "$store" base.bin full.json \
  --patch "$A_PARENT" A.bin --patch "$B_PARENT" B.bin)
python3 -B bundle.py show "$store" "$new"
python3 -B bundle.py activate "$store" "$new"
python3 -B bundle.py show "$store"

# To roll back, supply the ID being withdrawn. The same command is safe to retry.
python3 -B bundle.py rollback "$store" "$new"
```

For a runnable example using synthetic files, run `python3 -B -m unittest -v test_bundle.StoreTest.test_own_files_cli`. It exercises packaging, reading, activation, rollback and denial in separate processes.

### Load once per model switch

Pass bytes from a single verified read to your runtime. Avoid separate file lookups between layers. Inside Python use

```python
from bundle import load

metadata, components = load(store_path)
base, *ordered_patches = components
evaluation_id = metadata["evaluation"]["id"]
```

Other runtimes can consume `python3 -B bundle.py read STORE` as one JSON document with base64 data. Check the exit status before using stdout. The output contains model bytes. Keep it private. For a metadata-only check, `show STORE` verifies the active release and `show STORE ID` verifies a supplied release.

The stack ID is SHA-256 of the compact JSON array of component SHA-256 hex digests in order, beginning with the base. The **release ID** hashes the whole stored document, including the evaluation and previous release ID. Use a stack ID for dependencies and a release ID for activation or rollback.

### Recovery and limits

* A writer takes an advisory lock, verifies the target and predecessor, then replaces `HEAD` with a single same-directory rename. Pending files are ignored. The immutable releases stay in `STORE/releases/`. Keep the whole directory when moving or backing up a store.
* After an interrupted command, run `show STORE` and retry the original command with its original ID. A stale staged release fails if the active predecessor changed. Pack again against the intended predecessor. A damaged or missing release fails closed. Restore damaged files from a trusted backup. There is no automatic history pruning.
* The tool trusts your evaluator and local writers. It verifies receipt binding and the explicit approval decision. It cannot authenticate the evaluator, establish that a claimed test actually ran, or check model compatibility outside the supplied bytes. Include any required configuration or tokenizer in those bytes.
* Intended for small artifacts that fit in memory. Base64 adds roughly a third to stored component size. Each release retains a full copy. Process interruption is the tested failure model. Power loss, network filesystems, distributed rollout and a server's in-memory hot swap are outside this pilot.

## What the comparison measured

The [frozen plan](PLAN.md) specifies the split, classifier, threshold and schedule. A ten-class integer perceptron used 3,058 fitting rows. The first epoch produced the base. The next two produced additive deltas A and B. B learned with A present. Only the base and the full stack were submitted to the local approval check. They passed the fixed 80% floor with 708 and 711 correct out of 765 respectively. No test labels entered the approval decision.

| Restart observation | Loose files | Atomic bundle |
|---|---:|---:|
| Approved stack | 6/9 | 9/9 |
| Unapproved stack | 3/9 | 0/9 |
| Unreadable | 0/9 | 0/9 |
| Unavailable with an exact approval allowlist | 3/9 | 0/9 |
| Intended target after retry | 9/9 | 9/9 |
| Uninterrupted controls reaching target | 3/3 | 3/3 |

Both methods received the same model bytes. Installation adds A then B. Rollback tries both deletion orders. Each schedule uses a new store for each of three abrupt writer exits and one uninterrupted control. The middle exit falls between individually atomic loose-file changes or immediately before replacing the bundle pointer. The other exits occur before any change and just after the last visible change. The two rollback orders repeat the same atomic operation. These are deliberately selected boundaries, so the fractions cannot estimate production incident rates.

A fresh Node process independently reads the disk state, verifies the bundle and computes integer predictions. Python also reads from disk and checks every prediction. Both agreed on all **7,188 state–row pairs** across four states and the same 1,797 test examples. The strict loose-file check rejects any observed fingerprint outside the two approved ones before permissive scoring. It represents a reader with an allowlist and no cached copy.

| Test stack | Correct | Accuracy | Changed vs base | Lost vs base | Gained vs base |
|---|---:|---:|---:|---:|---:|
| Approved base | 1,643 | 91.43% | 0 | 0 | 0 |
| Base + A | 1,642 | 91.37% | 156 | 71 | 70 |
| Base + B | 1,463 | 81.41% | 266 | 209 | 29 |
| Approved base + A + B | 1,646 | 91.60% | 124 | 51 | 54 |

Removing B first nearly preserved the total correct count, yet changed 156 labels. Removing A first cost **180 net correct answers** relative to the intended rollback target. Against the full stack it lost 197 correct answers and gained 14. Changed predictions also include wrong-to-wrong switches. These numbers describe one real dataset and a constructed local interruption.

**Data credit.** E. Alpaydin and C. Kaynak (1998), [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We partitioned training rows and derived weights, predictions and aggregate scores. The public file list excludes source rows and weights. AI assisted with implementation, review and writing. See [status and limits](STATUS.md) and [the release list](PUBLIC_FILES.txt).

The Node script is a second reader for the canonical releases generated by this benchmark. Its JSON decoder accepts a broader set of encodings than the Python loader. Use the Python loader for validation of your own releases. Cross-runtime agreement refers to the supplied replay only.
