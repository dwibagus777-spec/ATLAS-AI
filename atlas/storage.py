"""Penyimpanan SQLite untuk ATLAS AI V1.

Menyimpan candle, hasil analisis, perhitungan risiko, snapshot ekuitas, audit,
dan log perintah. Tidak menyimpan kredensial atau nomor akun.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

LAB_BACKTEST_LABEL = "BACKTEST HISTORIS — BUKAN JAMINAN HASIL LIVE"

from .analysis import AnalysisResult
from .mt5_client import Candle
from .risk import OpenRiskResult, RiskResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS candles (
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    ts INTEGER NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume INTEGER NOT NULL,
    PRIMARY KEY (symbol, timeframe, ts)
);

CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    ts INTEGER NOT NULL,
    bars_used INTEGER NOT NULL,
    status TEXT NOT NULL,
    score REAL,
    confidence TEXT,
    tier TEXT,
    trend REAL,
    momentum REAL,
    candle_score REAL,
    volatility_regime TEXT,
    atr REAL,
    atr_pct REAL,
    ema_fast REAL,
    ema_slow REAL,
    rsi REAL,
    sma20 REAL,
    patterns TEXT NOT NULL,
    reasons TEXT NOT NULL,
    risk_json TEXT NOT NULL,
    limitations TEXT,
    simulation INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS risk_calculations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    entry REAL,
    stop REAL,
    stop_distance REAL,
    equity REAL,
    risk_pct REAL,
    risk_amount REAL,
    loss_per_lot REAL,
    raw_lots REAL,
    lots REAL,
    actual_risk REAL,
    actual_risk_pct REAL,
    value_per_point REAL,
    status TEXT NOT NULL,
    reasons TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS equity_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    balance REAL NOT NULL,
    equity REAL NOT NULL,
    currency TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    event TEXT NOT NULL,
    symbol TEXT,
    timeframe TEXT,
    detail TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS commands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    command TEXT NOT NULL,
    actor TEXT NOT NULL,
    result TEXT NOT NULL,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS backtest_runs (
    run_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE,
    config_json TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    ea_name TEXT,
    ea_path TEXT,
    symbol TEXT,
    timeframe TEXT,
    from_date TEXT,
    to_date TEXT,
    deposit REAL,
    currency TEXT,
    model INTEGER,
    forward_mode INTEGER,
    forward_date TEXT,
    optimization INTEGER,
    parameters_json TEXT,
    report_path TEXT,
    report_status TEXT,
    metrics_json TEXT,
    parser_status TEXT,
    parser_message TEXT,
    log_path TEXT,
    pid INTEGER,
    process_start_time TEXT,
    isolation_note TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT,
    label TEXT
);

CREATE INDEX IF NOT EXISTS idx_backtest_runs_started ON backtest_runs(started_at DESC);

CREATE INDEX IF NOT EXISTS idx_analyses_symbol_tf_ts ON analyses(symbol, timeframe, ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts DESC);
CREATE INDEX IF NOT EXISTS idx_equity_ts ON equity_snapshots(ts DESC);
"""


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


@contextmanager
def connect(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        conn.commit()
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    """Koneksi sementara untuk operasi singkat (kontrol/audit)."""
    with connect(db_path) as conn:
        yield conn


def init_db(db_path: Path | str) -> Path:
    with connect(db_path) as conn:
        conn.commit()
    return Path(db_path)


def insert_candles(conn: sqlite3.Connection, symbol: str, timeframe: str, candles: Iterable[Candle]) -> int:
    row = conn.execute(
        "SELECT MAX(ts) AS last_ts FROM candles WHERE symbol=? AND timeframe=?",
        (symbol, timeframe),
    ).fetchone()
    last_ts = int(row["last_ts"]) if row and row["last_ts"] is not None else None
    inserted = 0
    for candle in candles:
        if last_ts is not None and candle.time <= last_ts:
            continue
        conn.execute(
            "INSERT OR IGNORE INTO candles(symbol, timeframe, ts, open, high, low, close, volume)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (symbol, timeframe, candle.time, candle.open, candle.high, candle.low, candle.close, candle.volume),
        )
        inserted += 1
    conn.commit()
    return inserted


def last_candle_ts(conn: sqlite3.Connection, symbol: str, timeframe: str) -> int | None:
    row = conn.execute(
        "SELECT MAX(ts) AS last_ts FROM candles WHERE symbol=? AND timeframe=?",
        (symbol, timeframe),
    ).fetchone()
    return int(row["last_ts"]) if row and row["last_ts"] is not None else None


def save_analysis(
    conn: sqlite3.Connection,
    result: AnalysisResult,
    risk: RiskResult,
    open_risk: OpenRiskResult | None = None,
    simulation: bool = False,
) -> tuple[int, int]:
    cur = conn.execute(
        "INSERT INTO analyses(symbol, timeframe, ts, bars_used, status, score, confidence, tier,"
        " trend, momentum, candle_score, volatility_regime, atr, atr_pct, ema_fast, ema_slow, rsi, sma20,"
        " patterns, reasons, risk_json, limitations, simulation, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            result.symbol,
            result.timeframe,
            result.ts,
            result.bars_used,
            result.status,
            result.score,
            result.confidence,
            result.tier,
            result.trend,
            result.momentum,
            result.candle_score,
            result.volatility_regime,
            result.atr,
            result.atr_pct,
            result.ema_fast,
            result.ema_slow,
            result.rsi,
            result.sma20,
            _json([dict(p) for p in result.patterns]),
            _json(list(result.reasons)),
            _json(risk.to_dict()),
            result.limitations,
            int(bool(simulation)),
            int(result.ts),
        ),
    )
    analysis_id = int(cur.lastrowid)
    cur2 = conn.execute(
        "INSERT INTO risk_calculations(analysis_id, symbol, timeframe, entry, stop, stop_distance, equity,"
        " risk_pct, risk_amount, loss_per_lot, raw_lots, lots, actual_risk, actual_risk_pct, value_per_point,"
        " status, reasons, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            analysis_id,
            result.symbol,
            result.timeframe,
            risk.entry,
            risk.stop,
            risk.stop_distance,
            risk.equity,
            risk.risk_pct,
            risk.risk_amount,
            risk.loss_per_lot,
            risk.raw_lots,
            risk.lots,
            risk.actual_risk,
            risk.actual_risk_pct,
            risk.value_per_point,
            risk.status,
            _json(list(risk.reasons)),
            int(result.ts),
        ),
    )
    conn.commit()
    return analysis_id, int(cur2.lastrowid)


