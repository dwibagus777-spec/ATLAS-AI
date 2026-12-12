from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atlas import strategy_lab

SOURCE = """
//+------------------------------------------------------------------+
//| Test fixture EA (bukan strategi ATLAS).                           |
//+------------------------------------------------------------------+
#property tester_only
input int MaxLayers = 30;
input double Mult_Aggressive = 1.4;
input double TakeProfit = 500;

int OnInit() {
   return INIT_SUCCEEDED;
}

void OnTick() {
   m_trade.Buy(0.01, _Symbol, 0, 0, 0, "test");
   m_trade.Sell(0.01, _Symbol, 0, 0, 0, "test");
   PositionClose(0);
}
"""


def make_ea(root: Path, name: str = "Scalper", source: bool = True, compiled: bool = True) -> strategy_lab.EAInfo:
    experts = root / "experts"
    experts.mkdir(parents=True, exist_ok=True)
    source_path = experts / f"{name}.mq5"
    compiled_path = experts / f"{name}.ex5"
    if source:
        source_path.write_text(SOURCE, encoding="utf-8")
    if compiled:
        compiled_path.write_bytes(b"placeholder")
    return strategy_lab.scan_ea_dirs([experts], root)[0]


def make_rules(ea: strategy_lab.EAInfo, **overrides: str) -> Path:
    data = {key: f"aturan {key}" for key in strategy_lab.REQUIRED_RULES}
    data.update(overrides)
    path = Path(ea.path).with_name(Path(ea.path).stem + ".strategy.json")
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def make_config(ea: strategy_lab.EAInfo, **overrides) -> strategy_lab.BacktestConfig:
    values = {
        "ea_name": ea.name,
        "ea_path": ea.path,
        "symbol": "EURUSDm",
        "timeframe": "H1",
        "from_date": "2024-01-01",
        "to_date": "2024-12-31",
        "deposit": 10000,
        "currency": "USD",
        "model": 0,
        "forward_mode": 0,
        "optimization": 0,
        "parameters": {},
    }
    values.update(overrides)
    return strategy_lab.BacktestConfig(**values)


