from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from atlas import storage
from atlas.analysis import analyze
from atlas.config import load_settings
from atlas.mt5_client import Candle, SymbolSpec
from atlas.risk import calculate_position_size


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        base = load_settings()
        self.settings = replace(
            base,
            root=root,
            data_dir=root / "data",
            log_dir=root / "logs",
            db_path=root / "data" / "atlas.sqlite3",
        )
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        storage.init_db(self.settings.db_path)
        self._conn_cm = storage.connect(self.settings.db_path)
        self.conn = self._conn_cm.__enter__()
        self.addCleanup(self._conn_cm.__exit__, None, None, None)

    def test_candles_dedup_and_recent(self):
        candles = [
            Candle(1000 + i, 1.0, 1.1, 0.9, 1.05, 10) for i in range(50)
        ]
        inserted = storage.insert_candles(self.conn, "EURUSD", "M15", candles)
        self.assertEqual(inserted, 50)
        again = storage.insert_candles(self.conn, "EURUSD", "M15", candles)
        self.assertEqual(again, 0)
        rows = storage.candles_for(self.conn, "EURUSD", "M15", 10)
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0]["ts"], 1000 + 40)

    def test_save_analysis_and_risk(self):
        candles = [Candle(2000 + i, 1.10, 1.11, 1.09, 1.105, 100) for i in range(120)]
        result = analyze("EURUSD", "H1", candles, self.settings.risk, now_ts=2000 + 119)
        risk = calculate_position_size(
            spec=SymbolSpec(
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
            ),
            entry=1.10500,
            stop=1.10500 - 0.00200,
            equity=10000.0,
            risk_pct=0.5,
        )
        analysis_id, risk_id = storage.save_analysis(self.conn, result, risk, simulation=True)
        self.assertGreater(analysis_id, 0)
        self.assertGreater(risk_id, 0)

        recent = storage.recent_analyses(self.conn, 5)
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["symbol"], "EURUSD")
        self.assertEqual(recent[0]["risk"]["lots"], risk.lots)
        self.assertEqual(recent[0]["simulation"], 1)
        self.assertEqual(len(recent[0]["reasons"]), len(result.reasons))

        risks = storage.recent_risk(self.conn, 5)
        self.assertEqual(risks[0]["status"], risk.status)
        self.assertEqual(risks[0]["lots"], risk.lots)

    def test_audit_and_commands_roundtrip(self):
        storage.record_audit(self.conn, "test_event", {"hello": "world"}, symbol="EURUSD", timeframe="M15", ts=1234567890)
        storage.record_command(self.conn, "START", "test", "OK", {"from": "STOPPED", "message": "ok"})
        audit = storage.recent_audit(self.conn, 5)
        self.assertEqual(audit[0]["event"], "test_event")
        self.assertEqual(audit[0]["detail"]["hello"], "world")
        commands = storage.recent_commands(self.conn, 5)
        self.assertEqual(commands[0]["command"], "START")
        self.assertEqual(commands[0]["result"], "OK")

    def test_meta_and_equity_peak(self):
        storage.meta_set(self.conn, "day_start_balance", "10000")
        self.assertEqual(storage.meta_get(self.conn, "day_start_balance"), "10000")
        storage.save_equity(self.conn, 1, 10000.0, 10100.0, "USD")
        storage.save_equity(self.conn, 2, 10000.0, 9900.0, "USD")
        self.assertAlmostEqual(storage.equity_peak(self.conn), 10100.0)


if __name__ == "__main__":
    unittest.main()