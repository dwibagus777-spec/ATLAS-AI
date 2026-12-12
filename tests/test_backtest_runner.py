from __future__ import annotations

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atlas import backtest_runner, storage, strategy_lab

PROJECT = Path(__file__).resolve().parents[1]
EA_SOURCE = PROJECT / "experts" / "ATLAS_EMA_Trend_Pullback_v0.mq5"
MANIFEST = PROJECT / "experts" / "ATLAS_EMA_Trend_Pullback_v0.rules.json"


def fixture(root: Path):
    experts = root / "experts"
    experts.mkdir(parents=True, exist_ok=True)
    shutil.copy2(EA_SOURCE, experts / EA_SOURCE.name)
    shutil.copy2(MANIFEST, experts / MANIFEST.name)
    compiled = experts / (EA_SOURCE.stem + ".ex5")
    compiled.write_bytes(b"placeholder-compiled-for-tests")
    eas = strategy_lab.scan_ea_dirs([experts], root)
    rules = tuple(strategy_lab.inspect_rules(ea) for ea in eas)
    ea = next(item for item in eas if "ATLAS" in item.name.upper())
    config = strategy_lab.BacktestConfig(
        ea_name=ea.name,
        ea_path=str(ea.path),
        symbol="EURUSDm",
        timeframe="H1",
        from_date="2024-01-01",
        to_date="2024-12-31",
        deposit=100,
        currency="USD",
        model=4,
        forward_mode=0,
        optimization=0,
        parameters={},
    )
    return config, eas, rules


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config, self.eas, self.rules = fixture(self.root)
        self.iso_exe = self.root / "isolated" / "terminal" / "terminal64.exe"
        self.iso_data = self.root / "isolated" / "data"
        self.runner_root = self.root / "runner"
        self.run_dir = self.runner_root / "runs"
        self.state = self.runner_root / "state.json"
        self.db = self.root / "data" / "atlas.sqlite3"
        self.db.parent.mkdir(parents=True, exist_ok=True)
        backtest_runner.configure_db(self.db)
        backtest_runner.RUNNER_ROOT = self.runner_root
        backtest_runner.RUNS_DIR = self.run_dir
        backtest_runner.STATE_PATH = self.state
        backtest_runner.ISOLATED_TERMINAL = self.iso_exe
        backtest_runner.ISOLATED_DATA = self.iso_data

    def test_build_set_uses_defaults_and_overrides(self):
        manifest = strategy_lab.inspect_rules(self.eas[0]).manifest
        self.assertIsNotNone(manifest)
        set_text = backtest_runner._build_set(
            manifest,
            {"InpRiskPercent": 0.25},
            "test.set",
        )
        self.assertIn("InpRiskPercent=0.25", set_text)
        self.assertIn("InpFastEMA=20", set_text)
        self.assertIn("hipotesis eksperimen", set_text.lower())

    def test_build_ini_is_explicit_optimization_zero_and_secret_free(self):
        ini = backtest_runner._build_ini(
            ea_name="ATLAS_EMA_Trend_Pullback_v0",
            ea_ex5=EA_SOURCE,
            symbol="EURUSDm",
            timeframe="H1",
            from_date="2024-01-01",
            to_date="2024-12-31",
            forward_date="2024-09-02",
            model=4,
            forward_mode=4,
            deposit=100,
            currency="USD",
            set_name="test.set",
            report_name="report.htm",
            run_id="run1",
        )
        self.assertIn("Optimization=0", ini)
        self.assertIn("ForwardMode=4", ini)
        self.assertIn("ForwardDate=20240902", ini)
        self.assertNotIn("password", ini.lower())
        self.assertNotIn("token", ini.lower())
        self.assertNotIn("login", ini.lower())

    def test_start_blocked_without_isolation_does_not_spawn(self):
        with mock.patch.object(backtest_runner.subprocess, "Popen", side_effect=AssertionError("Popen should not be called")) as popen:
            result = backtest_runner.start_job(self.config, eas=self.eas, rules_statuses=self.rules)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("ISOLATION_NOT_READY", result["reasons"])
        popen.assert_not_called()

    def test_duplicate_active_job_does_not_spawn(self):
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.state.write_text(
            json.dumps(
                {
                    "job": {
                        "run_id": "running-1",
                        "job_id": "running-1",
                        "status": "RUNNING",
                        "pid": 4321,
                        "started_at": "2026-01-01T00:00:00+00:00",
                    }
                }
            ),
            encoding="utf-8",
        )
        with (
            mock.patch.object(backtest_runner, "_pid_alive", return_value=True),
            mock.patch.object(backtest_runner.subprocess, "Popen", side_effect=AssertionError("Popen should not be called")) as popen,
        ):
            result = backtest_runner.start_job(self.config, eas=self.eas, rules_statuses=self.rules)
        self.assertEqual(result["status"], "DUPLICATE_JOB")
        self.assertIn("JOB_ACTIVE", result["reasons"])
        popen.assert_not_called()

    def test_cancel_without_active_job_does_not_kill(self):
        with mock.patch.object(backtest_runner.subprocess, "run", side_effect=AssertionError("taskkill should not be called")):
            result = backtest_runner.cancel_job("job-1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "NO_ACTIVE_JOB")

    def test_cancel_unverified_pid_does_not_kill(self):
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.state.write_text(
            json.dumps(
                {
                    "job": {
                        "run_id": "job-1",
                        "job_id": "job-1",
                        "status": "RUNNING",
                        "pid": 4321,
                        "process_start_time": "old-start",
                        "command_line": "not-the-isolated-job",
                    }
                }
            ),
            encoding="utf-8",
        )
        with (
            mock.patch.object(backtest_runner, "_pid_alive", return_value=True),
            mock.patch.object(backtest_runner, "_process_start_time", return_value="old-start"),
            mock.patch.object(backtest_runner, "_process_command_line", return_value="not-the-isolated-job"),
            mock.patch.object(backtest_runner.subprocess, "run", side_effect=AssertionError("taskkill should not be called")),
        ):
            result = backtest_runner.cancel_job("job-1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "NOT_OWNED")

    def test_cancel_owned_pid_uses_only_that_pid(self):
        self.run_dir.mkdir(parents=True, exist_ok=True)
        command = f'{self.iso_exe} /portable /config:{self.run_dir / "run-1" / "tester.ini"}'
        self.state.write_text(
            json.dumps(
                {
                    "job": {
                        "run_id": "run-1",
                        "job_id": "job-1",
                        "status": "RUNNING",
                        "pid": 4321,
                        "process_start_time": "same-start",
                        "command_line": command,
                    }
                }
            ),
            encoding="utf-8",
        )
        calls: list[list[str]] = []

        def fake_run(args, **kwargs):
            calls.append(list(args))
            return mock.Mock(returncode=0, stdout="", stderr="")

        with (
            mock.patch.object(backtest_runner, "_pid_alive", return_value=True),
            mock.patch.object(backtest_runner, "_process_start_time", return_value="same-start"),
            mock.patch.object(backtest_runner, "_process_command_line", return_value=command),
            mock.patch.object(backtest_runner.subprocess, "run", side_effect=fake_run),
        ):
            result = backtest_runner.cancel_job("job-1")
        self.assertTrue(result["ok"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], ["taskkill", "/PID", "4321", "/F"])
        self.assertNotIn("/T", calls[0])

    def test_storage_roundtrip_without_credentials(self):
        self.run_dir.mkdir(parents=True, exist_ok=True)
        storage.init_db(self.db)
        cm = storage.connect(self.db)
        conn = cm.__enter__()
        try:
            job = {
                "run_id": "run-storage-1",
                "job_id": "job-storage-1",
                "config": {
                    "symbol": "EURUSDm",
                    "timeframe": "H1",
                    "from_date": "2024-01-01",
                    "to_date": "2024-12-31",
                    "deposit": 100,
                },
                "config_hash": "hash-storage-1",
                "status": "RUNNING",
                "ea_name": self.config.ea_name,
                "ea_path": self.config.ea_path,
                "symbol": "EURUSDm",
                "timeframe": "H1",
                "from_date": "2024-01-01",
                "to_date": "2024-12-31",
                "deposit": 100,
                "currency": "USD",
                "model": 4,
                "forward_mode": 0,
                "forward_date": None,
                "optimization": 0,
                "parameters": {},
                "report_path": str(self.run_dir / "report.htm"),
                "report_status": "PENDING",
                "metrics": {},
                "parser_status": "PENDING",
                "parser_message": "",
                "log_path": str(self.run_dir / "runner.log"),
                "pid": 4321,
                "process_start_time": "start",
                "isolation_note": "test-isolated",
                "started_at": "2026-01-01T00:00:00+00:00",
                "finished_at": None,
                "error": None,
            }
            run_id = storage.record_backtest_start(conn, job)
            self.assertGreater(run_id, 0)
            storage.finish_backtest(
                conn,
                job["run_id"],
                status="FINISHED",
                report_path=str(self.run_dir / "report.htm"),
                report_status="PARSED",
                metrics={"net_profit": 1.5, "transactions": 2},
                parser_status="PARSED",
                parser_message="",
                finished_at="2026-01-01T01:00:00+00:00",
            )
            rows = storage.recent_backtests(conn, limit=5)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["label"], storage.LAB_BACKTEST_LABEL)
            self.assertEqual(row["metrics"].get("net_profit"), 1.5)
            self.assertEqual(row["metrics"].get("transactions"), 2)
            self.assertEqual(row["status"], "FINISHED")
            raw = json.dumps(rows, default=str).lower()
            for secret in ("password", "token", "login"):
                self.assertNotIn(secret, raw)
        finally:
            cm.__exit__(None, None, None)

    def test_status_reports_isolation_blocker_and_manual_steps(self):
        status = backtest_runner.status()
        self.assertFalse(status["ready"])
        self.assertIn("ISOLATION_NOT_READY", status["reasons"])
        self.assertTrue(status["manual_steps"])


if __name__ == "__main__":
    unittest.main()