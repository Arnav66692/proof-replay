---
name: bundle-rollback
description: Rehearse and verify rollback of a local model bundle with ordered dependent patches, an evaluation receipt and a prior approved release. Use when a model update or retry might expose an untested partial stack.
---

# Rehearse a model rollback

Read the model stack in evaluation order. Identify the source release, previous known-good release, each parent fingerprint and the evaluator's independent approval. Check all configuration that can change behavior, including tokenizer and feature definitions. A digest identifies bytes and cannot establish that the evaluator actually ran.

Use Python 3.10+ on a local POSIX filesystem with the included `bundle.py`. Resolve paths relative to this folder. Inspect an existing store with `python3 bundle.py show STORE`. Avoid printing `read` output because it includes complete model bytes.

For a rehearsal, use a new disposable store and follow the [own-file commands](README.md#use-your-own-files). Fingerprint the base plus patches in order, then pack only against the corresponding evaluation. Activate the approved base in the rehearsal before packing its successor. Reopen in a fresh process after each change and compare the reported hashes. For a rollback, pass the exact **source** release ID, then retry with that same ID and verify the predecessor is unchanged. A wrong parent, missing approval or denied evaluation must fail.

For the included interruption test, run `python3 -B -m unittest -v` in this folder with Node 18+ installed. Report which combinations were visible and any unavailable reads separately. A rehearsal never authorizes a live deployment. Scope claims to local, cooperating writers and the supplied release format.
