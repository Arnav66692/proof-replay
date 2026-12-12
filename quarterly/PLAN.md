# A prospective forecast lock on a historical benchmark

This is a retrospective, AI-assisted comparison on the [M4 archive](https://github.com/Mcompetitions/M4-methods/tree/6c1067e5a57161249b17289a565178dc7a3fb3ca). The contest ended years ago and the answers are public. We are evaluating point forecasts. There is no entry, sponsor requirement, eligibility claim, live deadline, tie-break or official rank for this replication. The archive describes 49 valid point submissions and includes the statistical and ML references. The latest source revision checked was 6c1067e on March 20, 2020.

## Decision before scoring

A forecasting engineer wants to check if a pooled model would merit a separate prospective trial. We will run the same comparison on two populations, with one fixed model.

* Primary population is **all 5,305 Finance series in Quarterly**, with eight future values each. This is a subgroup defined by the organizer metadata.
* The generalization check is **all 24,000 Quarterly series**, including Finance. This overlap means the two results are dependent.
* Require lower overall weighted average error (OWA) than **both** official Naive2 and Theta on Finance. Report that gate again on all Quarterly. Compare with the organizers' combination (Com), statistical ETS, ML benchmarks MLP and RNN, and entry 118 as a stronger reference. Report losses alongside gains. This does not compare to every method or measure investment performance.

We use the [organizers' formulas](https://github.com/Mcompetitions/M4-methods/blob/6c1067e5a57161249b17289a565178dc7a3fb3ca/Benchmarks%20and%20Evaluation.R). Use full precision from the archived files. For each series take mean absolute error over eight steps divided by the mean absolute four-quarter difference in training for MASE. For sMAPE average 200 times absolute error divided by the sum of absolute actual and forecast. Average equally over series. OWA is half the sum of each aggregate metric divided by its Naive2 aggregate in that population. Lower is better. Reject missing or duplicate IDs, incorrect horizons, nonfinite values and undefined metrics. Show series win, tie and loss counts. Resample whole series in pairs across methods for a descriptive 95% interval on OWA differences (2,000 repetitions, fixed seed 412). Shared shocks and overlap limit the interpretation.

## Separation

Use only the original quarterly training values and categories to fit, with rolling prefixes for development. Exclude starting dates, ID features, test labels, other forecasts and outside data. Consider pooled trees on normalized changes, local trend and seasonal estimates, and blends. Record the selection before evaluation. Forecast once at each training end without updates over the horizon. Commit the source, predictions and hashes before downloading test values or opening archived Quarterly forecasts for this exercise. We have previously used Hourly in a separate experiment. The archive is public and this sequence cannot prove blindness.

Verify the forecast lock, reproduce the aggregate metrics independently, and test a corrupted comparison. Keep a failed gate visible. If evaluation needs a correction, document it without changing the forecaster. No raw M4 data or other participants' forecasts are redistributed here.
