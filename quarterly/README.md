# Eight-quarter forecasts on M4

The model beat Naive2, Theta, Com, ETS, MLP and RNN on both populations. **Entry 118 retained the lowest aggregate error** among the methods tested. These are historical comparisons on a public test set. No new contest entry was possible.

| Population | Series | Targets | Our OWA | Naive2 | Theta | Com | ETS | MLP | RNN | Entry 118 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Quarterly Finance | 5,305 | 42,440 | **0.854797** | 1 | 0.918705 | 0.889157 | 0.892226 | 1.776036 | 1.531080 | 0.847563 |
| All Quarterly | 24,000 | 192,000 | **0.852269** | 1 | 0.917413 | 0.889771 | 0.890465 | 1.683814 | 1.508325 | 0.847195 |

OWA combines two error measures relative to Naive2. Lower is better. Finance is included in the second row. The estimate for the Finance difference against Theta is −0.06391 with a descriptive 95% paired interval of −0.07177 to −0.05689. Against entry 118 it is +0.00723, with an interval of +0.00130 to +0.01317. Shared economic shocks can make these intervals too narrow.

On all Quarterly series, our model won 12,539 individual sMAPE comparisons against 118, yet 118 won on aggregate sMAPE and MASE. Win counts ignore the size of losses. Keep 118 in the comparison for any follow-up.

[Plan commit](https://github.com/Arnav66692/proof-replay/commit/a6a59ee0367b382bb7b8e52855b50b79524faef7) · [Training decisions](MODEL.md) · [Public forecast lock](https://github.com/Arnav66692/proof-replay/commit/fc27ed77c675dd6ad2ba05cad45ae9bf2a0cbcf5) · [Python scores and intervals](scores.json) · [Separate R scores](independent.csv) · [Paired sMAPE report](paired.json)

## Reproduce

From this directory use Python 3.12, bsdtar and Rscript. On Ubuntu install libarchive-tools and r-base-core. The verification command checks the frozen model and prediction hashes, fetches the [organizers' data and forecasts](https://github.com/Mcompetitions/M4-methods/tree/6c1067e5a57161249b17289a565178dc7a3fb3ca) at fixed Git object IDs, and repeats both scorers. It also runs the skill on the 24,000 per-series sMAPE differences from Theta. The OWA intervals are computed separately using both ratios in each draw.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python reproduce.py data --with-r
```

For a fresh fit, start with a new folder and run the following before obtaining targets. Keep the original forecasts for exact score verification. A refit can vary across machines.

```sh
python fetch.py train
python fit.py train refit.csv
shasum -a 256 forecasts.csv refit.csv
```

The first scoring run stopped on a header mismatch. The ETS, MLP and RNN archives use X1 through X48 where the others use F1 through F48. Both readers now check the two formats. No target values, forecasting decisions, metrics or population changed. R and Python agreed within 1e-10 for all 48 aggregate values. These results do not establish returns, deployment readiness or a complete M4 ranking.
