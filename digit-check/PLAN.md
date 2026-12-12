# Digit recognition gate

A release engineer choosing between two complete classifiers needs to know how many previous successes the upgrade loses. This experiment compares accuracy on the published test split. The separate bundle rollback demonstration uses other models and has already reported aggregate results on this public task. This is retrospective and AI-assisted. There is no current contest, submission, deadline, required sponsor technology, tie-break or leaderboard rank.

## Protocol before scoring

Use [E. Alpaydin and C. Kaynak, UCI Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49) and the [original archive](https://archive.ics.uci.edu/static/public/80/optical+recognition+of+handwritten+digits.zip). Its optdigits.names file reports 98.00% accuracy for Euclidean one-nearest-neighbor, its highest listed accuracy among k = 1 to 11. Repeat that classification on all 64 original pixel counts, resolving exact ties by first training row. Report ties and possible ambiguity. The original tie policy is unspecified. The source describes training subsets for other uses, so report the direct rerun separately.

Use only optdigits.tra for model development. Train on its first 3,000 rows and compare candidates on the remaining 823 in file order. The validation split has no writer independence guarantee. Compare a radial basis support vector classifier on raw counts to versions augmented by slight rotations or shifts, and combinations of their votes. Select by count correct on validation. Break ties in favor of fewer support vectors and then the earlier candidate. Freeze the method and code before the evaluation run. Refit the selected model on all 3,823 training records (30 writers). Do not use the test set for tuning or replacement.

Test all 1,797 records in optdigits.tes (13 other writers) once with both classifiers. Require strictly higher accuracy than 98.00% and the paired rerun. Report corrected, regressed, jointly correct and jointly wrong counts. Also report an exploratory two-sided exact McNemar p-value on discordant pairs, without treating rows from the same writer as independent evidence. Writer IDs are absent from these files. Do not infer population superiority or use this alone to approve a deployment. Preserve any failure.

Data are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We rescale, transform and classify examples locally, publishing only original code and aggregates. Archive SHA-256 is `0d7b054fea010270e9b3f06411c654c5e59547732ad626381980baffe0a23fb0`. Check both member digests too.
