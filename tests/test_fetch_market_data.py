import unittest
from pathlib import Path

from src.fetch_market_data import (
    load_stock_universe,
    parse_eastmoney_fund_flow_response,
    parse_tencent_quote_response,
    tencent_symbol,
)


class FetchMarketDataTest(unittest.TestCase):
    def test_loads_competition_stock_universe(self):
        stocks = load_stock_universe(Path("data/股票样本.xlsx"))

        self.assertEqual(len(stocks), 100)
        self.assertEqual(stocks[0]["stock_code"], "603316.SH")
        self.assertEqual(stocks[0]["stock_name"], "诚邦股份")

    def test_converts_stock_code_to_tencent_symbol(self):
        self.assertEqual(tencent_symbol("603316.SH"), "sh603316")
        self.assertEqual(tencent_symbol("000001.SZ"), "sz000001")
        self.assertEqual(tencent_symbol("830799.BJ"), "bj830799")

    def test_parses_tencent_quote_response(self):
        raw = (
            'v_sh603316="51~诚邦股份~603316~10.20~10.00~10.10~100~50~50~'
            '10.19~100~10.18~200~10.17~300~10.16~400~10.15~500~10.21~100~'
            '10.22~200~10.23~300~10.24~400~10.25~500~~20260617150000~'
            '0.20~2.00~10.50~9.90~10.20/100/102000~100~102~1.2~15.0~'
            '10.8~9.2~0.0~5.0~100.0~80.0~1.5~11.00~9.00~1.1~~12.0~~";'
        )

        rows = parse_tencent_quote_response(raw)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["stock_code"], "603316.SH")
        self.assertEqual(rows[0]["stock_name"], "诚邦股份")
        self.assertEqual(rows[0]["price"], 10.20)
        self.assertEqual(rows[0]["change_pct"], 2.00)
        self.assertEqual(rows[0]["limit_up"], 11.00)
        self.assertEqual(rows[0]["limit_down"], 9.00)

    def test_parses_eastmoney_minute_fund_flow_response(self):
        payload = {
            "data": {
                "klines": [
                    "2026-06-17 09:31,100,10,20,30,40,1",
                    "2026-06-17 09:32,-50,-5,-10,-15,-20,1",
                ]
            }
        }

        rows = parse_eastmoney_fund_flow_response(payload)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["time"], "2026-06-17 09:31")
        self.assertEqual(rows[0]["main_net"], 100.0)
        self.assertEqual(rows[0]["super_net"], 40.0)
        self.assertEqual(rows[1]["main_net"], -50.0)


if __name__ == "__main__":
    unittest.main()
