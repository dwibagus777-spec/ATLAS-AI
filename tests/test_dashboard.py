from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from atlas import storage
from atlas.config import load_settings
from atlas.dashboard import make_server
from atlas.engine import Engine
from atlas.monitor import Monitor
from atlas.mt5_client import MockMt5Client


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.settings = replace(
            load_settings(),
            root=root,
            data_dir=root / "data",
            log_dir=root / "logs",
            db_path=root / "data" / "atlas.sqlite3",
            backend="mock",
            refresh_seconds=1,
            dashboard_port=0,
        )
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        storage.init_db(self.settings.db_path)
        self.client = MockMt5Client(self.settings.symbols)
        self.engine = Engine(self.client, self.settings, self.settings.db_path)
        self.monitor = Monitor(self.engine, self.settings)
        self.server = make_server(self.settings, self.monitor)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.monitor.stop_loop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.client.shutdown()

    def request(self, path: str, method: str = "GET", payload: dict | None = None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = resp.read().decode("utf-8")
                return resp.status, (body if path == "/" else json.loads(body) if body else {})
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8")
            exc.close()
            return exc.code, (body if path == "/" else json.loads(body) if body else {})

    def wait_state(self, desired, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            status, data = self.request("/api/status")
            if status == 200 and data["monitor"]["state"] == desired:
                return data
            time.sleep(0.1)
        return {}

    def test_index_and_health(self):
        status, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("ATLAS AI", body)
        status, health = self.request("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["ok"])
        self.assertTrue(health["simulation_mode"])

    def test_status_initially_stopped(self):
        status, data = self.request("/api/status")
        self.assertEqual(status, 200)
        self.assertEqual(data["monitor"]["state"], "STOPPED")
        self.assertEqual(data["backend"], "mock")
        self.assertEqual(data["limits"]["daily_loss_limit_pct"], 2.0)
        self.assertIsNone(data["monitor"]["account"])

    def test_start_pause_stop_via_api(self):
        status, data = self.request("/api/command", "POST", {"command": "START", "actor": "test"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

        data = self.wait_state("RUNNING")
        self.assertEqual(data["monitor"]["state"], "RUNNING")
        deadline = time.time() + 8
        while time.time() < deadline and data["monitor"].get("last_cycle") is None:
            time.sleep(0.2)
            status, data = self.request("/api/status")
        self.assertIsNotNone(data["monitor"]["last_cycle"])

        status, analyses = self.request("/api/analyses?limit=10")
        self.assertEqual(status, 200)
        self.assertGreater(len(analyses["analyses"]), 0)
        first = analyses["analyses"][0]
        self.assertIn("risk", first)
        self.assertIn("lots", first["risk"])

        status, candles = self.request("/api/candles?symbol=EURUSD&timeframe=M5&bars=20")
        self.assertEqual(status, 200)
        self.assertGreater(len(candles["candles"]), 0)

        status, data = self.request("/api/command", "POST", {"command": "PAUSE"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(self.wait_state("PAUSED")["monitor"]["state"], "PAUSED")

        status, data = self.request("/api/command", "POST", {"command": "STOP"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(self.wait_state("STOPPED")["monitor"]["state"], "STOPPED")

    def test_invalid_command_rejected(self):
        status, data = self.request("/api/command", "POST", {"command": "BOGUS"})
        self.assertEqual(status, 409)
        self.assertFalse(data["ok"])

    def test_emergency_requires_stop_then_start(self):
        self.request("/api/command", "POST", {"command": "START"})
        self.wait_state("RUNNING")
        status, data = self.request("/api/command", "POST", {"command": "EMERGENCY"})
        self.assertTrue(data["ok"])
        self.assertEqual(self.wait_state("EMERGENCY_STOP")["monitor"]["state"], "EMERGENCY_STOP")

        status, data = self.request("/api/command", "POST", {"command": "START"})
        self.assertEqual(status, 409)
        self.assertFalse(data["ok"])

        status, data = self.request("/api/command", "POST", {"command": "STOP"})
        self.assertTrue(data["ok"])
        self.assertEqual(self.wait_state("STOPPED")["monitor"]["state"], "STOPPED")


if __name__ == "__main__":
    unittest.main()