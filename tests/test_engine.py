from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from atlas import storage
from atlas.config import load_settings
from atlas.engine import Engine
from atlas.mt5_client import MockMt5Client


class TrackingClient(MockMt5Client):
    def __init__(self) -> None:
        super().__init__()
        self.ensure_calls = 0

    def ensure_connected(self) -> None:
        self.ensure_calls += 1
        super().ensure_connected()


class EngineWiringTests(unittest.TestCase):
    def test_cycle_ensures_connection_before_reading(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = replace(
                load_settings(),
                root=root,
                data_dir=root / "data",
                log_dir=root / "logs",
                db_path=root / "data" / "atlas.sqlite3",
                backend="mock",
            )
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            storage.init_db(settings.db_path)
            client = TrackingClient()
            engine = Engine(client, settings, settings.db_path)

            result = engine.cycle()

            self.assertEqual(client.ensure_calls, 1)
            self.assertGreater(result.analyses_ok, 0)
            self.assertEqual(result.gate is not None and result.gate.status, "OK")


if __name__ == "__main__":
    unittest.main()