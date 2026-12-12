# Forecast cutoff audit · protocol v1

Frozen 2026-12-11 after metadata, headers, date boundaries and digests, before model runs. The priority review put this at 24/25 for a forecasting engineer who needs to decide whether to trust a backtest. Its five judgments were external demand 4, direct evidence 5, reuse 5, speed 5 and asset fit 5. These are project selection scores only. An outside pipeline replay remains missing.

## Evidence and scope

- Use [O. Akbilgic (2013), Istanbul Stock Exchange, UCI 247](https://doi.org/10.24432/C54P4J), [record](https://archive.ics.uci.edu/dataset/247/istanbul+stock+exchange) and [metadata](https://archive.ics.uci.edu/api/dataset?id=247) checked 2026-12-11. Metadata reports last update 2024-03-29. This is a regression/time-series repository with no fixed target, official split, scoring weights, tie-break, contest, organizer updates beyond the record, portal, sponsor, eligibility, submission, AI disclosure rule or deadline. AI-assisted implementation, retrospective evaluation only. Credit the author, link [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), describe changes and exclude raw records. No submission or leaderboard comparison.
- The [CSV](https://archive.ics.uci.edu/static/public/247/data.csv) SHA-256 is a01d8921bd9bfa7bed330f2058279e7d587bb795007b612dc29dfea9905c2853. Use its dates (2009-01-05 to 2011-02-22) despite the abstract's June start. The [workbook archive](https://archive.ics.uci.edu/static/public/247/istanbul+stock+exchange.zip) SHA-256 a30838316290a83a98a52a46c30174e0204c963c0877627954ebc74111668922 identifies the two ISE columns as TL and USD in order. Treat SP as numeric as in the workbook despite the binary metadata tag.
- Follow [J.P. Morgan/Reuters, RiskMetrics Technical Document, 4th ed. (1996)](https://www.msci.com/documents/10199/5915b101-4206-4ba0-aee2-3449d5c7e95a), §5.3.2.1 eq. 5.30 and table 5.9 for squared-move forecast RMSE and daily EWMA decay. Reimplement the rule locally. This short panel cannot duplicate the 550-day production history or published results.

## Frozen comparison

For all nine columns use (100 × supplied daily change)², a noisy variance proxy in squared percentage points. No intraday realized measures or trading interpretation. Keep row order. First 400 dates for warm-up and a fixed per-series review threshold (their mean proxy). Predict each next listed date 401–536 once from its preceding row, updating histories after each observation. Pool 1,224 identical series/cutoff/target keys. Report RMSE first, MAE second, per-series and pooled. Compare last value, causal trailing mean of 22 observations and EWMA (start at first proxy, then 0.94 × prior + 0.06 × latest). No tuning, exclusions, or success condition based on ranking. Use deterministic UTC labels at 20:00 observed, 21:00 available, 22:00 cutoff. All clocks are assumptions. Historical vintages are unavailable.

## Separate fault replay

On a copy, for zero-based test index k in each series inject at k mod 10 equal to 0 (consume next observation), 3 (latest arrives at 23:00), 6 (half-size preliminary version on time, final version at 23:00). At each cutoff log the consumer's last ID as if using final data and ignoring delays, except for the explicit future shift. Rebuild latest available history per series. Audit persistence and the trailing 22 mean (consumer uses 21 previous IDs plus its logged last ID). Recompute both on matched rows, including clean controls. Review when prediction ≥ frozen threshold. Count changes and show first offending ID and first flip locally. No attribution of these defects to UCI.

## Gates

Require exact source IDs against an exhaustive reference on the frozen cases, zero invalid accepts and zero valid rejects, including valid revisions/equality, future, late, post-cutoff revisions, missing and cross-series, duplicate keys, unknown availability, timezone offsets, maximum age, out-of-order input, and exact vs as-of. Check all 1,224 keys per replay, 378 seeded defects (14 + 14 + 14 per series), 846 controls. Require at least one simulated review change on real series to continue beyond regression use. Measure validation and scoring separately. Own-file example must run in under five minutes locally. Keep syntax failures and unrepairable rows explicit. No adoption claim.

Pre-run arithmetic correction · k runs from 0 through 135, so residue 6 ends at 126. The fixed schedule implies **369** faults (14 + 14 + 13 per series) and **855** controls. This supersedes the count above without changing any case.

## Additional diagnostic (after observing first results)

The initial mean22 scores straddled the clean EWMA score. To avoid comparing across different information sets, also recompute EWMA from the full available vintage history at each simulated cutoff. Compare that one fixed, eligible challenger with the logged and repaired mean on the same keys under the simulated schedule. This is an exploratory model-selection illustration prompted by results, separate from the original threshold gate. Lower pooled RMSE determines the illustrative choice. Preserve the initial delay labeling failure in STATUS.md.
