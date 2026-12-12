from __future__ import annotations

import unittest

from atlas.analysis import analyze
from atlas.config import RiskLimits
from atlas.mt5_client import MockMt5Client


class MockDataTests(unittest.TestCase):
    def setUp(self):
        self.client = MockMt5Client()

    def test_mock_prices_stay_near_base_and_ohlc_valid(self):
        for symbol, base in self.client._BASE.items():
            for timeframe in ("M1", "M5", "H1", "D1"):
                candles = self.client.candles(symbol, timeframe, 300)
                self.assertGreater(len(candles), 0, f"{symbol} {timeframe}")
                closes = [c.close for c in candles]
                average = sum(closes) / len(closes)
                self.assertLess(
                    abs(average - base) / base,
                    0.05,
                    f"{symbol} {timeframe} harga menyimpang dari basis: {average}",
                )
                for candle in candles:
                    self.assertGreaterEqual(candle.high, max(candle.open, candle.close) - 1e-12)
                    self.assertLessEqual(candle.low, min(candle.open, candle.close) + 1e-12)
                    self.assertGreater(candle.high, 0)
                    self.assertGreater(candle.low, 0)

    def test_mock_analysis_not_extreme(self):
        for timeframe in ("M5", "H1", "D1"):
            result = analyze(
                "EURUSD",
                timeframe,
                self.client.candles("EURUSD", timeframe, 500),
                RiskLimits(),
            )
            self.assertEqual(result.status, "OK", timeframe)
            self.assertIsNotNone(result.rsi)
            self.assertTrue(0.5 < result.rsi < 99.5, f"{timeframe} RSI ekstrem: {result.rsi}")
            self.assertGreaterEqual(result.bars_used, 60)


if __name__ == "__main__":
    unittest.main()