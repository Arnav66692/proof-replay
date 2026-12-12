# Quarterly model selection

A fixed pooled regression predicts the eight future quarters directly. Each training example supplies one series prefix and one horizon. The only series metadata the model sees is the organizer's category. Dates and ID values never enter the feature matrix. Prefixes end at relative positions, so this is a benchmark forecast across unaligned series. A live market replay would also need release timestamps.

## Development comparison

We withheld the last eight training observations of every series and used earlier prefixes for estimation. The following numbers come only from that development block. All 5,305 Finance series are included. One Micro series, Q5619, had a zero four-quarter scale in the truncated prefix and is counted as undefined for both development metrics. All 24,000 series have positive scales at the final origin.

| Method | Finance sMAPE | Finance MASE | Quarterly sMAPE | Quarterly MASE |
|---|---:|---:|---:|---:|
| Last observation | 14.21682 | 1.52611 | 11.84654 | 1.48156 |
| Seasonal repeat | 14.83365 | 1.59480 | 12.81765 | 1.58975 |
| Seasonal and drift anchor | 13.45701 | 1.34896 | 11.12906 | 1.29994 |
| First boosted regression | 12.38798 | 1.23834 | 10.28252 | 1.18922 |
| First regression with 20% anchor | 12.38813 | 1.24139 | 10.28750 | 1.19102 |
| Expanded regression | 12.34232 | 1.23379 | 10.24775 | 1.18475 |
| **Expanded with 20% anchor** | **12.32646** | **1.23463** | **10.24220** | **1.18499** |

We chose the last row before checking the official targets. Relative to the expanded regression alone, adding 20% anchor reduced development Finance sMAPE by 0.128% and increased MASE by 0.069%. We accepted the small MASE cost for the larger proportional gain in sMAPE. This development heuristic differs from the final OWA comparison because official Naive2 predictions are unavailable for the earlier training cutoff. The additional search used the same validation block, so its improvement is only an estimate.

## Estimation

At each origin, normalize differences from the last observation by the average of two scales, the mean absolute four-quarter change over the whole prefix and over the latest 12 changes. A floor of one millionth of the last observation protects periodic or flat prefixes during feature construction. The evaluation denominator has no such floor.

A centered four-quarter moving average estimates the seasonal profile. Scale its effect down for short or noisy histories and add half the end-to-end drift. This gives the anchor. Train a CatBoost model on the normalized error of the anchor, minimizing mean absolute error. Inputs include domain indicators, prefix length, recent values, year-over-year changes, seasonal offsets and the requested horizon. Clip the two component forecasts at zero before blending.

The initial version used six origins 8, 12, 16, 20, 28 and 36 steps back, 170 depth-seven trees and learning rate 0.09. The selected version adds origins at 24 and 44 steps, local slopes after seasonal adjustment, recent adjusted differences and median year-over-year changes. It uses 310 depth-seven trees, learning rate 0.075 and seed 412. Each origin must have at least eight historical observations. Target windows can overlap within training. The final fit uses all training data and produces eight forecasts per series without intermediate updates.

## Correction before scoring

A review caught a seasonal alignment bug in the development code. It trimmed up to three observations from the left of the batch to obtain a multiple of four columns. An isolated series could therefore have different seasonal features when placed beside a longer one. A 15-point nonlinear regression case showed a maximum absolute feature discrepancy of 0.738.

We replaced trimming with missing-value padding on the left, discarded the earlier forecast from consideration, and repeated development and final fitting before scoring. The development summary was byte-identical after the correction. The nonlinear case and 368 comparisons over varying batch widths now agree within numerical tolerance. This checks feature construction with identical histories. Fitting a new model on a different training population can still change predictions.

## Repeat

Use Python 3.12 with the dependencies in `requirements.txt`. Each output path must be new. The validation command reproduces the selected specification, anchor and simple controls. The initial experiment is summarized above.

```sh
python fit.py INPUT_DIR development.json --validation
python fit.py INPUT_DIR forecasts.csv
python -m unittest test_fit
```

The original training run used Python 3.12.13 on Apple Silicon with four CPU threads for CatBoost. Different numerical libraries or hardware can change a refit. Use the frozen forecasts for exact scoring.
