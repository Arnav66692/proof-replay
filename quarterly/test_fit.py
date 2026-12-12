import unittest
from unittest.mock import patch

import numpy as np

import fit


class ForecastTests(unittest.TestCase):
    def test_seasonal_phase_with_trend(self):
        cycle = np.array([-3, 4, -2, 1])
        series = 20 + np.arange(20) * 3 + np.tile(cycle, 5)
        profile, strength = fit.seasonal(series[None, :])
        np.testing.assert_allclose(profile[0], cycle)
        np.testing.assert_allclose(strength[0], 1)

    def test_no_features_depend_on_other_series(self):
        series = np.array(
            [10, 9, 11, 18, 13, 20, 25, 21, 20, 25, 22, 18, 21, 25, 22], dtype=float
        )
        domain = np.array(["Finance"])
        features, anchor, scale = fit.design(series[None, :], domain)
        x = np.vstack(
            [np.pad(series, (33, 0), constant_values=np.nan), np.arange(1, 49)]
        )
        pooled, anchors, scales = fit.design(x, np.array(["Finance", "Macro"]))
        np.testing.assert_allclose(pooled[:8], features, atol=1e-6)
        np.testing.assert_allclose(anchors[0], anchor[0])
        np.testing.assert_allclose(scales[0], scale[0])

    def test_all_four_phase_offsets_with_short_and_long_prefixes(self):
        rng = np.random.default_rng(333)
        for width in range(8, 100):
            series = rng.lognormal(size=width)
            row = fit.design(series[None, :], np.array(["Finance"]))
            for right in [width + 1, width + 8, 105, 124]:
                with self.subTest(width=width, batch_width=right):
                    padded = np.pad(series, (right - width, 0), constant_values=np.nan)
                    batch = np.vstack([padded, rng.lognormal(size=right)])
                    pooled = fit.design(batch, np.array(["Finance", "Macro"]))
                    for alone, together in zip(row, pooled, strict=True):
                        np.testing.assert_allclose(
                            alone, together[: len(alone)], atol=1e-6
                        )

    def test_constant_prefix_stays_finite(self):
        features, anchor, scale = fit.design(np.full((1, 8), 10.0), np.array(["Macro"]))
        self.assertTrue(np.isfinite(features).all())
        self.assertGreater(scale.item(), 0)
        np.testing.assert_allclose(anchor, 10)

    def test_training_labels_do_not_enter_origin_features(self):
        x = np.arange(10.0, 30.0)[None, :]
        with patch.object(fit, "CatBoostRegressor") as regressor:
            model = regressor.return_value
            model.predict.return_value = np.zeros(8)
            fit.train_forecast(x, np.array(["Finance"]))
            train1, labels1 = model.fit.call_args.args
            x[0, -1] *= 3
            fit.train_forecast(x, np.array(["Finance"]))
            train2, labels2 = model.fit.call_args.args
        self.assertEqual(len(train1), 16)
        np.testing.assert_array_equal(train1, train2)
        np.testing.assert_array_equal(np.flatnonzero(labels1 != labels2), [7])

    def test_validation_omits_entire_tail_from_fit(self):
        x = np.arange(1, 49, dtype=float).reshape(2, 24)
        with patch.object(
            fit, "train_forecast", return_value=(x[:, -8:], x[:, -8:])
        ) as forecast:
            result = fit.validate(x, np.array(["Finance", "Industry"]))
        np.testing.assert_array_equal(forecast.call_args.args[0], x[:, :16])
        self.assertEqual(result["boosted"]["Finance"]["n"], 1)
        self.assertEqual(result["boosted"]["Quarterly"]["mase"], 0)


if __name__ == "__main__":
    unittest.main()
