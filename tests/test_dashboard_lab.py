from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atlas import storage, strategy_lab
from atlas.config import load_settings
from atlas.dashboard import make_server
from atlas.engine import Engine
from atlas.monitor import Monitor
from atlas.mt5_client import MockMt5Client


class DashboardLabTests(unittest.TestCase):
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
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True
        )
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
                return resp.status, (body if path in ("/", "/lab") else json.loads(body) if body else {})
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8")
            exc.close()
            return exc.code, (body if path in ("/", "/lab") else json.loads(body) if body else {})

    def _fake_ea(self, root: Path) -> strategy_lab.EAInfo:
        ea_path = root / "experts" / "Fixture.ex5"
        ea_path.parent.mkdir(parents=True, exist_ok=True)
        ea_path.write_bytes(b"placeholder")
        return strategy_lab.EAInfo(
            name="Fixture",
            path=str(ea_path),
            compiled_path=None,
            scope="project",
            kind="ex5",
            size_bytes=0,
            modified="",
            source_available=False,
            has_tester_guard=None,
            grid_indicators=(),
            notes=("fixture uji",),
        )

    def _payload(self, ea: strategy_lab.EAInfo, **overrides) -> dict:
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
        return values

    def test_lab_page_and_status_are_blocked(self):
        status, body = self.request("/lab")
        self.assertEqual(status, 200)
        self.assertIn("Strategy Lab", body)
        self.assertIn("DIBATALKAN", body)

        status, data = self.request("/api/lab")
        self.assertEqual(status, 200)
        self.assertFalse(data["can_run"])
        self.assertTrue(data["reasons"])
        self.assertTrue(data["runner_enabled"])
        self.assertFalse(data["runner_ready"])
        self.assertFalse(data["job"]["active"])
        self.assertIn("inspection", data)

    def test_lab_run_is_blocked_and_cancel_refuses(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = self._fake_ea(root)
            rules = strategy_lab.RulesStatus(
                ea.path,
                None,
                None,
                strategy_lab.REQUIRED_RULES,
                None,
            )
            with (
                mock.patch.object(strategy_lab, "discover_eas", return_value=(ea,)),
                mock.patch.object(strategy_lab, "inspect_rules", return_value=rules),
            ):
                status, data = self.request("/api/lab/run", "POST", self._payload(ea))
                self.assertEqual(status, 409)
                self.assertFalse(data["ok"])
                self.assertFalse(data["can_run"])
                self.assertFalse(data["job"]["active"])
                self.assertIn("NO_RULES_MANIFEST", data["reasons"])

                status, data = self.request("/api/lab/cancel", "POST", {"job_id": "job-1"})
                self.assertEqual(status, 409)
                self.assertFalse(data["ok"])
                self.assertEqual(data["reason"], "NO_ACTIVE_JOB")

    def test_lab_start_blocked_does_not_spawn(self):
        with mock.patch("atlas.backtest_runner.subprocess.Popen", side_effect=AssertionError("Popen should not be called")):
            eas = strategy_lab.discover_eas()
            ea = next(item for item in eas if "ATLAS" in item.name.upper())
            status, data = self.request(
                "/api/lab/run",
                "POST",
                self._payload(ea, start=True),
            )
            self.assertEqual(status, 409)
            self.assertFalse(data["ok"])
            self.assertFalse(data["job"]["active"])

    def test_lab_run_invalid_config_is_400(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ea = self._fake_ea(root)
            rules = strategy_lab.RulesStatus(ea.path, None, None, strategy_lab.REQUIRED_RULES, None)
            with (
                mock.patch.object(strategy_lab, "discover_eas", return_value=(ea,)),
                mock.patch.object(strategy_lab, "inspect_rules", return_value=rules),
            ):
                status, data = self.request(
                    "/api/lab/run",
                    "POST",
                    self._payload(ea, from_date="2024-12-31", to_date="2024-01-01"),
                )
                self.assertEqual(status, 400)
                self.assertFalse(data["ok"])
                self.assertTrue(data["errors"])


if __name__ == "__main__":
    unittest.main()