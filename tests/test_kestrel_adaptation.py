from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPT_MQ5 = ROOT / "experts" / "ATLAS_KestrelEmaCross_v0.mq5"
ADAPT_MANIFEST = ROOT / "experts" / "ATLAS_KestrelEmaCross_v0.rules.json"
ADAPT_LICENSE = ROOT / "experts" / "ATLAS_KestrelEmaCross_v0.LICENSE"
CATALOG = ROOT / "research" / "strategy_catalog.json"


def fixed_ema_signal(fast_last: float, slow_last: float, fast_prev: float, slow_prev: float) -> str:
    """EMA cross using only closed bars: last closed (1) and previous closed (2)."""
    if fast_last > slow_last and fast_prev <= slow_prev:
        return "BUY"
    if fast_last < slow_last and fast_prev >= slow_prev:
        return "SELL"
    return "NONE"


def legacy_ema_signal(fast_forming: float, slow_forming: float, fast_last: float, slow_last: float) -> str:
    """Model of the upstream bug: trigger uses the forming bar (index 0)."""
    if fast_last <= slow_last and fast_forming > slow_forming:
        return "BUY"
    if fast_last >= slow_last and fast_forming < slow_forming:
        return "SELL"
    return "NONE"


def fixed_lot(
    equity: float,
    risk_pct: float,
    sl_distance: float,
    tick_value: float,
    tick_size: float,
    step: float,
    min_lot: float,
    max_lot: float,
    cap: float = 0.5,
) -> tuple[float, str]:
    """Fixed sizing: floor to step, skip when below min, never round up to min."""
    if risk_pct > cap:
        return 0.0, "SKIP_RISK_CAP"
    if sl_distance <= 0.0:
        return 0.0, "SKIP_INVALID_SL"
    risk_money = equity * risk_pct / 100.0
    loss_per_lot = (sl_distance / tick_size) * tick_value
    if loss_per_lot <= 0.0:
        return 0.0, "SKIP_INVALID_LOSS_PER_LOT"
    raw_lot = risk_money / loss_per_lot
    lot = math.floor(raw_lot / step) * step
    if lot + 1e-12 < min_lot:
        return 0.0, "SKIP_BELOW_MIN_LOT"
    lot = min(lot, math.floor(max_lot / step) * step)
    if lot + 1e-12 < min_lot:
        return 0.0, "SKIP_BELOW_MIN_LOT"
    if lot * loss_per_lot > risk_money + 1e-12:
        return 0.0, "SKIP_RISK_CAP"
    return lot, "OK"


def legacy_lot(
    equity: float,
    risk_pct: float,
    sl_distance: float,
    tick_value: float,
    tick_size: float,
    step: float,
    min_lot: float,
    max_lot: float,
) -> float:
    """Model of the upstream bug: MathMax(min_lot, min(max_lot, floor(raw)))."""
    risk_money = equity * risk_pct / 100.0
    loss_per_lot = (sl_distance / tick_size) * tick_value
    raw_lot = risk_money / loss_per_lot
    lot = math.floor(raw_lot / step) * step
    return max(min_lot, min(max_lot, lot))


