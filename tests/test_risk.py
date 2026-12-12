from __future__ import annotations

import math
import unittest

from atlas.config import RiskLimits
from atlas.mt5_client import SymbolSpec
from atlas.risk import (
    calculate_position_size,
    compute_open_risk,
    evaluate_gate,
    round_down_to_step,
)


def make_spec(**overrides) -> SymbolSpec:
    base = dict(
        symbol="EURUSD",
        available=True,
        point=0.00001,
        tick_size=0.00001,
        tick_value=1.0,
        contract_size=100000.0,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        stops_level_points=10,
    )
    base.update(overrides)
    return SymbolSpec(**base)


class RoundingTests(unittest.TestCase):
    def test_round_down_never_rounds_up(self):
        self.assertEqual(round_down_to_step(0.257, 0.01), 0.25)
        self.assertEqual(round_down_to_step(0.25, 0.01), 0.25)
        self.assertEqual(round_down_to_step(0.299, 0.1), 0.2)
        self.assertIsNone(round_down_to_step(0.25, 0))


class SizingTests(unittest.TestCase):
    def test_known_eurusd_size(self):
        # 20 pips stop, 0.5% dari 10.000 = 50; kerugian/lot = 200 -> 0.25 lot
        result = calculate_position_size(
            spec=make_spec(),
            entry=1.10000,
            stop=1.09800,
            equity=10000.0,
            risk_pct=0.5,
        )
        self.assertEqual(result.status, "OK")
        self.assertAlmostEqual(result.stop_distance, 0.002, places=12)
        self.assertAlmostEqual(result.loss_per_lot, 200.0, places=6)
        self.assertAlmostEqual(result.raw_lots, 0.25, places=9)
        self.assertEqual(result.lots, 0.25)
        self.assertAlmostEqual(result.actual_risk, 50.0, places=6)
        self.assertAlmostEqual(result.actual_risk_pct, 0.5, places=9)

    def test_rounds_down_not_up(self):
        # 51.40 risiko / 200 = 0.257 lot -> 0.25 (bukan 0.26)
        result = calculate_position_size(
            spec=make_spec(),
            entry=1.10000,
            stop=1.09800,
            equity=10280.0,
            risk_pct=0.5,
        )
        self.assertEqual(result.status, "OK")
        self.assertAlmostEqual(result.raw_lots, 0.257, places=9)
        self.assertEqual(result.lots, 0.25)
        self.assertLessEqual(result.actual_risk, 51.4 + 1e-9)

    def test_below_minimum_lot_is_not_rounded_up(self):
        # 0.50 risiko / 200 = 0.0025 lot < minimum 0.01
        result = calculate_position_size(
            spec=make_spec(),
            entry=1.10000,
            stop=1.09800,
            equity=100.0,
            risk_pct=0.5,
        )
        self.assertEqual(result.status, "BELOW_MIN_LOT")
        self.assertIsNone(result.lots)
        self.assertTrue(any("lot minimum" in reason for reason in result.reasons))

    def test_missing_tick_value_is_not_computable(self):
        result = calculate_position_size(
            spec=make_spec(tick_value=0.0),
            entry=1.10000,
            stop=1.09800,
            equity=10000.0,
            risk_pct=0.5,
        )
        self.assertEqual(result.status, "NOT_COMPUTABLE")
        self.assertTrue(any("tick_value" in reason for reason in result.reasons))

    def test_stop_too_close_for_broker(self):
        result = calculate_position_size(
            spec=make_spec(stops_level_points=1000),
            entry=1.10000,
            stop=1.09990,  # 10 poin, di bawah minimum 1000 poin
            equity=10000.0,
            risk_pct=0.5,
        )
        self.assertEqual(result.status, "STOP_TOO_CLOSE")
        self.assertIsNone(result.lots)

    def test_invalid_equity(self):
        result = calculate_position_size(
            spec=make_spec(),
            entry=1.10000,
            stop=1.09800,
            equity=0.0,
            risk_pct=0.5,
        )
        self.assertEqual(result.status, "INSUFFICIENT_DATA")


class OpenRiskTests(unittest.TestCase):
    def test_open_risk_requires_stop(self):
        from atlas.mt5_client import Position

        positions = [Position("EURUSD", 0.10, 1.10000, None, None, "BUY")]
        result = compute_open_risk(positions, {"EURUSD": make_spec()}, {"EURUSD": 1.10050})
        self.assertFalse(result.complete)
        self.assertIsNone(result.total_amount)
        self.assertTrue(any("stop loss tidak ada" in reason.lower() for reason in result.reasons))

    def test_open_risk_positive(self):
        from atlas.mt5_client import Position

        positions = [Position("EURUSD", 0.10, 1.10000, 1.09800, None, "BUY")]
        result = compute_open_risk(positions, {"EURUSD": make_spec()}, {"EURUSD": 1.10050})
        self.assertTrue(result.complete)
        # 200 poin x 1 USD/poin x 0.10 lot = 20 USD
        self.assertAlmostEqual(result.total_amount, 20.0, places=6)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.risk = RiskLimits()

    def test_gate_ok(self):
        gate = evaluate_gate(
            equity=10000.0,
            open_risk_total=20.0,
            open_risk_complete=True,
            realized_today=0.0,
            day_start_balance=10000.0,
            peak_equity=10000.0,
            current_equity=10000.0,
            risk=self.risk,
        )
        self.assertEqual(gate.status, "OK")

    def test_gate_blocked_daily_loss(self):
        gate = evaluate_gate(
            equity=10000.0,
            open_risk_total=0.0,
            open_risk_complete=True,
            realized_today=-250.0,  # 2.5%
            day_start_balance=10000.0,
            peak_equity=10000.0,
            current_equity=9750.0,
            risk=self.risk,
        )
        self.assertEqual(gate.status, "BLOCKED")
        self.assertTrue(any("Rugi harian" in reason for reason in gate.reasons))

    def test_gate_blocked_drawdown(self):
        gate = evaluate_gate(
            equity=10000.0,
            open_risk_total=0.0,
            open_risk_complete=True,
            realized_today=0.0,
            day_start_balance=10000.0,
            peak_equity=11000.0,
            current_equity=10100.0,  # drawdown 8.18%
            risk=self.risk,
        )
        self.assertEqual(gate.status, "BLOCKED")

    def test_gate_blocked_total_open_risk(self):
        gate = evaluate_gate(
            equity=10000.0,
            open_risk_total=200.0,  # 2%
            open_risk_complete=True,
            realized_today=0.0,
            day_start_balance=10000.0,
            peak_equity=10000.0,
            current_equity=10000.0,
            risk=self.risk,
        )
        self.assertEqual(gate.status, "BLOCKED")

    def test_gate_unknown_when_incomplete(self):
        gate = evaluate_gate(
            equity=10000.0,
            open_risk_total=None,
            open_risk_complete=False,
            realized_today=0.0,
            day_start_balance=None,
            peak_equity=10000.0,
            current_equity=10000.0,
            risk=self.risk,
        )
        self.assertEqual(gate.status, "UNKNOWN")

    def test_gate_warning(self):
        gate = evaluate_gate(
            equity=10000.0,
            open_risk_total=100.0,  # 1% > 50% dari 1.5%
            open_risk_complete=True,
            realized_today=0.0,
            day_start_balance=10000.0,
            peak_equity=10000.0,
            current_equity=10000.0,
            risk=self.risk,
        )
        self.assertEqual(gate.status, "WARNING")


if __name__ == "__main__":
    unittest.main()