def save_equity(conn: sqlite3.Connection, ts: int, balance: float, equity: float, currency: str) -> None:
    conn.execute(
        "INSERT INTO equity_snapshots(ts, balance, equity, currency) VALUES (?, ?, ?, ?)",
        (int(ts), float(balance), float(equity), str(currency)),
    )
    conn.commit()


def equity_peak(conn: sqlite3.Connection) -> float | None:
    row = conn.execute("SELECT MAX(equity) AS peak FROM equity_snapshots").fetchone()
    return float(row["peak"]) if row and row["peak"] is not None else None


def prune_equity(conn: sqlite3.Connection, keep: int = 10000) -> int:
    row = conn.execute("SELECT MIN(id) AS first_id FROM equity_snapshots").fetchone()
    if row is None or row["first_id"] is None:
        return 0
    count = conn.execute("SELECT COUNT(*) AS n FROM equity_snapshots").fetchone()["n"]
    if count <= keep:
        return 0
    cutoff_id = conn.execute("SELECT id FROM equity_snapshots ORDER BY id DESC LIMIT 1 OFFSET ?", (keep - 1,)).fetchone()["id"]
    cur = conn.execute("DELETE FROM equity_snapshots WHERE id < ?", (cutoff_id,))
    conn.commit()
    return cur.rowcount


def record_audit(
    conn: sqlite3.Connection,
    event: str,
    detail: dict | None = None,
    *,
    symbol: str | None = None,
    timeframe: str | None = None,
    ts: int | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO audit_log(ts, event, symbol, timeframe, detail) VALUES (?, ?, ?, ?, ?)",
        (int(ts) if ts is not None else _now(), event, symbol, timeframe, _json(detail or {})),
    )
    conn.commit()
    return int(cur.lastrowid)


def record_command(
    conn: sqlite3.Connection,
    command: str,
    actor: str,
    result: str,
    detail: dict | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO commands(ts, command, actor, result, detail) VALUES (?, ?, ?, ?, ?)",
        (_now(), command.upper(), actor, result, _json(detail or {})),
    )
    conn.commit()
    return int(cur.lastrowid)


def meta_get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return str(row["value"]) if row else None


def meta_set(conn: sqlite3.Connection, key: str, value: object) -> None:
    conn.execute(
        "INSERT INTO meta(key, value, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, str(value), _now()),
    )
    conn.commit()


def recent_analyses(
    conn: sqlite3.Connection,
    limit: int = 100,
    *,
    symbol: str | None = None,
    timeframe: str | None = None,
) -> list[dict[str, object]]:
    clauses: list[str] = []
    params: list[object] = []
    if symbol:
        clauses.append("symbol=?")
        params.append(symbol.upper())
    if timeframe:
        clauses.append("timeframe=?")
        params.append(timeframe.upper())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM analyses {where} ORDER BY id DESC LIMIT ?",
        (*params, int(limit)),
    ).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        for key in ("patterns", "reasons"):
            try:
                item[key] = json.loads(item[key])
            except (TypeError, json.JSONDecodeError):
                item[key] = []
        try:
            item["risk"] = json.loads(item.pop("risk_json"))
        except (TypeError, json.JSONDecodeError):
            item["risk"] = {}
        item["time"] = _iso(int(item["ts"]))
        result.append(item)
    return result