class KestrelAdaptationTests(unittest.TestCase):
    def test_adaptation_files_exist(self):
        self.assertTrue(ADAPT_MQ5.is_file(), "adaptasi EA belum dibuat")
        self.assertTrue(ADAPT_MANIFEST.is_file(), "manifest adaptasi belum dibuat")
        self.assertTrue(ADAPT_LICENSE.is_file(), "lisensi adaptasi belum dibuat")

    def test_tester_guard_rejects_non_tester(self):
        source = ADAPT_MQ5.read_text(encoding="utf-8")
        self.assertIn("#property tester_only", source)
        self.assertIn("MQLInfoInteger(MQL_TESTER)", source)
        self.assertIn("return INIT_FAILED", source)

    def test_ema_signal_uses_only_closed_bars(self):
        source = ADAPT_MQ5.read_text(encoding="utf-8")
        self.assertIn("fast[1]", source)
        self.assertIn("slow[1]", source)
        self.assertIn("fast[2]", source)
        self.assertIn("slow[2]", source)
        self.assertNotIn("fast[0] > slow[0]", source)
        self.assertNotIn("fast[0] < slow[0]", source)

    def test_min_lot_skip_does_not_round_up(self):
        source = ADAPT_MQ5.read_text(encoding="utf-8")
        self.assertIn("SKIP_BELOW_MIN_LOT", source)
        self.assertNotIn("MathMax(lotMin", source)

        equity = 10_000.0
        risk_pct = 0.5
        sl_distance = 100.0
        tick_value = 1.0
        tick_size = 0.01
        step = 0.01
        min_lot = 0.01
        max_lot = 5.0
        risk_money = equity * risk_pct / 100.0
        loss_per_lot = (sl_distance / tick_size) * tick_value

        legacy = legacy_lot(equity, risk_pct, sl_distance, tick_value, tick_size, step, min_lot, max_lot)
        self.assertEqual(legacy, 0.01)
        self.assertGreater(legacy * loss_per_lot, risk_money)

        fixed, reason = fixed_lot(
            equity, risk_pct, sl_distance, tick_value, tick_size, step, min_lot, max_lot
        )
        self.assertEqual((fixed, reason), (0.0, "SKIP_BELOW_MIN_LOT"))

    def test_risk_cap_is_enforced_in_code_and_manifest(self):
        source = ADAPT_MQ5.read_text(encoding="utf-8")
        self.assertIn("RISK_CAP_PERCENT", source)
        self.assertIn("InpRiskPercent > RISK_CAP_PERCENT", source)
        self.assertIn("return INIT_FAILED", source)

        manifest = json.loads(ADAPT_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["inputs"]["InpRiskPercent"]["max"], 0.5)
        self.assertLessEqual(manifest["inputs"]["InpRiskPercent"]["max"], 0.5)

        fixed, reason = fixed_lot(
            10_000.0, 0.6, 100.0, 1.0, 0.01, 0.01, 0.01, 5.0
        )
        self.assertEqual((fixed, reason), (0.0, "SKIP_RISK_CAP"))

    def test_no_grid_martingale_recovery_averaging_or_additive_positions(self):
        source = ADAPT_MQ5.read_text(encoding="utf-8").lower()
        for forbidden in ("grid", "martingale", "recovery", "averaging", "maxlayers"):
            self.assertNotIn(forbidden, source)
        self.assertIn("hasopenposition", source)
        self.assertIn("trade.buy", source)
        self.assertIn("trade.sell", source)

    def test_sl_and_tp_are_explicit(self):
        source = ADAPT_MQ5.read_text(encoding="utf-8")
        self.assertIn("double sl", source)
        self.assertIn("double tp", source)
        self.assertIn("trade.Buy(lot, _Symbol, entry, sl, tp, InpTradeComment)", source)
        self.assertIn("trade.Sell(lot, _Symbol, entry, sl, tp, InpTradeComment)", source)

    def test_manifest_documents_closed_bar_cap_and_single_position(self):
        manifest = json.loads(ADAPT_MANIFEST.read_text(encoding="utf-8"))
        for key in (
            "entry",
            "exit",
            "stop_loss",
            "take_profit",
            "position_size",
            "transaction_costs",
            "repeat_position_rule",
        ):
            self.assertTrue(manifest[key].strip(), key)
        self.assertIn("shift 1", manifest["entry"].lower())
        self.assertIn("shift 2", manifest["entry"].lower())
        self.assertEqual(manifest["inputs"]["InpRiskPercent"]["max"], 0.5)
        repeat = manifest["repeat_position_rule"].lower()
        self.assertIn("satu posisi", repeat)
        self.assertIn("tanpa", repeat)

    def test_catalog_distinguishes_upstream_adaptation_compile_and_backtest(self):
        data = json.loads(CATALOG.read_text(encoding="utf-8"))
        kestrel = next(item for item in data["candidates"] if item["id"] == "kestrelquant-mt5-ea-framework")
        adaptation = kestrel.get("atlas_adaptation")
        self.assertIsNotNone(adaptation, "katalog belum memuat blok adaptasi ATLAS")
        self.assertEqual(adaptation["status"], "adapted")
        self.assertEqual(adaptation["upstream_commit"], "90a2e398151053dca54c09ae29740af39b05b0ae")
        self.assertEqual(set(adaptation["fixes"]), {"F1_closed_bar", "F2_min_lot_skip", "F3_tester_guard", "F4_risk_cap"})
        self.assertEqual(adaptation["compile"]["status"], "not_verified")
        self.assertEqual(adaptation["backtest"]["status"], "not_run")
        self.assertFalse(adaptation["ready_for_tester"])


if __name__ == "__main__":
    unittest.main()