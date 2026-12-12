from __future__ import annotations

import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from atlas import storage
from atlas.config import RiskLimits, load_settings
from atlas.engine import Engine
from atlas.monitor import Monitor, MonitorState
from atlas.mt5_client import Deal, DemoViolation, MockMt5Client


def make_settings(tmp: Path, **overrides) -> replace:
    base = load_settings()
    data = tmp / "data"
    logs = tmp / "logs"
    data.mkdir(parents=True, exist_ok=True)
    return replace(
        base,
        root=tmp,
        data_dir=data,
        log_dir=logs,
        db_path=data / "atlas.sqlite3",
        backend="mock",
        refresh_seconds=1,
        dashboard_port=0,
        **overrides,
    )


class LosingClient(MockMt5Client):
    def realized_between(self, start_ts: int, end_ts: int):
        return [Deal(time=int(end_ts), symbol="EURUSD", entry="OUT", volume=1.0, net_profit=-500.0)]


class DemoViolationClient(MockMt5Client):
    def account(self):
        raise DemoViolation("Akun bukan demo (mode REAL).")


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = make_settings(Path(self.tmp.name))
        storage.init_db(self.settings.db_path)
        self.client = MockMt5Client(self.settings.symbols)
        self.engine = Engine(self.client, self.settings, self.settings.db_path)
        self.monitor = Monitor(self.engine, self.settings)

    def tearDown(self):
        self.monitor.stop_loop()

    def test_state_transitions_and_rejections(self):
        self.assertEqual(self.monitor.state, MonitorState.STOPPED)

        ok, _ = self.monitor.request_command("START")
        self.assertTrue(ok)
        self.assertEqual(self.monitor.state, MonitorState.RUNNING)

        ok, _ = self.monitor.request_command("PAUSE")
        self.assertTrue(ok)
        self.assertEqual(self.monitor.state, MonitorState.PAUSED)

        ok, _ = self.monitor.request_command("PAUSE")
        self.assertFalse(ok)

        ok, _ = self.monitor.request_command("START")
        self.assertTrue(ok)
        self.assertEqual(self.monitor.state, MonitorState.RUNNING)

        ok, _ = self.monitor.request_command("EMERGENCY")
        self.assertTrue(ok)
        self.assertEqual(self.monitor.state, MonitorState.EMERGENCY_STOP)

        ok, _ = self.monitor.request_command("START")
        self.assertFalse(ok, "START harus ditolak saat Emergency Stop")

        ok, _ = self.monitor.request_command("STOP")
        self.assertTrue(ok)
        self.assertEqual(self.monitor.state, MonitorState.STOPPED)

        ok, _ = self.monitor.request_command("STOP")
        self.assertFalse(ok)

    def test_commands_are_persisted(self):
        self.monitor.request_command("START")
        self.monitor.request_command("STOP")
        with storage.connect(self.settings.db_path) as conn:
            commands = storage.recent_commands(conn, 10)
        self.assertEqual(len(commands) >= 2, True)
        self.assertEqual({c["command"] for c in commands}, {"START", "STOP"})

    def test_emergency_when_gate_blocked(self):
        settings = replace(
            self.settings,
            risk=RiskLimits(daily_loss_limit_pct=2.0, drawdown_limit_pct=8.0, total_open_risk_pct=1.5),
        )
        engine = Engine(LosingClient(settings.symbols), settings, settings.db_path)
        monitor = Monitor(engine, settings)
        try:
            monitor.start_loop()
            deadline = time.time() + 10
            while time.time() < deadline and monitor.state is not MonitorState.EMERGENCY_STOP:
                time.sleep(0.1)
            self.assertEqual(monitor.state, MonitorState.EMERGENCY_STOP)
            self.assertIsNotNone(monitor.status()["last_error"])
        finally:
            monitor.stop_loop()

    def test_emergency_on_demo_violation(self):
        settings = self.settings
        engine = Engine(DemoViolationClient(settings.symbols), settings, settings.db_path)
        monitor = Monitor(engine, settings)
        try:
            monitor.start_loop()
            deadline = time.time() + 10
            while time.time() < deadline and monitor.state is not MonitorState.EMERGENCY_STOP:
                time.sleep(0.1)
            self.assertEqual(monitor.state, MonitorState.EMERGENCY_STOP)
            self.assertIn("demo", (monitor.status()["last_error"] or "").lower())
        finally:
            monitor.stop_loop()


if __name__ == "__main__":
    unittest.main()