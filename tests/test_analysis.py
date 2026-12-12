from __future__ import annotations

import unittest

from atlas.analysis import analyze, detect_patterns
from atlas.config import RiskLimits
from atlas.mt5_client import Candle


def bars(n: int, start: float = 1.0000, step: float = 0.0002, volatility: float = 0.0001) -> list[Candle]:
    candles: list[Candle] = []
    price = start
    for index in range(n):
        open_price = price
        close_price = price + step
        high = max(open_price, close_price) + volatility
        low = min(open_price, close_price) - volatility
        candles.append(
            Candle(
                time=1_700_000_000 + index * 300,
                open=float(open_price),
                high=float(high),
                low=float(low),
                close=float(close_price),
                volume=100,
            )
        )
        price = close_price
    return candles


def falling_bars(n: int, start: float = 1.0000, step: float = 0.0002) -> list[Candle]:
    return bars(n, start=start, step=-step)


class PatternTests(unittest.TestCase):
    def test_hammer(self):
        candles = [
            Candle(1, 100, 100.5, 99.5, 100.2, 10),
            Candle(2, 100.2, 101.1, 95.0, 101.0, 10),  # hammer: panjang wick bawah
        ]
        patterns = detect_patterns(candles)
        names = [p["name"] for p in patterns]
        self.assertIn("HAMMER_BULLISH", names)

    def test_shooting_star(self):
        candles = [
            Candle(1, 100, 100.5, 99.5, 100.2, 10),
            Candle(2, 100.2, 110.0, 99.8, 100.0, 10),  # ekarat panjang atas
        ]
        names = [p["name"] for p in detect_patterns(candles)]
        self.assertIn("SHOOTING_STAR_BEARISH", names)


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.risk = RiskLimits()

    def test_uptrend_positive(self):
        result = analyze("EURUSD", "H1", bars(200, start=1.0000, step=0.0002), self.risk, now_ts=1_700_000_000)
        self.assertEqual(result.status, "OK")
        self.assertIsNotNone(result.score)
        self.assertGreater(result.score, 0)
        self.assertGreater(result.trend, 0)
        self.assertIn(result.tier, ("NORMAL", "PILIHAN"))

    def test_downtrend_negative(self):
        result = analyze("EURUSD", "H1", falling_bars(200, start=1.2000, step=0.0002), self.risk, now_ts=1_700_000_000)
        self.assertEqual(result.status, "OK")
        self.assertLess(result.score, 0)
        self.assertLess(result.trend, 0)

    def test_insufficient_data(self):
        result = analyze("EURUSD", "M1", bars(40), self.risk)
        self.assertEqual(result.status, "INSUFFICIENT_DATA")
        self.assertIsNone(result.score)

    def test_empty_data(self):
        result = analyze("EURUSD", "M1", [], self.risk)
        self.assertEqual(result.status, "DATA_UNAVAILABLE")

    def test_deterministic(self):
        data = bars(150)
        first = analyze("GBPUSD", "M15", data, self.risk, now_ts=1_700_000_123)
        second = analyze("GBPUSD", "M15", data, self.risk, now_ts=1_700_000_123)
        self.assertEqual(first.to_dict(), second.to_dict())

    def test_to_dict_shapes(self):
        result = analyze("USDJPY", "H4", bars(120, start=150.0, step=0.05), self.risk, now_ts=1_700_000_123)
        data = result.to_dict()
        for key in ("symbol", "timeframe", "score", "confidence", "tier", "reasons", "patterns", "limitations"):
            self.assertIn(key, data)
        self.assertIsInstance(data["reasons"], list)
        self.assertIsInstance(data["patterns"], list)


if __name__ == "__main__":
    unittest.main()