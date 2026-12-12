"""Dashboard lokal HTTP ringan (Python stdlib) untuk ATLAS AI V1.

Semua endpoint diikat ke loopback. Tidak ada autentikasi; jangan membuka
port ini ke jaringan luar.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import backtest_runner, research_catalog, storage, strategy_lab
from .config import Settings
from .monitor import Monitor

log = logging.getLogger("atlas.dashboard")


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":")).encode("utf-8")


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "ATLASAI/1.0"
    protocol_version = "HTTP/1.1"

    # --- HTTP -----------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        try:
            if path == "/":
                self._send_bytes(PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/status":
                self._send_json(self._status())
            elif path == "/api/analyses":
                limit = self._int_param("limit", 100, 1, 500)
                symbol = self._param("symbol")
                timeframe = self._param("timeframe")
                with storage.connect(self.server.settings.db_path) as conn:
                    data = storage.recent_analyses(conn, limit, symbol=symbol, timeframe=timeframe)
                self._send_json({"analyses": data})
            elif path == "/api/risk":
                limit = self._int_param("limit", 50, 1, 500)
                with storage.connect(self.server.settings.db_path) as conn:
                    data = storage.recent_risk(conn, limit)
                self._send_json({"risk": data})
            elif path == "/api/audit":
                limit = self._int_param("limit", 100, 1, 500)
                with storage.connect(self.server.settings.db_path) as conn:
                    data = storage.recent_audit(conn, limit)
                self._send_json({"audit": data})
            elif path == "/api/commands":
                limit = self._int_param("limit", 50, 1, 500)
                with storage.connect(self.server.settings.db_path) as conn:
                    data = storage.recent_commands(conn, limit)
                self._send_json({"commands": data})
            elif path == "/api/candles":
                symbol = self._required_param("symbol")
                timeframe = self._required_param("timeframe")
                bars = self._int_param("bars", 200, 10, 1000)
                with storage.connect(self.server.settings.db_path) as conn:
                    data = storage.candles_for(conn, symbol, timeframe, bars)
                self._send_json({"candles": data})
            elif path == "/lab":
                self._send_bytes(LAB_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/lab/research":
                self._send_bytes(RESEARCH_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/lab/research":
                self._send_json(research_catalog.research_payload())
            elif path == "/api/lab":
                self._send_json(self._lab_payload())
            elif path == "/api/health":
                self._send_json(
                    {
                        "ok": True,
                        "simulation_mode": self.server.settings.mock_mode,
                        "backend": "mock" if self.server.settings.mock_mode else "mt5",
                    }
                )
            else:
                self._send_json({"error": "Not found"}, 404)
        except Exception as exc:  # noqa: BLE001 - dashboard harus tetap responsif
            log.exception("Dashboard error: %s", exc)
            self._send_json({"error": str(exc)}, 500)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw or b"{}")
            if not isinstance(payload, dict):
                raise ValueError("Body harus JSON object.")
            if path == "/api/command":
                command = str(payload.get("command", ""))
                actor = str(payload.get("actor", "dashboard"))[:64]
                ok, message = self.server.monitor.request_command(command, actor=actor)
                self._send_json({"ok": ok, "message": message}, 200 if ok else 409)
            elif path == "/api/lab/run":
                self._handle_lab_run(payload)
            elif path == "/api/lab/cancel":
                self._handle_lab_cancel(payload)
            else:
                self._send_json({"error": "Not found"}, 404)
        except Exception as exc:  # noqa: BLE001
            log.exception("Command error: %s", exc)
            self._send_json({"ok": False, "message": str(exc)}, 400)

    # --- bantu ----------------------------------------------------------------
    def _status(self) -> dict[str, Any]:
        data = self.server.monitor.status()
        risk = self.server.settings.risk
        return {
            "monitor": data,
            "backend": "mock" if self.server.settings.mock_mode else "mt5",
            "limits": {
                "risk_normal_pct": risk.risk_normal_pct,
                "risk_selected_pct": risk.risk_selected_pct,
                "total_open_risk_pct": risk.total_open_risk_pct,
                "daily_loss_limit_pct": risk.daily_loss_limit_pct,
                "drawdown_limit_pct": risk.drawdown_limit_pct,
            },
        }

    def _lab_payload(self) -> dict[str, Any]:
        eas = strategy_lab.discover_eas()
        rules = [strategy_lab.inspect_rules(ea) for ea in eas]
        assessment = strategy_lab.assess_lab(
            eas=eas,
            rules_statuses=rules,
            config=None,
            config_errors=(),
            runner_enabled=True,
        )
        runner = backtest_runner.status()
        atlas_ea = None
        atlas_manifest = None
        for ea in eas:
            rule = next((item for item in rules if item.ea_path == ea.path), None)
            if rule is None or rule.manifest is None:
                continue
            if "ATLAS" in ea.name.upper() or "InpFastEMA" in rule.manifest.inputs:
                atlas_ea, atlas_manifest = ea, rule.manifest
                break
        reasons = list(assessment.reasons)
        messages = list(assessment.messages)
        if not runner.get("ready"):
            reasons.append("RUNNER_NOT_READY")
        for item in runner.get("messages", []):
            text = str(item)
            if text not in messages:
                messages.append(text)
        if assessment.config is None:
            reasons.append("CONFIG_REQUIRED")
            messages.append("Isi formulir lalu tekan Periksa; konfigurasi belum diisi.")
        can_run = bool(assessment.can_run and runner.get("ready") and assessment.config is not None)
        active = runner.get("active_job")
        job_payload = {
            "active": bool(active),
            "can_cancel": bool(active and active.get("status") == "RUNNING"),
            "message": "Job aktif terisolasi berjalan." if active else "Belum ada job aktif; tidak ada proses yang dihentikan.",
            "job": active,
        }
        return {
            "status": "READY" if can_run else "BLOCKED",
            "can_run": can_run,
            "runner_enabled": True,
            "runner_ready": bool(runner.get("ready")),
            "runner": runner,
            "reasons": list(dict.fromkeys(reasons)),
            "messages": list(dict.fromkeys(messages)),
            "eas": [asdict(ea) for ea in assessment.eas],
            "rules": [asdict(rule) for rule in assessment.rules],
            "required_rules": [
                {"key": key, "label": strategy_lab.REQUIRED_RULE_LABELS.get(key, key)}
                for key in strategy_lab.REQUIRED_RULES
            ],
            "prerequisites": list(strategy_lab.PREREQUISITES)
            + (list(runner.get("manual_steps", [])) if not runner.get("ready") else []),
            "atlas": {
                "ea": asdict(atlas_ea) if atlas_ea is not None else None,
                "manifest": asdict(atlas_manifest) if atlas_manifest is not None else None,
            },
            "symbols": list(strategy_lab.DEFAULT_SYMBOLS),
            "timeframes": list(strategy_lab.TIMEFRAMES),
            "models": [{"value": key, "label": label} for key, label in strategy_lab.MODELS.items()],
            "forward_modes": [
                {"value": key, "label": label} for key, label in strategy_lab.FORWARD_MODES.items()
            ],
            "inspection": strategy_lab.mt5_inspection(),
            "job": job_payload,
            "recent_backtests": runner.get("recent_backtests", []),
            "config": asdict(assessment.config) if assessment.config is not None else None,
            "note": (
                "Runner Strategy Tester terisolasi aktif, tetapi siap menjalankan hanya bila "
                "instalasi/data folder terisolasi, EA .ex5, dan verifikasi launch tersedia. "
                "Jika belum siap, tombol Mulai tidak aktif dan tidak ada proses yang dimulai. "
                "Hasil backtest historis bukan jaminan hasil live; label: " + storage.LAB_BACKTEST_LABEL
            ),
        }

    def _config_from_payload(self, payload: dict[str, Any]) -> strategy_lab.BacktestConfig:
        parameters = payload.get("parameters") or {}
        if not isinstance(parameters, dict):
            raise ValueError("Parameter harus berupa objek JSON.")
        raw_deposit = payload.get("deposit", 0)
        if isinstance(raw_deposit, bool):
            raise ValueError("Deposit harus angka, bukan boolean.")
        try:
            deposit = float(raw_deposit)
            model = int(payload.get("model", 0))
            forward_mode = int(payload.get("forward_mode", 0))
            optimization = int(payload.get("optimization", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError("Deposit/model/forward_mode/optimization harus angka.") from exc
        return strategy_lab.BacktestConfig(
            ea_name=str(payload.get("ea_name", "")),
            ea_path=str(payload.get("ea_path", "")),
            symbol=str(payload.get("symbol", "")),
            timeframe=str(payload.get("timeframe", "")),
            from_date=str(payload.get("from_date", "")),
            to_date=str(payload.get("to_date", "")),
            deposit=deposit,
            currency=str(payload.get("currency", "")).upper(),
            model=model,
            forward_mode=forward_mode,
            optimization=optimization,
            parameters=parameters,
        )

    def _handle_lab_run(self, payload: dict[str, Any]) -> None:
        config = self._config_from_payload(payload)
        eas = strategy_lab.discover_eas()
        rules = [strategy_lab.inspect_rules(ea) for ea in eas]
        effective = strategy_lab.effective_config(config)
        allowed_ea_paths = {ea.path for ea in eas}
        errors = strategy_lab.validate_backtest_config(
            effective,
            allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
            allowed_ea_paths=allowed_ea_paths,
        )
        runner = backtest_runner.status()
        base = {
            "ok": False,
            "status": "BLOCKED",
            "can_run": False,
            "reasons": [],
            "messages": [],
            "errors": [],
            "config_hash": strategy_lab._config_hash(effective),
            "config": asdict(effective),
            "runner": runner,
            "runner_ready": bool(runner.get("ready")),
            "job": runner.get("active_job")
            or {"active": False, "can_cancel": False, "message": "Belum ada job aktif; tidak ada proses yang dihentikan."},
            "recent_backtests": runner.get("recent_backtests", []),
        }
        if errors:
            with storage.connect(self.server.settings.db_path) as conn:
                storage.record_audit(
                    conn,
                    "backtest_run_blocked",
                    {
                        "status": "INVALID_CONFIG",
                        "errors": list(errors),
                        "config_hash": base["config_hash"],
                        "config": {
                            "ea_name": config.ea_name,
                            "ea_path": config.ea_path,
                            "symbol": config.symbol,
                            "timeframe": config.timeframe,
                            "from_date": config.from_date,
                            "to_date": config.to_date,
                            "deposit": config.deposit,
                            "currency": config.currency,
                            "model": config.model,
                            "forward_mode": config.forward_mode,
                            "optimization": config.optimization,
                            "parameters": config.parameters,
                        },
                    },
                    symbol=config.symbol or None,
                    timeframe=config.timeframe or None,
                )
            self._send_json(
                {
                    **base,
                    "status": "INVALID_CONFIG",
                    "reasons": ["INVALID_CONFIG"],
                    "messages": list(errors),
                    "errors": list(errors),
                },
                400,
            )
            return
        assessment = strategy_lab.assess_lab(
            eas=eas,
            rules_statuses=rules,
            config=effective,
            config_errors=(),
            runner_enabled=True,
        )
        if not assessment.can_run:
            with storage.connect(self.server.settings.db_path) as conn:
                storage.record_audit(
                    conn,
                    "backtest_run_blocked",
                    {
                        "status": "BLOCKED",
                        "reasons": list(assessment.reasons),
                        "messages": list(assessment.messages),
                        "config_hash": base["config_hash"],
                        "config": {
                            "ea_name": config.ea_name,
                            "ea_path": config.ea_path,
                            "symbol": config.symbol,
                            "timeframe": config.timeframe,
                            "from_date": config.from_date,
                            "to_date": config.to_date,
                            "deposit": config.deposit,
                            "currency": config.currency,
                            "model": config.model,
                            "forward_mode": config.forward_mode,
                            "optimization": config.optimization,
                            "parameters": config.parameters,
                        },
                    },
                    symbol=config.symbol or None,
                    timeframe=config.timeframe or None,
                )
            self._send_json(
                {
                    **base,
                    "status": "BLOCKED",
                    "reasons": list(assessment.reasons),
                    "messages": list(assessment.messages),
                    "errors": [],
                },
                409,
            )
            return
        if not payload.get("start"):
            self._send_json(
                {
                    "ok": True,
                    "status": "READY_TO_START",
                    "can_run": True,
                    "reasons": [],
                    "messages": ["Konfigurasi dan EA/aturan valid. Periksa ringkasan, lalu aktifkan Mulai."],
                    "errors": [],
                    "config_hash": base["config_hash"],
                    "config": asdict(effective),
                    "runner": runner,
                    "runner_ready": bool(runner.get("ready")),
                    "job": runner.get("active_job"),
                    "recent_backtests": runner.get("recent_backtests", []),
                },
                200,
            )
            return
        result = backtest_runner.start_job(config, eas=eas, rules_statuses=rules)
        with storage.connect(self.server.settings.db_path) as conn:
            storage.record_audit(
                conn,
                "backtest_run_started" if result.get("ok") else "backtest_run_blocked",
                {
                    "status": result.get("status"),
                    "reasons": list(result.get("reasons", [])),
                    "messages": list(result.get("messages", [])),
                    "errors": list(result.get("errors", [])),
                    "config_hash": result.get("config_hash", base["config_hash"]),
                    "config": {
                        "ea_name": config.ea_name,
                        "ea_path": config.ea_path,
                        "symbol": config.symbol,
                        "timeframe": config.timeframe,
                        "from_date": config.from_date,
                        "to_date": config.to_date,
                        "deposit": config.deposit,
                        "currency": config.currency,
                        "model": config.model,
                        "forward_mode": config.forward_mode,
                        "optimization": config.optimization,
                        "parameters": config.parameters,
                    },
                },
                symbol=config.symbol or None,
                timeframe=config.timeframe or None,
            )
        runner_after = backtest_runner.status()
        self._send_json(
            {
                "ok": bool(result.get("ok")),
                "status": result.get("status", "BLOCKED"),
                "can_run": bool(result.get("ok")),
                "reasons": list(result.get("reasons", [])),
                "messages": list(result.get("messages", [])),
                "errors": list(result.get("errors", [])),
                "config_hash": result.get("config_hash", base["config_hash"]),
                "config": asdict(effective),
                "runner": runner_after,
                "runner_ready": bool(runner_after.get("ready")),
                "job": result.get("job") or base["job"],
                "recent_backtests": runner_after.get("recent_backtests", []),
            },
            202 if result.get("ok") else 409,
        )

    def _handle_lab_cancel(self, payload: dict[str, Any]) -> None:
        job_id = payload.get("job_id")
        result = backtest_runner.cancel_job(str(job_id) if job_id not in (None, "") else None)
        with storage.connect(self.server.settings.db_path) as conn:
            storage.record_audit(
                conn,
                "backtest_cancel" if result.get("ok") else "backtest_cancel_blocked",
                {
                    "reason": result.get("reason"),
                    "job_id": job_id,
                    "message": result.get("message"),
                },
            )
        runner_after = backtest_runner.status()
        self._send_json(
            {
                "ok": bool(result.get("ok")),
                "reason": result.get("reason"),
                "message": result.get("message"),
                "can_cancel": bool(result.get("ok")),
                "job": result.get("job"),
                "runner": runner_after,
                "runner_ready": bool(runner_after.get("ready")),
                "recent_backtests": runner_after.get("recent_backtests", []),
            },
            200 if result.get("ok") else 409,
        )

    def _param(self, name: str) -> str | None:
        from urllib.parse import parse_qs, urlparse

        qs = parse_qs(urlparse(self.path).query)
        values = qs.get(name)
        return values[0] if values else None

    def _required_param(self, name: str) -> str:
        value = self._param(name)
        if not value:
            raise ValueError(f"Parameter wajib hilang: {name}")
        return value

    def _int_param(self, name: str, default: int, low: int, high: int) -> int:
        from urllib.parse import parse_qs, urlparse

        qs = parse_qs(urlparse(self.path).query)
        raw = qs.get(name, [str(default)])[0]
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValueError(f"Parameter harus angka bulat: {name}") from exc
        return max(low, min(high, value))

    def _send_json(self, payload: dict[str, Any], code: int = 200) -> None:
        body = _json_bytes(payload)
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, body: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        log.info("%s - %s", self.address_string(), fmt % args)


class DashboardServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, settings: Settings, monitor: Monitor) -> None:
        super().__init__((settings.dashboard_host, settings.dashboard_port), DashboardHandler)
        self.settings = settings
        self.monitor = monitor
        backtest_runner.configure_db(settings.db_path)


def make_server(settings: Settings, monitor: Monitor) -> DashboardServer:
    return DashboardServer(settings, monitor)


PAGE = """<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ATLAS AI V1 - Dashboard</title>
<style>
  :root {
    --bg: #0e1116; --card: #161b22; --card2: #1c2230; --line: #21262d;
    --text: #e6edf3; --muted: #8b949e; --accent: #4c9aff; --ok: #2ea043;
    --warn: #d29922; --danger: #f85149;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text); font: 14px/1.45 system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
  header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; padding: 16px 20px; border-bottom: 1px solid var(--line); background: #11161d; }
  .brand { font-size: 20px; font-weight: 700; letter-spacing: .3px; }
  .brand span { color: var(--accent); }
  .badges { display: flex; gap: 8px; flex-wrap: wrap; }
  .badge { display: inline-block; padding: 4px 10px; border: 1px solid var(--line); border-radius: 999px; background: var(--card2); font-size: 12px; font-weight: 600; }
  .badge.ok { color: #aff; border-color: #238636; background: #12261a; }
  .badge.warn { color: #fdd; border-color: #9e6a03; background: #2a2113; }
  .badge.danger { color: #ffd; border-color: #b62324; background: #2b1414; }
  .navlink { display: inline-block; color: var(--accent); text-decoration: none; font-weight: 600; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--card2); }
  .navlink:hover { background: #2a3038; }
  .disclaimer { padding: 10px 20px; background: #2a2113; color: #f0d9a8; border-bottom: 1px solid #9e6a03; font-size: 13px; }
  main { padding: 18px 20px 40px; display: grid; gap: 16px; max-width: 1280px; margin: 0 auto; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .card.wide { grid-column: 1 / -1; }
  h2 { margin: 0 0 10px; font-size: 15px; text-transform: uppercase; letter-spacing: .6px; color: var(--muted); }
  h3 { margin: 0 0 8px; font-size: 16px; }
  .row { display: flex; justify-content: space-between; gap: 12px; padding: 4px 0; border-bottom: 1px dashed #20262e; }
  .row:last-child { border-bottom: 0; }
  .row span { color: var(--muted); }
  .ok { color: #7ee787; } .warn { color: #e3b341; } .danger { color: #ff7b72; }
  .muted { color: var(--muted); }
  .small { font-size: 12.5px; }
  .reasons { margin: 8px 0 0; padding-left: 18px; color: #c9d1d9; font-size: 12.5px; }
  .warnbox { margin-top: 10px; padding: 8px 10px; background: #2a2113; border: 1px solid #9e6a03; border-radius: 6px; color: #f0d9a8; font-size: 12.5px; }
  .meters { display: grid; gap: 8px; margin-top: 10px; }
  .meter { display: grid; grid-template-columns: 110px 1fr 130px; gap: 8px; align-items: center; font-size: 12px; }
  .track { height: 8px; background: #0d1117; border: 1px solid var(--line); border-radius: 999px; overflow: hidden; }
  .fill { height: 100%; }
  .fill.ok { background: var(--ok); } .fill.warn { background: var(--warn); } .fill.danger { background: var(--danger); } .fill.unknown { background: #30363d; }
  .buttons { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  button { background: #21262d; color: var(--text); border: 1px solid #30363d; border-radius: 6px; padding: 8px 12px; font-weight: 600; cursor: pointer; }
  button:hover:not(:disabled) { background: #2a3038; }
  button:disabled { opacity: .45; cursor: not-allowed; }
  button.danger { background: #4d1111; border-color: #b62324; }
  button.danger:hover:not(:disabled) { background: #611414; }
  .cmdmsg { margin-top: 8px; font-size: 12.5px; min-height: 18px; }
  .tablewrap { overflow: auto; max-height: 420px; border: 1px solid var(--line); border-radius: 8px; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td { padding: 7px 9px; text-align: left; border-bottom: 1px solid #1b2027; white-space: nowrap; }
  th { position: sticky; top: 0; background: #1b2027; color: var(--muted); font-weight: 600; z-index: 1; }
  tbody tr:hover { background: #1b2129; }
  tr.rowclick { cursor: pointer; }
  .detailgrid { display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; align-items: start; }
  @media (max-width: 800px) { .detailgrid { grid-template-columns: 1fr; } }
  .detailgrid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 6px 14px; margin: 8px 0; }
  .detailgrid2 div { display: flex; justify-content: space-between; gap: 10px; border-bottom: 1px dashed #20262e; padding: 3px 0; }
  .detailgrid2 span { color: var(--muted); }
  canvas { width: 100%; height: auto; background: #0d1117; border: 1px solid var(--line); border-radius: 8px; }
  footer { color: var(--muted); font-size: 12px; max-width: 1280px; margin: 0 auto; padding: 0 20px 30px; }
</style>
</head>
<body>
<header>
  <div class="brand">ATLAS AI <span>V1</span></div>
  <div class="badges">
    <span id="modeBadge" class="badge warn">Memeriksa...</span>
    <span id="stateBadge" class="badge">Berhenti</span>
    <a class="navlink" href="/lab">Strategy Lab / Backtest</a>
    <a class="navlink" href="/lab/research">Riset Kandidat</a>
  </div>
</header>
<div class="disclaimer">
  Mode baca-saja. Aplikasi tidak mengirim, mengubah, atau menutup order, dan tidak ada trading otomatis.
  Analisis awal berbasis aturan <strong>bukan</strong> sinyal trading tervalidasi; belum mempertimbangkan semua
  kondisi broker dan belum terbukti menguntungkan. Target 30%/bulan bukan janji dan bukan alasan menaikkan risiko.
</div>
<main>
  <section class="grid">
    <div class="card">
      <h2>Koneksi &amp; akun</h2>
      <div id="conn">Memeriksa...</div>
    </div>
    <div class="card">
      <h2>Gate batas risiko</h2>
      <div id="gate">Memeriksa...</div>
      <div id="meters" class="meters"></div>
    </div>
    <div class="card wide">
      <h2>Pemantauan</h2>
      <div id="monitor">Memeriksa...</div>
      <div class="buttons">
        <button id="btnStart">Mulai (START)</button>
        <button id="btnPause">Jeda (PAUSE)</button>
        <button id="btnStop">Hentikan (STOP)</button>
        <button id="btnEmergency" class="danger">Stop Darurat</button>
      </div>
      <div id="cmdMessage" class="cmdmsg"></div>
    </div>
  </section>

  <section class="card">
    <h2>Analisis terakhir (klik baris untuk detail &amp; chart)</h2>
    <div class="tablewrap">
      <table>
        <thead><tr>
          <th>Waktu</th><th>Simbol</th><th>TF</th><th>Skor</th><th>Confidence</th><th>Kategori</th>
          <th>Volatilitas</th><th>Lot</th><th>Perkiraan risiko</th><th>Pola candle</th>
        </tr></thead>
        <tbody id="analysisRows"><tr><td colspan="10" class="muted">Memuat...</td></tr></tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <h2>Detail &amp; chart</h2>
    <div class="detailgrid">
      <div id="detail" class="small">Klik baris analisis untuk melihat detail.</div>
      <canvas id="chart" width="800" height="240"></canvas>
    </div>
  </section>

  <section class="card">
    <h2>Riwayat perintah</h2>
    <div class="tablewrap">
      <table>
        <thead><tr><th>Waktu</th><th>Perintah</th><th>Actor</th><th>Hasil</th><th>Dari</th><th>Keterangan</th></tr></thead>
        <tbody id="commandRows"><tr><td colspan="6" class="muted">Memuat...</td></tr></tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <h2>Audit log terakhir</h2>
    <div class="tablewrap">
      <table>
        <thead><tr><th>Waktu</th><th>Event</th><th>Simbol</th><th>TF</th><th>Detail</th></tr></thead>
        <tbody id="auditRows"><tr><td colspan="5" class="muted">Memuat...</td></tr></tbody>
      </table>
    </div>
  </section>
</main>
<footer>
  ATLAS AI V1 - read-only. Semua angka risiko adalah simulasi/perkiraan, bukan izin trading.
  Batas: 0,5% normal / 0,75% pilihan, total risiko terbuka 1,5%, rugi harian 2%, drawdown 8%.
  Nilai hilang atau meragukan ditandai "tidak dapat dihitung" dan tidak diisi tebakan.
</footer>
<script>
"use strict";
const $ = (id) => document.getElementById(id);
const fmt = (n, d = 5) => (n === null || n === undefined || Number.isNaN(Number(n)) ? "—" : Number(n).toFixed(d));
const esc = (s) => String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const stateCls = (s) => ({RUNNING: "ok", PAUSED: "warn", EMERGENCY_STOP: "danger", ERROR: "danger", STOPPED: "muted"}[s] || "muted");
let lastAnalyses = [];

function renderConnection(d) {
  const m = d.monitor || {};
  const acc = m.account;
  let modeText = "—", modeCls = "warn";
  if (d.simulation_mode) { modeText = "SIMULASI DATA"; modeCls = "warn"; }
  else if (acc) {
    modeText = acc.is_simulation ? "SIMULASI" : (acc.is_demo ? "DEMO" : "BUKAN DEMO");
    modeCls = acc.is_demo ? "ok" : "danger";
  }
  const conn = m.connected ? "Terhubung" : (m.last_cycle_time ? "Terputus / menunggu data" : "Belum ada data");
  $("modeBadge").textContent = d.simulation_mode ? "MODE SIMULASI" : (acc && acc.is_demo ? "DEMO LIVE" : (acc ? "PERIKASA AKUN" : "TERKONEKSI?"));
  $("modeBadge").className = "badge " + modeCls;
  $("conn").innerHTML =
    `<div class="row"><span>Backend</span><b>${d.backend === "mock" ? "Mock (data sintetis)" : "MetaTrader 5"}</b></div>` +
    `<div class="row"><span>Mode akun</span><b class="${modeCls}">${modeText}</b></div>` +
    `<div class="row"><span>Server</span><b>${acc && acc.server ? esc(acc.server) : "—"}</b></div>` +
    `<div class="row"><span>Balance / Equity</span><b>${acc ? fmt(acc.balance, 2) + " " + esc(acc.currency || "") + " / " + fmt(acc.equity, 2) : "—"}</b></div>` +
    `<div class="row"><span>Koneksi</span><b>${conn}</b></div>` +
    (acc && !acc.is_demo && !d.simulation_mode ? `<div class="warnbox">Akun bukan demo. V1 seharusnya berhenti; periksa terminal dan konfigurasi.</div>` : "");
}

function renderGate(d) {
  const g = d.monitor && d.monitor.gate;
  const limits = d.limits || {};
  if (!g) { $("gate").innerHTML = '<div class="muted">Belum ada siklus data.</div>'; $("meters").innerHTML = ""; return; }
  const cls = {OK: "ok", WARNING: "warn", BLOCKED: "danger", UNKNOWN: "warn"}[g.status] || "warn";
  $("gate").innerHTML =
    `<div class="row"><span>Status gate</span><b class="${cls}">${esc(g.status)}</b></div>` +
    `<div class="row"><span>Risiko terbuka</span><b>${g.open_risk_pct === null ? "—" : fmt(g.open_risk_pct, 3) + "%"} (limit ${fmt(limits.total_open_risk_pct, 2)}%)</b></div>` +
    `<div class="row"><span>Rugi harian</span><b>${g.daily_loss_pct === null ? "—" : fmt(g.daily_loss_pct, 3) + "%"} (limit ${fmt(limits.daily_loss_limit_pct, 2)}%)</b></div>` +
    `<div class="row"><span>Drawdown</span><b>${g.drawdown_pct === null ? "—" : fmt(g.drawdown_pct, 3) + "%"} (limit ${fmt(limits.drawdown_limit_pct, 2)}%)</b></div>` +
    (g.reasons && g.reasons.length ? `<ul class="reasons">${g.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : '<div class="muted">Semua batas dalam ambang.</div>');
  const bars = [
    ["Risiko terbuka", g.open_risk_pct, limits.total_open_risk_pct],
    ["Rugi harian", g.daily_loss_pct, limits.daily_loss_limit_pct],
    ["Drawdown", g.drawdown_pct, limits.drawdown_limit_pct],
  ];
  $("meters").innerHTML = bars.map(([label, val, limit]) => {
    if (val === null || val === undefined) return `<div class="meter"><span>${label}</span><div class="track"><div class="fill unknown" style="width:0%"></div></div><em>—</em></div>`;
    const width = Math.min(100, (val / limit) * 100);
    const fill = val >= limit ? "danger" : (val >= limit * 0.5 ? "warn" : "ok");
    return `<div class="meter"><span>${label}</span><div class="track"><div class="fill ${fill}" style="width:${width}%"></div></div><em>${fmt(val, 3)}% / ${fmt(limit, 2)}%</em></div>`;
  }).join("");
}

function renderMonitor(d) {
  const m = d.monitor || {};
  const lc = m.last_cycle || {};
  $("stateBadge").textContent = (m.state_label || m.state) + (m.state ? " (" + m.state + ")" : "");
  $("stateBadge").className = "badge " + stateCls(m.state);
  $("monitor").innerHTML =
    `<div class="row"><span>State</span><b class="${stateCls(m.state)}">${esc(m.state_label || m.state)}</b></div>` +
    `<div class="row"><span>Uptime</span><b>${m.uptime_seconds === null || m.uptime_seconds === undefined ? "—" : fmt(m.uptime_seconds, 0) + " detik"}</b></div>` +
    `<div class="row"><span>Siklus terakhir</span><b>${lc.time || "—"}</b></div>` +
    `<div class="row"><span>Analisis</span><b>${lc.analyses_ok ?? 0} berhasil, ${lc.analyses_skipped ?? 0} dilewati</b></div>` +
    `<div class="row"><span>Kesalahan berurutan</span><b>${m.consecutive_errors ?? 0}</b></div>` +
    (m.last_error ? `<div class="warnbox">${esc(m.last_error)}</div>` : "");
  $("btnStart").disabled = !["STOPPED", "PAUSED", "ERROR"].includes(m.state);
  $("btnPause").disabled = m.state !== "RUNNING";
  $("btnStop").disabled = !["RUNNING", "PAUSED", "EMERGENCY_STOP", "ERROR"].includes(m.state);
  $("btnEmergency").disabled = m.state === "STOPPED";
}

function renderAnalyses(list) {
  lastAnalyses = list || [];
  const body = $("analysisRows");
  if (!list.length) { body.innerHTML = '<tr><td colspan="10" class="muted">Belum ada analisis.</td></tr>'; return; }
  body.innerHTML = list.map((a) => {
    const r = a.risk || {};
    const lot = r.lots !== null && r.lots !== undefined ? Number(r.lots).toFixed(2) : "—";
    const riskText = r.status === "OK" ? `${fmt(r.actual_risk, 2)} (${fmt(r.actual_risk_pct, 3)}%)` : (r.status || "—");
    const pats = (a.patterns || []).map((p) => p.name).join(", ") || "—";
    return `<tr class="rowclick" data-symbol="${esc(a.symbol)}" data-tf="${esc(a.timeframe)}">` +
      `<td>${esc(a.time || "")}</td><td>${esc(a.symbol)}${a.simulation ? ' <span class="badge warn" style="font-size:10px;padding:1px 6px">SIM</span>' : ''}</td><td>${esc(a.timeframe)}</td>` +
      `<td>${a.score === null || a.score === undefined ? "—" : fmt(a.score, 2)}</td>` +
      `<td>${esc(a.confidence || "—")}</td><td>${esc(a.tier || "—")}</td>` +
      `<td>${esc(a.volatility_regime || "—")}</td><td>${lot}</td>` +
      `<td class="${r.status === "OK" ? "ok" : "warn"}">${esc(riskText)} <span class="muted">[${esc(r.status || "—")}]</span></td>` +
      `<td>${esc(pats)}</td></tr>`;
  }).join("");
  body.querySelectorAll("tr.rowclick").forEach((tr) => {
    tr.addEventListener("click", () => selectAnalysis(tr.dataset.symbol, tr.dataset.tf));
  });
}

function selectAnalysis(symbol, tf) {
  const a = lastAnalyses.find((x) => x.symbol === symbol && x.timeframe === tf) || lastAnalyses[0];
  if (!a) return;
  renderDetail(a);
  fetchCandles(a.symbol, a.timeframe);
}

function renderDetail(a) {
  const r = a.risk || {};
  $("detail").innerHTML =
    `<h3>${esc(a.symbol)} ${esc(a.timeframe)} <span class="muted">${esc(a.time || "")}</span></h3>` +
    (a.simulation ? '<div class="warnbox">Sumber data: SIMULASI (data sintetis, bukan data live).</div>' : "") +
    `<div class="detailgrid2">` +
    `<div><span>Skor</span><b>${a.score === null || a.score === undefined ? "—" : fmt(a.score, 2)}</b></div>` +
    `<div><span>Confidence</span><b>${esc(a.confidence || "—")}</b></div>` +
    `<div><span>Kategori</span><b>${esc(a.tier || "—")}</b></div>` +
    `<div><span>Volatilitas</span><b>${esc(a.volatility_regime || "—")}</b></div>` +
    `<div><span>ATR</span><b>${fmt(a.atr)}</b></div>` +
    `<div><span>ATR %</span><b>${a.atr_pct === null || a.atr_pct === undefined ? "—" : fmt(a.atr_pct * 100, 4) + "%"}</b></div>` +
    `<div><span>EMA fast/slow</span><b>${fmt(a.ema_fast)} / ${fmt(a.ema_slow)}</b></div>` +
    `<div><span>RSI</span><b>${fmt(a.rsi, 1)}</b></div>` +
    `<div><span>SMA20</span><b>${fmt(a.sma20)}</b></div>` +
    `<div><span>Candle</span><b>${a.bars_used}</b></div>` +
    `</div>` +
    `<div class="small"><b>Status data:</b> ${esc(a.status)} · Pola: ${(a.patterns || []).length ? esc(a.patterns.map((p) => p.name + " (" + p.direction + ")").join(", ")) : "tidak ada"}</div>` +
    `<p class="small"><b>Alasan analisis:</b></p><ul class="reasons">${(a.reasons || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` +
    `<p class="small"><b>Risiko:</b> status ${esc(r.status)} · entry ${fmt(r.entry)} · stop ${fmt(r.stop)} · jarak ${fmt(r.stop_distance)} · lot ${r.lots === null || r.lots === undefined ? "—" : Number(r.lots).toFixed(2)} · risiko ${fmt(r.actual_risk, 2)} (${fmt(r.actual_risk_pct, 3)}%)</p>` +
    (r.reasons && r.reasons.length ? `<p class="small"><b>Alasan risiko:</b></p><ul class="reasons">${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "") +
    `<p class="small muted">${esc(a.limitations || "")}</p>`;
}

function drawChart(candles) {
  const canvas = $("chart");
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#0d1117"; ctx.fillRect(0, 0, w, h);
  if (!candles || !candles.length) {
    ctx.fillStyle = "#8b949e"; ctx.font = "14px system-ui"; ctx.fillText("Tidak ada data candle tersimpan.", 20, 30); return;
  }
  const closes = candles.map((c) => Number(c.close));
  const min = Math.min(...closes), max = Math.max(...closes);
  const pad = 12, span = Math.max(max - min, 1e-12);
  const x = (i) => pad + (i / Math.max(1, candles.length - 1)) * (w - 2 * pad);
  const y = (v) => h - pad - ((v - min) / span) * (h - 2 * pad);
  ctx.strokeStyle = "#21262d"; ctx.beginPath();
  for (let i = 0; i <= 4; i++) { const yy = pad + (i / 4) * (h - 2 * pad); ctx.moveTo(pad, yy); ctx.lineTo(w - pad, yy); }
  ctx.stroke();
  ctx.strokeStyle = "#4c9aff"; ctx.lineWidth = 2; ctx.beginPath();
  closes.forEach((v, i) => { const xx = x(i), yy = y(v); if (i === 0) ctx.moveTo(xx, yy); else ctx.lineTo(xx, yy); });
  ctx.stroke();
  ctx.fillStyle = "#7ee787"; ctx.beginPath(); ctx.arc(x(closes.length - 1), y(closes[closes.length - 1]), 4, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = "#8b949e"; ctx.font = "12px system-ui";
  ctx.fillText(`${candles.length} candle · range ${fmt(min, 5)} – ${fmt(max, 5)}`, 20, h - 16);
}

async function fetchCandles(symbol, tf) {
  try {
    const res = await fetch(`/api/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(tf)}&bars=250`);
    const data = await res.json();
    drawChart(data.candles || []);
  } catch (e) {
    drawChart([]);
  }
}

async function refresh() {
  try {
    const [s, a] = await Promise.all([
      fetch("/api/status").then((r) => r.json()),
      fetch("/api/analyses?limit=100").then((r) => r.json()),
    ]);
    renderConnection(s);
    renderGate(s);
    renderMonitor(s);
    renderAnalyses(a.analyses || []);
  } catch (e) {
    $("conn").innerHTML = `<div class="warnbox">Dashboard tidak dapat memuat status: ${esc(String(e))}</div>`;
  }
}

async function sendCommand(command) {
  const msg = $("cmdMessage");
  msg.textContent = "Mengirim perintah...";
  try {
    const res = await fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command, actor: "dashboard" }),
    });
    const data = await res.json();
    msg.textContent = (data.ok ? "OK: " : "Ditolak: ") + data.message;
    msg.className = data.ok ? "small ok" : "small danger";
    setTimeout(refresh, 250);
  } catch (e) {
    msg.textContent = "Gagal mengirim perintah: " + e;
    msg.className = "small danger";
  }
}

$("btnStart").addEventListener("click", () => sendCommand("START"));
$("btnPause").addEventListener("click", () => sendCommand("PAUSE"));
$("btnStop").addEventListener("click", () => sendCommand("STOP"));
$("btnEmergency").addEventListener("click", () => {
  if (window.confirm("Jalankan Emergency Stop? Pemantauan akan berhenti dan memerlukan STOP lalu START.")) sendCommand("EMERGENCY");
});

async function renderCommands() {
  try {
    const res = await fetch("/api/commands?limit=10");
    const data = await res.json();
    const rows = (data.commands || []).map((c) =>
      `<tr><td>${esc(c.time)}</td><td>${esc(c.command)}</td><td>${esc(c.actor)}</td><td>${esc(c.result)}</td><td>${esc((c.detail && c.detail.from) || "—")}</td><td class="small">${esc((c.detail && c.detail.message) || "")}</td></tr>`
    ).join("");
    $("commandRows").innerHTML = rows || '<tr><td colspan="6" class="muted">Belum ada perintah.</td></tr>';
  } catch (e) { /* biarkan tabel lama */ }
}

async function renderAudit() {
  try {
    const res = await fetch("/api/audit?limit=30");
    const data = await res.json();
    const rows = (data.audit || []).map((a) =>
      `<tr><td>${esc(a.time)}</td><td>${esc(a.event)}</td><td>${esc(a.symbol || "—")}</td><td>${esc(a.timeframe || "—")}</td><td class="small">${esc(JSON.stringify(a.detail || {}))}</td></tr>`
    ).join("");
    $("auditRows").innerHTML = rows || '<tr><td colspan="5" class="muted">Belum ada entri audit.</td></tr>';
  } catch (e) { /* biarkan tabel lama */ }
}

refresh();
renderCommands();
renderAudit();
setInterval(refresh, 5000);
setInterval(() => { renderCommands(); renderAudit(); }, 15000);
</script>
</body>
</html>
"""


LAB_PAGE = """<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ATLAS AI - Strategy Lab / Backtest</title>
<style>
  :root {
    --bg: #0e1116; --card: #161b22; --card2: #1c2230; --line: #21262d;
    --text: #e6edf3; --muted: #8b949e; --accent: #4c9aff; --ok: #2ea043;
    --warn: #d29922; --danger: #f85149;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text); font: 14px/1.45 system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
  header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; padding: 16px 20px; border-bottom: 1px solid var(--line); background: #11161d; }
  .brand { font-size: 20px; font-weight: 700; letter-spacing: .3px; }
  .brand span { color: var(--accent); }
  .badges { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .badge { display: inline-block; padding: 4px 10px; border: 1px solid var(--line); border-radius: 999px; background: var(--card2); font-size: 12px; font-weight: 600; }
  .badge.ok { color: #aff; border-color: #238636; background: #12261a; }
  .badge.warn { color: #fdd; border-color: #9e6a03; background: #2a2113; }
  .badge.danger { color: #ffd; border-color: #b62324; background: #2b1414; }
  .navlink { display: inline-block; color: var(--accent); text-decoration: none; font-weight: 600; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--card2); }
  .navlink:hover { background: #2a3038; }
  .disclaimer { padding: 10px 20px; background: #2a2113; color: #f0d9a8; border-bottom: 1px solid #9e6a03; font-size: 13px; }
  main { padding: 18px 20px 40px; display: grid; gap: 16px; max-width: 1280px; margin: 0 auto; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .card.wide { grid-column: 1 / -1; }
  h2 { margin: 0 0 10px; font-size: 15px; text-transform: uppercase; letter-spacing: .6px; color: var(--muted); }
  h3 { margin: 0 0 8px; font-size: 16px; }
  .small { font-size: 12.5px; }
  .muted { color: var(--muted); }
  .ok { color: #7ee787; } .warn { color: #e3b341; } .danger { color: #ff7b72; }
  .reasons { margin: 8px 0 0; padding-left: 18px; color: #c9d1d9; font-size: 12.5px; }
  .warnbox { margin-top: 10px; padding: 8px 10px; background: #2a2113; border: 1px solid #9e6a03; border-radius: 6px; color: #f0d9a8; font-size: 12.5px; }
  .dangerbox { margin-top: 10px; padding: 8px 10px; background: #2b1414; border: 1px solid #b62324; border-radius: 6px; color: #ffcccc; font-size: 12.5px; }
  .tablewrap { overflow: auto; max-height: 420px; border: 1px solid var(--line); border-radius: 8px; margin-top: 10px; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th, td { padding: 7px 9px; text-align: left; border-bottom: 1px solid #1b2027; vertical-align: top; }
  th { position: sticky; top: 0; background: #1b2027; color: var(--muted); font-weight: 600; z-index: 1; }
  tbody tr:hover { background: #1b2129; }
  code { color: #9ecbff; }
  .formgrid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 14px; }
  label { display: grid; gap: 4px; font-size: 12.5px; color: var(--muted); }
  label.wide { grid-column: 1 / -1; }
  input, select, textarea { width: 100%; background: #0d1117; color: var(--text); border: 1px solid #30363d; border-radius: 6px; padding: 7px 8px; font: inherit; }
  textarea { resize: vertical; }
  .buttons { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  button { background: #21262d; color: var(--text); border: 1px solid #30363d; border-radius: 6px; padding: 8px 12px; font-weight: 600; cursor: pointer; }
  button:hover:not(:disabled) { background: #2a3038; }
  button:disabled { opacity: .45; cursor: not-allowed; }
  button.danger { background: #4d1111; border-color: #b62324; }
  .cmdmsg { margin-top: 8px; font-size: 12.5px; min-height: 18px; }
  .metricgrid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px 16px; margin-top: 10px; }
  .metricgrid div { display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px dashed #20262e; padding: 4px 0; }
  .metricgrid span { color: var(--muted); }
  footer { color: var(--muted); font-size: 12px; max-width: 1280px; margin: 0 auto; padding: 0 20px 30px; }
</style>
</head>
<body>
<header>
  <div class="brand">ATLAS AI <span>V1</span></div>
  <div class="badges">
    <span id="modeBadge" class="badge warn">Runner nonaktif</span>
    <span id="stateBadge" class="badge danger">Backtest dibatalkan</span>
    <a class="navlink" href="/">Dashboard utama</a>
  </div>
</header>
<div class="disclaimer">
  Strategy Lab / Backtest — runner Strategy Tester terisolasi. Mulai hanya bila prasyarat dan verifikasi launch terpenuhi; tidak ada order live.
  Hasil backtest historis bukan jaminan hasil live. Target 30%/bulan bukan janji dan bukan alasan menaikkan risiko.
</div>
<main>
  <section class="card wide">
    <h2>Riset kandidat strategi</h2>
    <p class="small">
      Katalog riset read-only (repo open-source) dipisahkan dari EA baseline ATLAS.
      Kandidat tidak aktif di live, tidak ada jalur order, dan belum diuji di Strategy Tester.
      <a class="navlink" href="/lab/research">Buka kandidat riset</a>
    </p>
  </section>

  <section class="card wide">
    <h2>Status kesiapan</h2>
    <div id="statusBox">Memeriksa...</div>
    <div class="buttons">
      <button id="btnCheck" type="button">Periksa kesiapan (tidak menjalankan)</button>
      <button id="btnStart" type="button" disabled>Mulai backtest</button>
      <button id="btnCancel" type="button" disabled>Batalkan job</button>
    </div>
    <div id="actionMessage" class="cmdmsg"></div>
  </section>

  <section class="grid">
    <div class="card">
      <h2>Terminal &amp; EA terdeteksi</h2>
      <div id="eaSummary" class="small">Memeriksa...</div>
      <div id="inspection" class="small"></div>
      <div class="tablewrap">
        <table>
          <thead><tr><th>EA</th><th>Lingkup</th><th>Jenis</th><th>Guard tester</th><th>Indikator grid/order</th><th>Catatan</th></tr></thead>
          <tbody id="eaRows"><tr><td colspan="6" class="muted">Memuat...</td></tr></tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <h2>Aturan strategi yang dibutuhkan</h2>
      <ul id="requiredRules" class="reasons"></ul>
      <p class="small muted">Tidak ada manifest aturan yang ditemukan. Aturan tidak diasumsikan dari nama EA atau indikator kode.</p>
      <div class="tablewrap">
        <table>
          <thead><tr><th>EA</th><th>Manifest</th><th>Keterangan</th></tr></thead>
          <tbody id="ruleRows"><tr><td colspan="3" class="muted">Memuat...</td></tr></tbody>
        </table>
      </div>
      <div id="atlasRules" class="small" style="margin-top:10px">Manifest aturan ATLAS tidak ditemukan; aturan tidak diasumsikan dari nama EA atau indikator kode.</div>
    </div>
  </section>

  <section class="card">
    <h2>Formulir konfigurasi (diperiksa, belum dijalankan)</h2>
    <p class="small muted">Isi lalu tekan “Periksa kesiapan”. Tombol Mulai hanya aktif setelah konfigurasi valid, runner siap, dan ringkasan dikonfirmasi; tidak ada job/proses yang dimulai pada Periksa.</p>
    <div class="formgrid">
      <label>EA <select id="eaSelect"><option value="">-- pilih --</option></select></label>
      <label>Simbol <input id="symbol" list="symbolList" placeholder="EURUSDm"><datalist id="symbolList"></datalist></label>
      <label>Timeframe <select id="timeframe"></select></label>
      <label>Tanggal mulai <input id="from_date" type="date"></label>
      <label>Tanggal akhir <input id="to_date" type="date"></label>
      <label>Deposit <input id="deposit" type="number" min="0.01" step="0.01" value="10000"></label>
      <label>Mata uang <input id="currency" value="USD" maxlength="3"></label>
      <label>Model tick <select id="model"></select></label>
      <label>Forward test <select id="forward_mode"></select></label>
      <label class="wide">Parameter EA (JSON object) <textarea id="parameters" rows="3" placeholder='{"RiskFactor": 2000}'></textarea></label>
      </div>
      <p class="small muted">Nama/tipe parameter harus cocok dengan input EA. V1 hanya memvalidasi struktur JSON; skema input EA lengkap memerlukan manifest/skemanya.</p>
    <div id="summary" class="warnbox small">Formulir belum diisi.</div>
  </section>

  <section class="card">
    <h2>Prasyarat backtest bermakna</h2>
    <ul id="prerequisites" class="reasons"></ul>
  </section>

  <section class="grid">
    <div class="card">
      <h2>Job &amp; pembatalan</h2>
      <div id="jobBox" class="small">Memeriksa...</div>
      <p class="small muted">Pembatalan hanya menargetkan PID job yang dimulai aplikasi. Jika tidak ada job aktif, tombol Batalkan tidak aktif dan tidak ada proses MT5 yang dihentikan.</p>
    </div>
    <div class="card">
      <h2>Hasil &amp; laporan</h2>
      <div id="resultsBox" class="small">Belum ada hasil aktif. Tidak ada laporan MT5 yang dihasilkan atau ditimpa.</div>
      <div class="tablewrap">
        <table>
          <thead><tr><th>Metrik</th><th>Nilai</th></tr></thead>
          <tbody id="metricRows"></tbody>
        </table>
      </div>
      <p class="small muted">Nilai yang tidak ada/diparse ditampilkan “—”; tidak ada metrik yang ditebak atau diambil dari laporan lama.</p>
      <p class="small muted">Lokasi laporan asli: — (belum ada job). Log tester: — (belum ada). Kurva balance/equity: ditampilkan bila data deret benar-benar dapat dibaca; jika tidak, “tidak tersedia”.</p>
    </div>
  </section>

  <section class="card">
    <h2>Keamanan &amp; batasan</h2>
    <ul class="reasons">
      <li>Backtest hanya boleh berjalan di Strategy Tester MT5 terisolasi; tidak ada order live.</li>
      <li>Tidak ada order, modifikasi posisi, penutupan posisi, atau trading otomatis dari dashboard/monitor.</li>
      <li>Tidak ada password/token/kredensial; terminal utama dan data folder-nya tidak diubah/dihentikan.</li>
      <li>Tidak ada optimasi massal, agen cloud/jaringan, atau jalannya otomatis saat aplikasi start.</li>
      <li>EA grid/recovery yang terdeteksi tidak otomatis dipakai; aturan dan batas risiko wajib ditinjau.</li>
      <li>Satu job aktif; tombol Batalkan hanya membatalkan PID job yang dimulai aplikasi, bukan MT5 lain milik pengguna.</li>
    </ul>
  </section>
</main>
<footer>
  BACKTEST HISTORIS — BUKAN JAMINAN HASIL LIVE. Runner terisolasi; Mulai hanya bila siap dan verifikasi launch. Tidak ada order live.
</footer>
<script>
"use strict";
const $ = (id) => document.getElementById(id);
const LAB_LABEL = "BACKTEST HISTORIS — BUKAN JAMINAN HASIL LIVE";
const esc = (s) => String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));
let labData = null;
let lastResult = null;
let lastPayload = null;
let lastValidated = false;
let selectsFilled = false;

function applyDefaults(data) {
  if (!$("#symbol").value) $("#symbol").value = "EURUSDm";
  if (!$("#timeframe").value) $("#timeframe").value = "H1";
  if (!$("#deposit").value) $("#deposit").value = "100";
  if (!$("#currency").value) $("#currency").value = "USD";
  if (!$("#from_date").value) {
    const d = new Date();
    d.setFullYear(d.getFullYear() - 3);
    $("#from_date").value = d.toISOString().slice(0, 10);
  }
  if (!$("#to_date").value) $("#to_date").value = new Date().toISOString().slice(0, 10);
  const model = $("#model");
  if (model) {
    const hasRealTicks = Array.from(model.options).some((option) => option.value === "4");
    model.value = hasRealTicks ? "4" : (model.options[0] ? model.options[0].value : "");
  }
  const fwd = $("#forward_mode");
  if (fwd) fwd.value = "4";
  const params = $("#parameters");
  if (!params.value.trim() && data.atlas && data.atlas.manifest && data.atlas.manifest.inputs) {
    const defaults = {};
    for (const [name, spec] of Object.entries(data.atlas.manifest.inputs)) {
      defaults[name] = spec && typeof spec === "object" && "default" in spec ? spec.default : spec;
    }
    params.value = JSON.stringify(defaults, null, 2);
  }
}

function fillSelects(data) {
  const tf = $("#timeframe");
  tf.innerHTML = (data.timeframes || []).map((x) => `<option value="${esc(x)}">${esc(x)}</option>`).join("");
  const model = $("#model");
  model.innerHTML = (data.models || []).map((x) => `<option value="${x.value}">${x.value} — ${esc(x.label)}</option>`).join("");
  const fwd = $("#forward_mode");
  fwd.innerHTML = (data.forward_modes || []).map((x) => `<option value="${x.value}">${x.value} — ${esc(x.label)}</option>`).join("");
  $("#symbolList").innerHTML = (data.symbols || []).map((x) => `<option value="${esc(x)}"></option>`).join("");

  const ea = $("#eaSelect");
  const current = ea.value;
  ea.innerHTML = '<option value="">-- pilih --</option>' + (data.eas || []).map((item) =>
    `<option value="${esc(item.path)}" data-name="${esc(item.name)}">${esc(item.name)} (${esc(item.scope)})</option>`
  ).join("");
  if (current && Array.from(ea.options).some((option) => option.value === current)) {
    ea.value = current;
  }
  applyDefaults(data);
  selectsFilled = true;
}

function renderStatus(data) {
  const ready = data.can_run || (lastValidated && lastResult && lastResult.can_run);
  $("#stateBadge").textContent = ready ? "SIAP" : "DIBATALKAN";
  $("#stateBadge").className = "badge " + (ready ? "ok" : "danger");
  $("#modeBadge").textContent = data.runner_ready ? "Runner siap" : (data.runner_enabled ? "Runner belum siap" : "Runner nonaktif");
  const reasons = (data.reasons || []).map((r) => `<li>${esc(r)}</li>`).join("") || "<li>Tidak ada alasan.</li>";
  const messages = (data.messages || []).map((m) => `<li>${esc(m)}</li>`).join("");
  const runner = data.runner || {};
  const runnerRows =
    `<div class="small" style="margin-top:8px"><b>Runner/isolasi:</b> ` +
    `siap=${esc(runner.ready ? "ya" : "tidak")} · launch_verified=${esc(runner.launch_verified ? "ya" : "tidak")} · ` +
    `isolation_ready=${esc(runner.isolation_ready ? "ya" : "tidak")}<br>` +
    `terminal terisolasi: <code>${esc(runner.isolated_terminal || "—")}</code><br>` +
    `data folder: <code>${esc(runner.isolated_data || "—")}</code><br>` +
    `terminal utama (tidak diubah/dihentikan): <code>${esc(runner.main_terminal || "—")}</code> ` +
    `(ada: ${esc(runner.main_terminal_exists ? "ya" : "tidak")})<br>` +
    `job aktif: ${esc(runner.active_job ? runner.active_job.run_id || runner.active_job.job_id || "—" : "tidak")}` +
    `</div>` +
    (runner.reasons && runner.reasons.length
      ? `<div class="small"><b>Alasan runner:</b><ul class="reasons">${runner.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul></div>`
      : "") +
    (runner.messages && runner.messages.length
      ? `<div class="small"><b>Pesan runner:</b><ul class="reasons">${runner.messages.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>`
      : "") +
    (runner.manual_steps && runner.manual_steps.length
      ? `<div class="small"><b>Langkah manual jika belum siap:</b><ul class="reasons">${runner.manual_steps.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>`
      : "");
  const atlas = data.atlas && data.atlas.manifest;
  const atlasRow = atlas
    ? `<div class="small" style="margin-top:8px"><b>Manifest ATLAS:</b> ${esc(data.atlas.ea ? data.atlas.ea.name : "—")} · ${esc(atlas.disclaimer || "")}</div>`
    : "";
  $("#statusBox").innerHTML =
    `<div class="${ready ? "warnbox" : "dangerbox"}"><b>Status: ${esc(data.status)}.</b> can_run=${data.can_run ? "true" : "false"}. ${esc(data.note || "")}</div>` +
    `<div class="small"><b>Alasan:</b><ul class="reasons">${reasons}</ul></div>` +
    (messages ? `<div class="small"><b>Pesan:</b><ul class="reasons">${messages}</ul></div>` : "") +
    runnerRows + atlasRow;
  const canStart = ready && lastValidated && lastResult && (lastResult.can_run || lastResult.status === "READY_TO_START") && !(data.job && data.job.active);
  $("#btnStart").disabled = !canStart;
  $("#btnCancel").disabled = !(data.job && data.job.active && data.job.can_cancel);
}

function renderEas(data) {
  $("#eaSummary").innerHTML = (data.eas || []).length
    ? (data.eas || []).map((ea) =>
        `<div>• <b>${esc(ea.name)}</b> — ${esc(ea.scope)} — ${esc(ea.kind)} — ${Number(ea.size_bytes || 0).toLocaleString("id-ID")} bytes</div>`
      ).join("")
    : "<div>Tidak ada EA .ex5/.mq5 yang ditemukan.</div>";
  const inspection = data.inspection || {};
  $("#inspection").innerHTML =
    `<div>Executable: <code>${esc(inspection.executable || "—")}</code></div>` +
    `<div>Versi: ${esc(inspection.version || "—")} | Ada: ${inspection.exists ? "ya" : "tidak"}</div>` +
    `<div class="muted">${esc(inspection.note || "")}</div>`;
  $("#eaRows").innerHTML = (data.eas || []).map((ea) => {
    const guard = ea.has_tester_guard === null ? "tidak diketahui" : (ea.has_tester_guard ? "ya" : "tidak");
    return `<tr><td>${esc(ea.name)}</td><td>${esc(ea.scope)}</td><td>${esc(ea.kind)}</td><td>${guard}</td>` +
      `<td>${esc((ea.grid_indicators || []).join(", ") || "—")}</td>` +
      `<td class="small">${(ea.notes || []).map(esc).join("<br>")}` +
      (ea.compiled_path ? `<br>Compiled: <code>${esc(ea.compiled_path)}</code>` : "<br>Belum ada .ex5 ter kompilasi") +
      `</td></tr>`;
  }).join("") || '<tr><td colspan="6" class="muted">Tidak ada EA.</td></tr>';
}

function renderRules(data) {
  $("#requiredRules").innerHTML = (data.required_rules || []).map((rule) =>
    `<li><b>${esc(rule.key)}:</b> ${esc(rule.label)}</li>`
  ).join("");
  $("#ruleRows").innerHTML = (data.rules || []).map((rule) => {
    const detail = rule.parse_error
      ? esc(rule.parse_error)
      : (rule.missing && rule.missing.length ? "Hilang: " + esc(rule.missing.join(", ")) : "—");
    return `<tr><td>${esc(rule.ea_path)}</td><td>${rule.manifest ? "ada" : "tidak ada"}</td><td class="small">${detail}</td></tr>`;
  }).join("") || '<tr><td colspan="3" class="muted">Tidak ada EA.</td></tr>';
  const manifest = data.atlas && data.atlas.manifest;
  if (!manifest) {
    $("#atlasRules").innerHTML = "Manifest aturan ATLAS tidak ditemukan; aturan tidak diasumsikan dari nama EA atau indikator kode.";
    return;
  }
  const inputs = manifest.inputs || {};
  const inputText = Object.entries(inputs)
    .map(([name, spec]) => {
      const value = spec && typeof spec === "object" && "default" in spec ? spec.default : spec;
      return `${esc(name)}=${esc(value)}`;
    })
    .join(", ");
  $("#atlasRules").innerHTML =
    `<div><b>${esc(manifest.name || "ATLAS EMA Trend Pullback v0")}</b> — ${esc(manifest.kind || "research baseline")}</div>` +
    `<div class="small">${esc(manifest.disclaimer || "")}</div>` +
    `<div class="small"><b>Entry:</b> ${esc(manifest.entry || "—")}</div>` +
    `<div class="small"><b>Exit:</b> ${esc(manifest.exit || "—")}</div>` +
    `<div class="small"><b>Stop loss:</b> ${esc(manifest.stop_loss || "—")}</div>` +
    `<div class="small"><b>Take profit:</b> ${esc(manifest.take_profit || "—")}</div>` +
    `<div class="small"><b>Position size:</b> ${esc(manifest.position_size || "—")}</div>` +
    `<div class="small"><b>Ulang posisi/grid:</b> ${esc(manifest.repeat_position_rule || "—")}</div>` +
    `<div class="small"><b>Input/default:</b> ${esc(inputText || "—")}</div>`;
}

function renderPrerequisites(data) {
  $("#prerequisites").innerHTML = (data.prerequisites || []).map((item) => `<li>${esc(item)}</li>`).join("");
}

function renderJob(data) {
  const wrapper = data.job || {};
  const job = wrapper.job || wrapper;
  const active = !!wrapper.active || !!(job && job.status === "RUNNING");
  const canCancel = !!wrapper.can_cancel || (active && job && job.status === "RUNNING");
  if (!job || (!active && !wrapper.active)) {
    $("#jobBox").innerHTML = "<div>Belum ada job aktif. Tidak ada proses yang dihentikan.</div>";
  } else {
    const started = job.started_at || job.started_ts ? new Date(job.started_ts || job.started_at) : null;
    const elapsed = started ? Math.max(0, Math.floor((Date.now() - started.getTime()) / 1000)) : null;
    $("#jobBox").innerHTML =
      `<div>Active: <b>${active ? "ya" : "tidak"}</b> | Bisa batalkan: <b>${canCancel ? "ya" : "tidak"}</b></div>` +
      `<div>Run/job: ${esc(job.run_id || job.job_id || "—")}</div>` +
      `<div>Status: <b>${esc(job.status || "—")}</b> | PID: ${esc(job.pid ?? "—")}</div>` +
      `<div>Dimulai: ${esc(job.started_at || "—")}` + (elapsed !== null ? ` | berjalan ${elapsed} detik` : "") + `</div>` +
      `<div>Log: <code>${esc(job.log_path || "—")}</code></div>` +
      `<div>Laporan: <code>${esc(job.report_path || "—")}</code></div>` +
      (job.parser_message ? `<div class="small">Parser: ${esc(job.parser_message)}</div>` : "") +
      (job.error ? `<div class="small danger">Error: ${esc(job.error)}</div>` : "");
  }
  $("#btnCancel").disabled = !(canCancel && active);
}

function renderResults(data) {
  const wrapper = data.job || {};
  const active = wrapper.job || wrapper;
  const recent = data.recent_backtests || [];
  const completed = recent.find((row) => row.status === "SUCCEEDED" || row.status === "SUCCEEDED_PARSER_UNCERTAIN") || recent[0];
  const source = active && active.metrics && Object.keys(active.metrics).length ? active : completed;
  const running = active && active.status === "RUNNING";
  const metricLabels = [
    "Status", "Waktu", "EA", "Simbol", "Timeframe", "Rentang tanggal", "Deposit", "Mata uang", "Model tick",
    "Net profit", "Gross profit", "Gross loss", "Jumlah transaksi", "Profit factor", "Expected payoff",
    "Recovery factor", "Drawdown maksimum", "Sharpe ratio", "Forward net profit", "Forward transaksi",
    "Final balance/equity", "Kurva"
  ];
  const blank = () => metricLabels.map((label) => `<tr><td>${esc(label)}</td><td>—</td></tr>`).join("");
  if (running) {
    $("#resultsBox").innerHTML =
      `<div>Job <b>${esc(active.run_id || active.job_id || "—")}</b> berjalan (RUNNING). Menunggu laporan job ini; metrik ditampilkan setelah selesai.</div>` +
      `<div class="small">Log: <code>${esc(active.log_path || "—")}</code></div>`;
    $("#metricRows").innerHTML = blank();
    return;
  }
  if (!source) {
    $("#resultsBox").innerHTML = "<div>Belum ada hasil akhir. Tidak ada laporan MT5 yang dihasilkan atau ditimpa.</div>";
    $("#metricRows").innerHTML = blank();
    return;
  }
  const m = source.metrics || {};
  const config = source.config || {};
  const curve = m.curve_available ? "tersedia bila data deret dapat dibaca" : "tidak tersedia";
  $("#resultsBox").innerHTML =
    `<div>Job: <b>${esc(source.run_id || source.job_id || "—")}</b> · ${esc(source.status || "—")} · ${esc(source.started_at || "—")}</div>` +
    `<div class="warnbox">${esc(LAB_LABEL)}</div>` +
    `<div class="small">Laporan: <code>${esc(source.report_path || "—")}</code><br>Log: <code>${esc(source.log_path || "—")}</code><br>Kurva balance/equity: ${esc(curve)}</div>` +
    (source.parser_message ? `<div class="small">Parser: ${esc(source.parser_message)}</div>` : "") +
    (source.error ? `<div class="small danger">Error: ${esc(source.error)}</div>` : "");
  const values = [
    [metricLabels[0], source.status || "—"],
    [metricLabels[1], source.started_at || "—"],
    [metricLabels[2], config.ea_name || source.ea_name || "—"],
    [metricLabels[3], config.symbol || source.symbol || "—"],
    [metricLabels[4], config.timeframe || source.timeframe || "—"],
    [metricLabels[5], `${config.from_date || source.from_date || "—"} → ${config.to_date || source.to_date || "—"}`],
    [metricLabels[6], config.deposit !== undefined ? config.deposit : source.deposit !== undefined ? source.deposit : "—"],
    [metricLabels[7], config.currency || source.currency || "—"],
    [metricLabels[8], config.model !== undefined ? config.model : source.model !== undefined ? source.model : "—"],
    [metricLabels[9], m.net_profit],
    [metricLabels[10], m.gross_profit],
    [metricLabels[11], m.gross_loss],
    [metricLabels[12], m.transactions],
    [metricLabels[13], m.profit_factor],
    [metricLabels[14], m.expected_payoff],
    [metricLabels[15], m.recovery_factor],
    [metricLabels[16], m.max_drawdown !== undefined || m.max_drawdown_percent !== undefined ? `${m.max_drawdown ?? "—"} (${m.max_drawdown_percent ?? "—"}%)` : "—"],
    [metricLabels[17], m.sharpe_ratio],
    [metricLabels[18], m.forward_net_profit],
    [metricLabels[19], m.forward_transactions],
    [metricLabels[20], `${m.final_balance ?? "—"} / ${m.final_equity ?? "—"}`],
    [metricLabels[21], curve],
  ];
  $("#metricRows").innerHTML = values.map(([label, value]) => {
    const text = value === null || value === undefined || value === "" ? "—" : String(value);
    return `<tr><td>${esc(label)}</td><td>${esc(text)}</td></tr>`;
  }).join("");
}

function renderResult(data, payload) {
  const cfg = data.config || payload || {};
  const wrapper = data.job || {};
  const job = wrapper.job || wrapper;
  const active = !!wrapper.active || !!(job && job.status === "RUNNING");
  const canCancel = !!wrapper.can_cancel || (active && job && job.status === "RUNNING");
  if (payload || data.config) {
    $("#summary").innerHTML =
      `<b>Ringkasan:</b> ${esc(cfg.ea_name || "—")} | ${esc(cfg.symbol || "—")} ` +
      `${esc(cfg.timeframe || "—")} | ${esc(cfg.from_date || "—")} hingga ${esc(cfg.to_date || "—")} | ` +
      `deposit ${esc(cfg.deposit)} ${esc(cfg.currency || "—")} | model ${esc(cfg.model)} | ` +
      `forward ${esc(cfg.forward_mode)}${cfg.forward_date ? " (" + esc(cfg.forward_date) + ")" : ""} | ` +
      `optimization ${esc(cfg.optimization ?? 0)} | parameter ${esc(JSON.stringify(cfg.parameters || {}))}<br>` +
      `<b>Runner siap:</b> ${esc(data.runner_ready ? "ya" : "tidak")} · ` +
      `<b>Catatan:</b> ${esc(data.note || "")}`;
  }
  const reasons = (data.reasons || []).map((r) => `<li>${esc(r)}</li>`).join("") || "<li>—</li>";
  const messages = (data.messages || []).map((m) => `<li>${esc(m)}</li>`).join("");
  const runner = data.runner || {};
  $("#statusBox").innerHTML =
    `<div class="${data.ok && data.status !== "BLOCKED" ? "warnbox" : "dangerbox"}">` +
    `<b>Respons API: ${esc(data.status || "TIDAK ADA JOB")}.</b> can_run=${data.can_run ? "true" : "false"}. ` +
    `ok=${data.ok ? "true" : "false"} · runner_ready=${esc(runner.ready ? "ya" : "tidak")} · ` +
    `launch_verified=${esc(runner.launch_verified ? "ya" : "tidak")}</div>` +
    `<div class="small"><b>Alasan:</b><ul class="reasons">${reasons}</ul></div>` +
    (messages ? `<div class="small"><b>Pesan:</b><ul class="reasons">${messages}</ul></div>` : "") +
    (runner.reasons && runner.reasons.length
      ? `<div class="small"><b>Alasan runner:</b><ul class="reasons">${runner.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul></div>`
      : "") +
    (runner.manual_steps && runner.manual_steps.length
      ? `<div class="small"><b>Langkah manual:</b><ul class="reasons">${runner.manual_steps.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>`
      : "");
  if (data.job) renderJob(data);
  if (data.recent_backtests) renderResults(data);
  lastValidated = data.ok && data.status === "READY_TO_START" && data.runner_ready && !active;
  $("#btnStart").disabled = !lastValidated || active;
  $("#btnCancel").disabled = !(canCancel && active);
}

function readParameters() {
  const raw = $("#parameters").value.trim();
  if (!raw) return {};
  try {
    const value = JSON.parse(raw);
    if (typeof value !== "object" || value === null || Array.isArray(value)) {
      throw new Error("isi harus JSON object, bukan array/primitif.");
    }
    return value;
  } catch (error) {
    $("#actionMessage").textContent = "Parameter harus JSON object: " + error.message;
    return null;
  }
}

function buildPayload() {
  const selected = $("#eaSelect").selectedOptions[0];
  const parameters = readParameters();
  if (parameters === null) return null;
  return {
    ea_name: selected ? (selected.dataset.name || selected.text) : "",
    ea_path: selected ? selected.value : "",
    symbol: $("#symbol").value.trim(),
    timeframe: $("#timeframe").value,
    from_date: $("#from_date").value,
    to_date: $("#to_date").value,
    deposit: Number($("#deposit").value),
    currency: $("#currency").value.trim().toUpperCase(),
    model: Number($("#model").value),
    forward_mode: Number($("#forward_mode").value),
    optimization: 0,
    parameters,
  };
}

async function checkConfig() {
  const payload = buildPayload();
  if (!payload) return;
  lastPayload = payload;
  $("#actionMessage").textContent = "Memeriksa kesiapan (tidak menjalankan)...";
  try {
    const response = await fetch("/api/lab/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    lastResult = data;
    renderResult(data, payload);
  } catch (error) {
    lastValidated = false;
    $("#btnStart").disabled = true;
    $("#actionMessage").textContent = "Gagal memeriksa: " + error;
  }
}

async function startBacktest() {
  if (!lastValidated || !(labData && labData.runner_ready)) {
    $("#actionMessage").textContent = "Mulai belum aktif: periksa dan pastikan runner siap plus ringkasan dikonfirmasi.";
    return;
  }
  const payload = buildPayload();
  if (!payload) return;
  payload.start = true;
  lastPayload = payload;
  $("#actionMessage").textContent = "Menjalankan satu job Strategy Tester terisolasi...";
  try {
    const response = await fetch("/api/lab/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    lastResult = data;
    renderResult(data, payload);
    if (data.status === "RUNNING") {
      lastValidated = false;
      $("#btnStart").disabled = true;
      $("#actionMessage").textContent = "Job berjalan. Gunakan Batalkan hanya untuk PID job ini.";
    } else {
      lastValidated = false;
      $("#btnStart").disabled = true;
      $("#actionMessage").textContent = data.ok ? "Job tidak berjalan; lihat status." : "Mulai ditolak: " + (data.reasons || []).join("; ");
    }
  } catch (error) {
    lastValidated = false;
    $("#btnStart").disabled = true;
    $("#actionMessage").textContent = "Gagal memulai: " + error;
  }
}

async function cancelJob() {
  const wrapper = (lastResult && lastResult.job) || (labData && labData.job);
  const job = wrapper && (wrapper.job || wrapper);
  const id = job && (job.job_id || job.run_id);
  if (!id) {
    $("#actionMessage").textContent = "Tidak ada job milik aplikasi untuk dibatalkan.";
    return;
  }
  if (!window.confirm(`Batalkan job ${id}? Hanya PID job terisolasi ini yang dihentikan.`)) return;
  $("#actionMessage").textContent = "Membatalkan job...";
  try {
    const response = await fetch("/api/lab/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_id: id }),
    });
    const data = await response.json();
    lastResult = data;
    renderResult(data, lastPayload || {});
    if (data.ok) {
      lastValidated = false;
      $("#btnStart").disabled = true;
      $("#actionMessage").textContent = "Job dibatalkan; hanya PID job terisolasi ini.";
      await loadLab();
    } else {
      $("#actionMessage").textContent = data.message || "Pembatalan ditolak; tidak ada proses yang dihentikan.";
    }
  } catch (error) {
    $("#actionMessage").textContent = "Gagal membatalkan: " + error;
  }
}

async function loadLab() {
  try {
    const response = await fetch("/api/lab");
    const data = await response.json();
    labData = data;
    if (!selectsFilled) fillSelects(data);
    if (lastResult) renderResult(lastResult, null);
    renderStatus(data);
    renderEas(data);
    renderRules(data);
    renderPrerequisites(data);
    renderJob(data);
    renderResults(data);
  } catch (error) {
    $("#statusBox").innerHTML = `<div class="warnbox">Dashboard tidak dapat memuat status lab: ${esc(String(error))}</div>`;
  }
}

$("#btnCheck").addEventListener("click", checkConfig);
$("#btnStart").addEventListener("click", startBacktest);
$("#btnCancel").addEventListener("click", cancelJob);
["#eaSelect", "#symbol", "#timeframe", "#from_date", "#to_date", "#deposit", "#currency", "#model", "#forward_mode", "#parameters"].forEach((selector) => {
  const invalidate = () => {
    if (lastValidated) {
      lastValidated = false;
      $("#btnStart").disabled = true;
      $("#actionMessage").textContent = "Form berubah; periksa ulang sebelum Mulai.";
    }
  };
  $(selector).addEventListener("input", invalidate);
  $(selector).addEventListener("change", invalidate);
});

loadLab();
setInterval(loadLab, 15000);
</script>
</body>
</html>
"""


RESEARCH_PAGE = """<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ATLAS AI - Riset Kandidat Strategi</title>
<style>
  :root { --bg:#0e1116; --card:#161b22; --line:#21262d; --text:#e6edf3; --muted:#8b949e; --accent:#4c9aff; --ok:#2ea043; --warn:#d29922; --danger:#f85149; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font:14px/1.45 system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
  header { display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; padding:16px 20px; border-bottom:1px solid var(--line); background:#11161d; }
  .brand { font-size:20px; font-weight:700; }
  .brand span { color:var(--accent); }
  .badges { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  .badge { display:inline-block; padding:4px 10px; border:1px solid var(--line); border-radius:999px; background:#1c2230; font-size:12px; font-weight:600; }
  .badge.ok { color:#aff; border-color:#238636; background:#12261a; }
  .badge.warn { color:#fdd; border-color:#9e6a03; background:#2a2113; }
  .badge.danger { color:#ffd; border-color:#b62324; background:#2b1414; }
  .navlink { display:inline-block; color:var(--accent); text-decoration:none; font-weight:600; padding:6px 10px; border:1px solid var(--line); border-radius:6px; background:#1c2230; }
  .disclaimer { padding:10px 20px; background:#2a2113; color:#f0d9a8; border-bottom:1px solid #9e6a03; font-size:13px; }
  main { padding:18px 20px 40px; display:grid; gap:16px; max-width:1280px; margin:0 auto; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px 16px; }
  .warnbox { margin-top:10px; padding:8px 10px; background:#2a2113; border:1px solid #9e6a03; border-radius:6px; color:#f0d9a8; font-size:12.5px; }
  .dangerbox { margin-top:10px; padding:8px 10px; background:#2b1414; border:1px solid #b62324; border-radius:6px; color:#ffcccc; font-size:12.5px; }
  .card.wide { grid-column:1 / -1; }
  h2 { margin:0 0 10px; font-size:15px; text-transform:uppercase; letter-spacing:.6px; color:var(--muted); }
  h3 { margin:0 0 8px; font-size:17px; }
  .small { font-size:12.5px; }
  .muted { color:var(--muted); }
  .ok { color:#7ee787; } .warn { color:#e3b341; } .danger { color:#ff7b72; }
  .candidate { border:1px solid var(--line); border-radius:8px; padding:12px 14px; margin-top:12px; background:#0d1117; }
  .meta { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:6px 16px; margin:8px 0; }
  .meta div { display:flex; justify-content:space-between; gap:12px; border-bottom:1px dashed #20262e; padding:3px 0; }
  .meta span { color:var(--muted); }
  code { color:#9ecbff; }
  ul.reasons { margin:6px 0 0; padding-left:18px; color:#c9d1d9; font-size:12.5px; }
  footer { color:var(--muted); font-size:12px; max-width:1280px; margin:0 auto; padding:0 20px 30px; }
</style>
</head>
<body>
<header>
  <div class="brand">ATLAS AI <span>Riset</span></div>
  <div class="badges">
    <span class="badge warn">Read-only · tanpa jalur order</span>
    <a class="navlink" href="/lab">← Strategy Lab / Backtest</a>
  </div>
</header>
<div class="disclaimer">
  Kandidat riset open-source. Tidak aktif di live, tidak diintegrasikan ke monitor, dan tidak ada tombol order.
  Status "tested" hanya dengan laporan Strategy Tester nyata dari job terisolasi; tes Python/statis bukan bukti itu.
</div>
<main>
  <section class="card wide">
    <h2>Katalog kandidat</h2>
    <div id="catalog">Memuat...</div>
  </section>
  <section class="card">
    <h2>Cara membaca status</h2>
    <ul class="reasons">
      <li><b>found</b>: hanya ditemukan, belum dibaca.</li>
      <li><b>audited</b>: kode/lisensi/pola dibaca; belum diadaptasi.</li>
      <li><b>adapted</b>: adaptasi ATLAS ada, tetapi belum dikompilasi.</li>
      <li><b>compiled</b>: .ex5 berhasil dibuat (perlu bukti kompilasi).</li>
      <li><b>tested</b>: hanya dengan laporan Strategy Tester nyata (model, tanggal, jumlah trade).</li>
    </ul>
    <p class="small muted" style="margin-top:10px">
      Keputusan accept berarti boleh jadi basis adaptasi riset, bukan strategi tervalidasi atau janji profit.
      Reject berarti tidak diadaptasi/disalin ke ATLAS.
    </p>
  </section>
</main>
<footer>ATLAS AI · katalog riset read-only · label: HASIL BACKTEST HISTORIS — BUKAN JAMINAN HASIL LIVE</footer>
<script>
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? "—").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
function badge(text, cls) { return `<span class="badge ${cls}">${esc(text)}</span>`; }
function render(data) {
  if (!data.available) {
    $("catalog").innerHTML = `<div class="warnbox small">Katalog tidak tersedia: ${esc(data.error)}</div>`;
    return;
  }
  const candidates = data.candidates || [];
  if (!candidates.length) {
    $("catalog").innerHTML = '<p class="small muted">Belum ada kandidat.</p>';
    return;
  }
  $("catalog").innerHTML = `
    <p class="small">${esc(data.note)}</p>
    <p class="small"><b>live_enabled:</b> ${badge("false", "danger")} · catalog: ${esc(data.catalog_version)} · audited: ${esc(data.audited_at)}</p>
    ${candidates.map((c) => {
      const decisionCls = c.decision === "accept" ? "ok" : "danger";
      const statusCls = c.status === "tested" ? "ok" : (c.status === "audited" ? "warn" : "");
      const blockers = (c.blockers || []).length
        ? `<ul class="reasons">${c.blockers.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>`
        : '<p class="small muted">Tidak ada blocker.</p>';
      const risks = c.risk_flags || {};
      return `<article class="candidate">
        <h3>${esc(c.name)} <span class="small muted">(${esc(c.id)})</span></h3>
        <p>${badge(c.status, statusCls)} ${badge(c.decision === "accept" ? "accept" : "reject", decisionCls)} ${badge(c.ready_for_tester ? "ready_for_tester" : "not_ready_for_tester", c.ready_for_tester ? "ok" : "warn")}</p>
        <div class="meta">
          <div><span>URL</span><span><a href="${esc(c.url)}" rel="noreferrer" target="_blank">${esc(c.url)}</a></span></div>
          <div><span>Commit</span><code>${esc(c.commit_sha)}</code></div>
          <div><span>Lisensi</span><span>${esc(c.license_id)}</span></div>
          <div><span>Diuaudit</span><span>${esc(c.audited_at)}</span></div>
          <div><span>Status</span><span>${esc(c.status)}</span></div>
          <div><span>Penggunaan</span><span>${esc(c.usage)}</span></div>
          <div><span>Jenis strategi</span><span>${esc(c.strategy_type)}</span></div>
          <div><span>Integrasi ATLAS</span><span>${esc(c.atlas_integration)}</span></div>
          <div><span>Adaptasi ATLAS</span><span>${esc((c.adaptation && c.adaptation.path) || "—")} · ${esc((c.adaptation && c.adaptation.status) || "—")} · kompilasi: ${esc((c.adaptation && c.adaptation.compile && c.adaptation.compile.status) || "—")} · backtest: ${esc((c.adaptation && c.adaptation.backtest && c.adaptation.backtest.status) || "—")}</span></div>
        </div>
        <p class="small"><b>Alasan keputusan:</b> ${esc(c.decision_reason)}</p>
        <p class="small"><b>Risk flags:</b> grid=${esc(risks.grid)} · martingale=${esc(risks.martingale)} · recovery=${esc(risks.recovery)} · averaging=${esc(risks.averaging)} · lot_cap=${esc(risks.lot_cap)} · SL_ignorable=${esc(risks.stop_loss_ignorable)}</p>
        <p class="small"><b>Blocker sebelum uji:</b></p>
        ${blockers}
      </article>`;
    }).join("")}`;
}
async function load() {
  try {
    const res = await fetch("/api/lab/research", { cache: "no-store" });
    render(await res.json());
  } catch (e) {
    $("catalog").innerHTML = '<div class="dangerbox small">Gagal memuat katalog riset.</div>';
  }
}
load();
</script>
</body>
</html>
"""


def serve(settings: Settings, monitor: Monitor) -> None:
    """Jalankan dashboard sampai dihentikan (KeyboardInterrupt)."""
    server = make_server(settings, monitor)
    log.info("Dashboard berjalan di http://%s:%d (loopback saja)", settings.dashboard_host, settings.dashboard_port)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()