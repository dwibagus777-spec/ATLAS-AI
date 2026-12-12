from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from atlas.config import ConfigError, load_settings


class ConfigTests(unittest.TestCase):
    def test_defaults_and_limits(self):
        settings = load_settings()
        self.assertEqual(settings.symbols, ("EURUSD", "GBPUSD", "USDJPY", "XAUUSD"))
        self.assertEqual(settings.timeframes, ("M1", "M5", "M15", "M30", "H1", "H4", "D1"))
        self.assertAlmostEqual(settings.risk.risk_normal_pct, 0.5)
        self.assertAlmostEqual(settings.risk.risk_selected_pct, 0.75)
        self.assertAlmostEqual(settings.risk.total_open_risk_pct, 1.5)
        self.assertAlmostEqual(settings.risk.daily_loss_limit_pct, 2.0)
        self.assertAlmostEqual(settings.risk.drawdown_limit_pct, 8.0)

    def test_invalid_timeframe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.toml").write_text(
                '[app]\ntimeframes = ["M1", "X1"]\n', encoding="utf-8"
            )
            with self.assertRaises(ConfigError):
                load_settings(root)

    def test_risk_order_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.toml").write_text(
                "[risk]\nrisk_normal_pct = 1.0\nrisk_selected_pct = 0.75\n",
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_settings(root)

    def test_dashboard_host_must_be_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.toml").write_text('[dashboard]\nhost = "0.0.0.0"\n', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_settings(root)

    def test_local_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.toml").write_text("[dashboard]\nport = 9000\n", encoding="utf-8")
            (root / "config.local.toml").write_text("[dashboard]\nport = 9100\n", encoding="utf-8")
            settings = load_settings(root)
            self.assertEqual(settings.dashboard_port, 9100)

    def test_unknown_backend_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.toml").write_text('[app]\nbackend = "live"\n', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_settings(root)


if __name__ == "__main__":
    unittest.main()