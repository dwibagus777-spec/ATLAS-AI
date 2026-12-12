from __future__ import annotations

import copy
import json
import re
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atlas import research_catalog, storage
from atlas.config import load_settings
from atlas.dashboard import make_server
from atlas.engine import Engine
from atlas.monitor import Monitor
from atlas.mt5_client import MockMt5Client
from dataclasses import replace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "research" / "strategy_catalog.json"
CATALOG_MD = PROJECT_ROOT / "research" / "strategy_catalog.md"
FORBIDDEN_ORDER_PATTERNS = (
    r"\bOrderSend\s*\(",
    r"\bOrderSendAsync\s*\(",
    r"\bOrderModify\s*\(",
    r"\bPositionOpen\s*\(",
    r"\bmt5\.order_send\s*\(",
    r"\bCTrade\b",
    r"\btrade\.(Buy|Sell|PositionClose)\s*\(",
)


def _load_real() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def _candidate(data: dict, candidate_id: str) -> dict:
    return next(item for item in data["candidates"] if item["id"] == candidate_id)


class ResearchCatalogTests(unittest.TestCase):
    def test_real_catalog_is_valid_and_has_expected_decisions(self):
        data = _load_real()
        self.assertEqual(research_catalog.validate_catalog(data), [])
        by_id = {item["id"]: item for item in data["candidates"]}
        self.assertIn("kestrelquant-mt5-ea-framework", by_id)
        self.assertIn("geraked-metatrader5", by_id)
        self.assertEqual(by_id["kestrelquant-mt5-ea-framework"]["decision"], "accept")
        self.assertEqual(by_id["geraked-metatrader5"]["decision"], "reject")
        self.assertEqual(by_id["geraked-metatrader5"]["status"], "audited")
        self.assertTrue(by_id["geraked-metatrader5"]["audit"]["risks_checked"]["grid"])

    def test_payload_is_read_only_and_not_live(self):
        payload = research_catalog.research_payload()
        self.assertTrue(payload["available"])
        self.assertFalse(payload["live_enabled"])
        self.assertEqual(len(payload["candidates"]), 2)
        for candidate in payload["candidates"]:
            self.assertFalse(candidate["live_enabled"])
            self.assertIn(candidate["status"], research_catalog.ALLOWED_STATUS)
            self.assertIn(candidate["decision"], research_catalog.DECISIONS)

    def test_grid_risk_requires_reject(self):
        data = _load_real()
        candidate = _candidate(data, "kestrelquant-mt5-ea-framework")
        candidate["audit"]["risks_checked"]["grid"] = True
        candidate["decision"] = "accept"
        errors = research_catalog.validate_catalog(data)
        self.assertTrue(any("wajib decision 'reject'" in error for error in errors))

    def test_ignorable_stop_loss_requires_reject(self):
        data = _load_real()
        candidate = _candidate(data, "kestrelquant-mt5-ea-framework")
        candidate["audit"]["risks_checked"]["stop_loss_ignorable"] = True
        candidate["decision"] = "accept"
        errors = research_catalog.validate_catalog(data)
        self.assertTrue(any("SL yang bisa diabaikan" in error for error in errors))

    def test_no_lot_cap_requires_reject(self):
        data = _load_real()
        candidate = _candidate(data, "kestrelquant-mt5-ea-framework")
        candidate["audit"]["risks_checked"]["lot_cap"] = False
        candidate["decision"] = "accept"
        errors = research_catalog.validate_catalog(data)
        self.assertTrue(any("lot tanpa cap" in error for error in errors))

    def test_missing_license_is_rejected(self):
        data = _load_real()
        candidate = _candidate(data, "kestrelquant-mt5-ea-framework")
        candidate["license"]["id"] = ""
        with self.assertRaises(research_catalog.CatalogError):
            research_catalog.validate_catalog(data)

    def test_unknown_license_is_rejected(self):
        data = _load_real()
        candidate = _candidate(data, "kestrelquant-mt5-ea-framework")
        candidate["license"]["id"] = "Commons-Closure"
        errors = research_catalog.validate_catalog(data)
        self.assertTrue(any("tidak dikenal" in error for error in errors))

    def test_bad_commit_sha_is_rejected(self):
        data = _load_real()
        _candidate(data, "kestrelquant-mt5-ea-framework")["commit_sha"] = "abc123"
        errors = research_catalog.validate_catalog(data)
        self.assertTrue(any("commit_sha" in error for error in errors))

    def test_tested_status_requires_backtest_evidence(self):
        data = _load_real()
        candidate = _candidate(data, "kestrelquant-mt5-ea-framework")
        candidate["status"] = "tested"
        candidate["audit"].pop("backtest_evidence", None)
        with self.assertRaises(research_catalog.CatalogError):
            research_catalog.validate_catalog(data)

    def test_markdown_catalog_covers_both_commits_and_rejection(self):
        text = CATALOG_MD.read_text(encoding="utf-8")
        self.assertIn("90a2e398151053dca54c09ae29740af39b05b0ae", text)
        self.assertIn("d3eb29c382acf715727d5cd6a0414151e821fc2d", text)
        self.assertIn("reject", text.lower())
        self.assertIn("Strategy Tester", text)

    def test_research_and_dashboard_have_no_order_path(self):
        files = [
            PROJECT_ROOT / "atlas" / "research_catalog.py",
            PROJECT_ROOT / "atlas" / "dashboard.py",
        ]
        for path in files:
            text = path.read_text(encoding="utf-8")
            for pattern in FORBIDDEN_ORDER_PATTERNS:
                self.assertIsNone(
                    re.search(pattern, text),
                    f"{path.name} memuat jalur order: {pattern}",
                )


class ResearchApiTests(unittest.TestCase):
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

    def get(self, path: str):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_research_page_and_api_are_read_only(self):
        status, body = self.get("/lab/research")
        self.assertEqual(status, 200)
        self.assertIn("Katalog kandidat", body)
        self.assertIn("tanpa jalur order", body)

        status, body = self.get("/api/lab/research")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["available"])
        self.assertFalse(data["live_enabled"])
        self.assertEqual(len(data["candidates"]), 2)
        rejected = [c for c in data["candidates"] if c["decision"] == "reject"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["id"], "geraked-metatrader5")

        status, body = self.get("/lab")
        self.assertEqual(status, 200)
        self.assertIn("/lab/research", body)


if __name__ == "__main__":
    unittest.main()