def recent_risk(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT * FROM risk_calculations ORDER BY id DESC LIMIT ?",
        (int(limit),),
    ).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        try:
            item["reasons"] = json.loads(item.pop("reasons"))
        except (TypeError, json.JSONDecodeError):
            item["reasons"] = []
        result.append(item)
    return result


def recent_audit(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, object]]:
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        try:
            item["detail"] = json.loads(item["detail"])
        except (TypeError, json.JSONDecodeError):
            item["detail"] = {}
        item["time"] = _iso(int(item["ts"]))
        result.append(item)
    return result


def recent_commands(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, object]]:
    rows = conn.execute("SELECT * FROM commands ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        try:
            item["detail"] = json.loads(item["detail"]) if item["detail"] else {}
        except (TypeError, json.JSONDecodeError):
            item["detail"] = {}
        item["time"] = _iso(int(item["ts"]))
        result.append(item)
    return result


def candles_for(
    conn: sqlite3.Connection,
    symbol: str,
    timeframe: str,
    limit: int = 200,
) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT ts, open, high, low, close, volume FROM candles"
        " WHERE symbol=? AND timeframe=? ORDER BY ts DESC LIMIT ?",
        (symbol.upper(), timeframe.upper(), int(limit)),
    ).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        item["time"] = _iso(int(item["ts"]))
        result.append(item)
    result.reverse()
    return result


def _now() -> int:
    import time

    return int(time.time())


def _iso(ts: int) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


def record_backtest_start(conn: sqlite3.Connection, job: dict[str, Any]) -> int:
    """Simpan metadata/job backtest di SQLite tanpa kredensial."""
    cur = conn.execute(
        "INSERT INTO backtest_runs("
        "run_id, job_id, config_json, config_hash, status, ea_name, ea_path, symbol, timeframe,"
        " from_date, to_date, deposit, currency, model, forward_mode, forward_date, optimization,"
        " parameters_json, report_path, report_status, metrics_json, parser_status, parser_message,"
        " log_path, pid, process_start_time, isolation_note, started_at, finished_at, error, label)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(job["run_id"]),
            str(job["job_id"]),
            _json(job.get("config", {})),
            str(job.get("config_hash", "")),
            str(job.get("status", "RUNNING")),
            job.get("ea_name"),
            job.get("ea_path"),
            job.get("symbol"),
            job.get("timeframe"),
            job.get("from_date"),
            job.get("to_date"),
            job.get("deposit"),
            job.get("currency"),
            job.get("model"),
            job.get("forward_mode"),
            job.get("forward_date"),
            job.get("optimization", 0),
            _json(job.get("parameters", {})),
            job.get("report_path"),
            job.get("report_status"),
            _json(job.get("metrics", {})),
            job.get("parser_status"),
            job.get("parser_message"),
            job.get("log_path"),
            job.get("pid"),
            job.get("process_start_time"),
            job.get("isolation_note"),
            job.get("started_at") or _iso(_now()),
            None,
            None,
            LAB_BACKTEST_LABEL,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def finish_backtest(conn: sqlite3.Connection, run_id: str, **fields: Any) -> int:
    """Perbarui hasil/job backtest; tidak menimpa laporan, hanya metadata."""
    allowed = {
        "status",
        "report_path",
        "report_status",
        "metrics",
        "parser_status",
        "parser_message",
        "log_path",
        "pid",
        "process_start_time",
        "isolation_note",
        "finished_at",
        "error",
    }
    unknown = sorted(set(fields) - allowed)
    if unknown:
        raise ValueError(f"Kolom tidak diperbolehkan: {', '.join(unknown)}")
    if not fields:
        return 0
    assignments: list[str] = []
    values: list[Any] = []
    for key in sorted(allowed.intersection(fields)):
        value = fields[key]
        column = "metrics_json" if key == "metrics" else key
        if key == "metrics":
            value = _json(value or {})
        elif key in {"report_path", "log_path", "error", "finished_at"}:
            value = str(value) if value is not None else None
        elif key == "pid" or key == "process_start_time" or key == "isolation_note":
            value = str(value) if value is not None else None
        assignments.append(f"{column} = ?")
        values.append(value)
    values.append(run_id)
    cur = conn.execute(
        f"UPDATE backtest_runs SET {', '.join(assignments)} WHERE run_id = ?",
        values,
    )
    conn.commit()
    return int(cur.rowcount)


def recent_backtests(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT * FROM backtest_runs ORDER BY started_at DESC LIMIT ?",
        (int(limit),),
    ).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        for json_key, target in (
            ("config_json", "config"),
            ("parameters_json", "parameters"),
            ("metrics_json", "metrics"),
        ):
            value = item.pop(json_key, {})
            try:
                parsed = json.loads(value) if isinstance(value, str) and value else {}
            except (TypeError, json.JSONDecodeError):
                parsed = {}
            item[target] = parsed if isinstance(parsed, dict) else {}
        item["label"] = LAB_BACKTEST_LABEL
        result.append(item)
    return result