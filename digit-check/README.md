# Would this classifier upgrade lose correct answers?

On UCI's 1,797 writer-independent test digits, the selected support vector classifier reduced errors **from 36 to 16**. It corrected 26 nearest-neighbor mistakes and introduced six new errors. Both classifiers missed ten digits. An engineer weighing this update should consider the cost of those regressions before deploying it.

| Method | Correct | Accuracy |
|---|---:|---:|
| UCI's published Euclidean 1-nearest-neighbor reference | Reported as a percentage | 98.00% |
| Euclidean 1-nearest-neighbor rerun | 1,761 | 98.00% |
| Support vector classifier trained with half-pixel shifts | 1,781 | 99.11% |

**The frozen accuracy gate passed** by 1.11 percentage points over the rerun. Eleven test examples had equal-distance nearest neighbors, all with matching labels. The descriptive exact paired test gives p = 0.000535 under independent discordant pairs. Test rows came from only 13 writers, with no per-row writer identifiers for a clustered analysis. Treat the gain as a measurement on this public split. It establishes neither field accuracy nor a record among modern classifiers.

[Protocol](PLAN.md) · [Training-only selection](selection.json) · [Public source lock before evaluation](https://github.com/Arnav66692/proof-replay/commit/ab6ecacbda5b1ce8b655cced818ca9484bac5dbb) · [Measured results](results.json)

## Reproduce

Run from this directory with Python 3.12. The tests use synthetic examples and require no data download. The other commands verify the original ZIP and member hashes. The final two lines should produce no differences.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
work=$(mktemp -d)
curl --fail --location --retry 3 'https://archive.ics.uci.edu/static/public/80/optical+recognition+of+handwritten+digits.zip' -o "$work/digits.zip"
python gate.py develop "$work/digits.zip" > "$work/selection.json"
python gate.py evaluate "$work/digits.zip" > "$work/results.json"
diff -u selection.json "$work/selection.json"
diff -u results.json "$work/results.json"
```

## Use a separate dataset

Run `python gate.py custom training.csv holdout.csv` on headerless CSVs. Each row needs 64 row-major integer pixel counts in 0–16, then a class in 0–9. Include all ten classes in training and keep the holdout separate by writer. The command retrains both models and reports paired changes in JSON. It skips the UCI-specific threshold. The distance matrix requires eight bytes per training and holdout pair, so keep the files small.

## What changed

We chose among five options using the last 823 training records for validation. The shifted model and the three-model combination both classified 817 correctly. The shifted model won the predetermined tie-break with 2,897 support vectors versus 5,880. Its radial basis classifier uses C = 10 and gamma = 0.25. Inputs are the original 8×8 pixel counts divided by 16. Each training example also contributes four half-pixel translations, one in each cardinal direction, using bilinear interpolation and zero padding. Evaluation uses the original images. The final classifier was refit on all 3,823 training records with their translated copies.

This retrospective, AI-assisted experiment uses E. Alpaydin and C. Kaynak's [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository, 1998, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The published comparison appears in `optdigits.names` in the [source archive](https://archive.ics.uci.edu/static/public/80/optical+recognition+of+handwritten+digits.zip). The separate rollback experiment already assessed simpler classifiers on these public labels. The two studies measure different outcomes.