class StrategyLabTests(unittest.TestCase):
    def test_scan_groups_source_compiled_and_flags_grid_without_guard(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            self.assertEqual(ea.name, "Scalper")
            self.assertEqual(ea.kind, "mq5+ex5")
            self.assertTrue(ea.source_available)
            self.assertIs(ea.has_tester_guard, False)
            self.assertIn("MaxLayers", ea.grid_indicators)
            self.assertTrue(ea.compiled_path and ea.compiled_path.endswith(".ex5"))
            self.assertTrue(any("chart live" in note for note in ea.notes))

    def test_scan_ex5_only_reports_no_source_and_unknown_guard(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root, source=False, compiled=True)
            self.assertFalse(ea.source_available)
            self.assertIsNone(ea.has_tester_guard)
            self.assertEqual(ea.kind, "ex5")
            self.assertTrue(any("sumber .mq5" in note.lower() for note in ea.notes))

    def test_no_rules_manifest_blocks_run(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            result = strategy_lab.request_run(
                make_config(ea),
                eas=[ea],
                rules_statuses=[strategy_lab.inspect_rules(ea)],
                runner_enabled=False,
                allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
                allowed_ea_paths=[ea.path],
            )
            self.assertEqual(result.status, "BLOCKED")
            self.assertFalse(result.ok)
            self.assertIn("NO_RULES_MANIFEST", result.reasons)
            self.assertIn("RUNNER_NOT_ENABLED", result.reasons)

    def test_valid_manifest_still_requires_enabled_runner(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            make_rules(ea)
            result = strategy_lab.request_run(
                make_config(ea),
                eas=[ea],
                rules_statuses=[strategy_lab.inspect_rules(ea)],
                runner_enabled=False,
                allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
                allowed_ea_paths=[ea.path],
            )
            self.assertEqual(result.status, "BLOCKED")
            self.assertNotIn("NO_RULES_MANIFEST", result.reasons)
            self.assertIn("RUNNER_NOT_ENABLED", result.reasons)

    def test_incomplete_manifest_blocks(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            make_rules(ea, stop_loss="")
            status = strategy_lab.inspect_rules(ea)
            self.assertIsNone(status.manifest)
            self.assertIn("stop_loss", status.missing)
            result = strategy_lab.request_run(
                make_config(ea),
                eas=[ea],
                rules_statuses=[status],
                runner_enabled=False,
                allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
                allowed_ea_paths=[ea.path],
            )
            self.assertEqual(result.status, "BLOCKED")
            self.assertIn("NO_RULES_MANIFEST", result.reasons)

    def test_valid_config_passes_validation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            errors = strategy_lab.validate_backtest_config(
                make_config(ea),
                allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
                allowed_ea_paths=[ea.path],
            )
            self.assertEqual(errors, ())

    def test_invalid_configs_are_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            cases = (
                {"from_date": "2024-12-31", "to_date": "2024-01-01"},
                {"timeframe": "MN1"},
                {"deposit": 0},
                {"currency": "USDX"},
                {"optimization": 1},
                {"parameters": {"bad": {"nested": True}}},
            )
            for overrides in cases:
                with self.subTest(overrides=overrides):
                    errors = strategy_lab.validate_backtest_config(
                        make_config(ea, **overrides),
                        allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
                        allowed_ea_paths=[ea.path],
                    )
                    self.assertTrue(errors)

    def test_ea_outside_allowed_paths_is_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            other = root / "experts" / "Other.ex5"
            other.write_bytes(b"placeholder")
            errors = strategy_lab.validate_backtest_config(
                make_config(ea, ea_path=str(other), ea_name="Other"),
                allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
                allowed_ea_paths=[ea.path],
            )
            self.assertTrue(any("diizinkan" in error for error in errors))

    def test_cancel_refuses_without_app_started_job(self):
        with mock.patch("os.kill", side_effect=AssertionError("os.kill should not be called")):
            result = strategy_lab.cancel_run("job-1")
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "NO_ACTIVE_JOB")
        self.assertIn("PID", result.message)

    def test_parse_report_never_fabricates_metrics(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = strategy_lab.parse_report(root / "missing.report")
            self.assertEqual(missing.status, "REPORT_NOT_FOUND")
            self.assertEqual(missing.metrics, {})

            report = root / "report.htm"
            report.write_text(
                "<html><body><table><tr><td>Net Profit</td><td>999999</td></tr>"
                "<tr><td>Total Trades</td><td>3</td></tr></table></body></html>",
                encoding="utf-8",
            )
            parsed = strategy_lab.parse_report(report)
            self.assertTrue(parsed.ok)
            self.assertIn(parsed.status, {"PARSED", "PARSED_PARTIAL"})
            self.assertEqual(parsed.metrics.get("net_profit"), 999999)
            self.assertEqual(parsed.metrics.get("transactions"), 3)
            self.assertIsNone(parsed.metrics.get("profit_factor"))
            self.assertIsNone(parsed.metrics.get("max_drawdown"))

            # Bukan laporan HTML: parser menolak, tidak menebak dari teks/log.
            text_report = root / "report.txt"
            text_report.write_text("Net Profit: 999999", encoding="utf-8")
            rejected = strategy_lab.parse_report(text_report)
            self.assertEqual(rejected.status, "NOT_A_REPORT")
            self.assertEqual(rejected.metrics, {})

    def test_request_run_does_not_spawn_process(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = make_ea(root)
            make_rules(ea)
            with mock.patch("subprocess.Popen", side_effect=AssertionError("Popen should not be called")):
                result = strategy_lab.request_run(
                    make_config(ea),
                    eas=[ea],
                    rules_statuses=[strategy_lab.inspect_rules(ea)],
                    runner_enabled=False,
                    allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
                    allowed_ea_paths=[ea.path],
                )
            self.assertFalse(result.ok)
            self.assertEqual(result.status, "BLOCKED")
            self.assertIn("RUNNER_NOT_ENABLED", result.reasons)

    def test_assess_without_ea_is_blocked(self):
        assessment = strategy_lab.assess_lab(
            eas=[],
            rules_statuses=[],
            config=None,
            runner_enabled=False,
        )
        self.assertFalse(assessment.can_run)
        self.assertEqual(assessment.status, "BLOCKED")
        self.assertIn("NO_EA_FOUND", assessment.reasons)
        self.assertIn("NO_ATLAS_EA", assessment.reasons)
        self.assertIn("RUNNER_NOT_ENABLED", assessment.reasons)


if __name__ == "__main__":
    unittest.main()