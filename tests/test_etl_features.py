import csv
import tempfile
import unittest
from pathlib import Path

from src.etl_features import extract_daily_features, write_daily_features


class DailyFeatureExtractionTest(unittest.TestCase):
    def test_extracts_limit_up_and_intraday_flow_features_from_sample_xlsx(self):
        features = extract_daily_features(Path("data/AFAC2026赛题一训练数据.xlsx"))

        self.assertEqual(features["symbol"], "603997.SH")
        self.assertEqual(features["name"], "继峰股份")
        self.assertEqual(features["trade_date"], "20260507")
        self.assertEqual(features["rows"], 4937)
        self.assertEqual(features["first_limit_up_time"], "14:18:55")
        self.assertEqual(features["limit_up_rows"], 858)
        self.assertEqual(features["final_price"], 13.37)
        self.assertEqual(features["limit_up_price"], 13.37)
        self.assertAlmostEqual(features["final_amount"], 392914565.11, places=2)
        self.assertAlmostEqual(features["open_30m_amount_pct"], 0.298, places=3)
        self.assertAlmostEqual(features["afternoon_amount_pct"], 0.368, places=3)
        self.assertAlmostEqual(features["close_30m_amount_pct"], 0.091, places=3)
        self.assertAlmostEqual(features["max_burst_amount"], 21920170.0, places=2)
        self.assertEqual(features["max_burst_time"], "14:18:55")
        self.assertEqual(features["ask_empty_rows"], 859)
        self.assertAlmostEqual(features["max_bid_imbalance"], 1.0, places=3)
        self.assertAlmostEqual(features["min_bid_imbalance"], -0.937, places=3)

    def test_writes_feature_csv_with_stable_header(self):
        features = extract_daily_features(Path("data/AFAC2026赛题一训练数据.xlsx"))

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "features_daily.csv"
            write_daily_features([features], out)
            with out.open(encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["symbol"], "603997.SH")
        self.assertIn("first_limit_up_time", rows[0])
        self.assertIn("open_30m_amount_pct", rows[0])


if __name__ == "__main__":
    unittest.main()
