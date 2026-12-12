"""Load dan validasi konfigurasi ATLAS AI V1.

Keamanan:
- Aplikasi memakai terminal MetaTrader 5 yang sudah login.
- Tidak ada pembaca, penyimpanan, atau pencatatan password/token/nomor akun.
- config.local.toml diabaikan Git; config.example.toml tidak memuat rahasia.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent

KNOWN_TIMEFRAMES: tuple[str, ...] = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")
DEFAULT_SYMBOLS: tuple[str, ...] = ("EURUSD", "GBPUSD", "USDJPY", "XAUUSD")

_VALID_BACKENDS = ("mt5", "mock")


class ConfigError(ValueError):
    """Konfigurasi tidak valid atau tidak lengkap."""


@dataclass(frozen=True)
class RiskLimits:
    risk_normal_pct: float = 0.5
    risk_selected_pct: float = 0.75
    total_open_risk_pct: float = 1.5
    daily_loss_limit_pct: float = 2.0
    drawdown_limit_pct: float = 8.0
    atr_period: int = 14
    atr_multiplier: float = 2.0
    ema_fast: int = 20
    ema_slow: int = 50
    rsi_period: int = 14

    def __post_init__(self) -> None:
        if self.risk_normal_pct <= 0 or self.risk_selected_pct <= 0:
            raise ConfigError("Persentase risiko harus lebih dari 0.")
        if self.risk_normal_pct > self.risk_selected_pct:
            raise ConfigError("risk_normal_pct tidak boleh lebih besar dari risk_selected_pct.")
        if self.risk_selected_pct > self.total_open_risk_pct:
            raise ConfigError("risk_selected_pct tidak boleh melebihi total_open_risk_pct.")
        if self.daily_loss_limit_pct <= 0 or self.drawdown_limit_pct <= 0:
            raise ConfigError("Batas rugi harian dan drawdown harus lebih dari 0.")
        if self.ema_fast < 2 or self.ema_slow <= self.ema_fast:
            raise ConfigError("EMA harus memenuhi: ema_fast >= 2 dan ema_slow > ema_fast.")
        if self.rsi_period < 2 or self.atr_period < 2:
            raise ConfigError("Periode RSI/ATR harus minimal 2.")
        if self.atr_multiplier <= 0:
            raise ConfigError("atr_multiplier harus lebih dari 0.")


@dataclass(frozen=True)
class Settings:
    root: Path
    data_dir: Path
    log_dir: Path
    db_path: Path
    symbols: tuple[str, ...]
    timeframes: tuple[str, ...]
    refresh_seconds: int
    analysis_bars: int
    dashboard_host: str
    dashboard_port: int
    backend: str
    risk: RiskLimits
    mt5_path: str | None
    mt5_timeout_ms: int
    max_consecutive_errors: int

    @property
    def mock_mode(self) -> bool:
        return self.backend == "mock"


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Format TOML tidak valid: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Isi konfigurasi harus tabel: {path}")
    return data


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _as_float(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{label} harus berupa angka.")
    result = float(value)
    if result != result or result in (float("inf"), float("-inf")):
        raise ConfigError(f"{label} tidak boleh NaN atau infinite.")
    return result


def _as_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{label} harus berupa angka bulat.")
    return value


def _as_str_tuple(value: Any, label: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ConfigError(f"{label} harus daftar tidak kosong.")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f"{label} hanya boleh berisi string tidak kosong.")
        cleaned = item.strip().upper()
        if cleaned not in result:
            result.append(cleaned)
    return tuple(result)


def _build_settings(raw: dict[str, Any], root: Path) -> Settings:
    app = raw.get("app", {})
    dash = raw.get("dashboard", {})
    risk_raw = raw.get("risk", {})
    mt5 = raw.get("mt5", {})

    backend = str(app.get("backend", "mt5")).lower()
    if backend not in _VALID_BACKENDS:
        raise ConfigError(f"app.backend harus salah satu dari {_VALID_BACKENDS}, bukan {backend!r}.")

    symbols = _as_str_tuple(app.get("symbols", DEFAULT_SYMBOLS), "app.symbols")
    timeframes = _as_str_tuple(app.get("timeframes", KNOWN_TIMEFRAMES), "app.timeframes")
    unknown_tfs = [tf for tf in timeframes if tf not in KNOWN_TIMEFRAMES]
    if unknown_tfs:
        raise ConfigError(f"Timeframe tidak dikenal: {unknown_tfs}. Boleh: {list(KNOWN_TIMEFRAMES)}")

    refresh = _as_int(app.get("refresh_seconds", 5), "app.refresh_seconds")
    if not 1 <= refresh <= 300:
        raise ConfigError("app.refresh_seconds harus 1..300.")

    bars = _as_int(app.get("analysis_bars", 500), "app.analysis_bars")
    if bars < 100:
        raise ConfigError("app.analysis_bars minimal 100.")

    port = _as_int(dash.get("port", 8765), "dashboard.port")
    if not 1024 <= port <= 65535:
        raise ConfigError("dashboard.port harus 1024..65535.")

    host = str(dash.get("host", "127.0.0.1"))
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError("dashboard.host harus 127.0.0.1/localhost/::1 (bind loopback saja).")

    risk = RiskLimits(
        risk_normal_pct=_as_float(risk_raw.get("risk_normal_pct", 0.5), "risk.risk_normal_pct"),
        risk_selected_pct=_as_float(risk_raw.get("risk_selected_pct", 0.75), "risk.risk_selected_pct"),
        total_open_risk_pct=_as_float(risk_raw.get("total_open_risk_pct", 1.5), "risk.total_open_risk_pct"),
        daily_loss_limit_pct=_as_float(risk_raw.get("daily_loss_limit_pct", 2.0), "risk.daily_loss_limit_pct"),
        drawdown_limit_pct=_as_float(risk_raw.get("drawdown_limit_pct", 8.0), "risk.drawdown_limit_pct"),
        atr_period=_as_int(risk_raw.get("atr_period", 14), "risk.atr_period"),
        atr_multiplier=_as_float(risk_raw.get("atr_multiplier", 2.0), "risk.atr_multiplier"),
        ema_fast=_as_int(risk_raw.get("ema_fast", 20), "risk.ema_fast"),
        ema_slow=_as_int(risk_raw.get("ema_slow", 50), "risk.ema_slow"),
        rsi_period=_as_int(risk_raw.get("rsi_period", 14), "risk.rsi_period"),
    )

    mt5_path_raw = mt5.get("path", "") or ""
    mt5_path = str(mt5_path_raw).strip() or None

    max_errors = _as_int(mt5.get("max_consecutive_errors", 3), "mt5.max_consecutive_errors")
    if max_errors < 1:
        raise ConfigError("mt5.max_consecutive_errors minimal 1.")

    data_dir = (root / str(app.get("data_dir", "data"))).resolve()
    log_dir = (root / str(app.get("log_dir", "logs"))).resolve()

    return Settings(
        root=root,
        data_dir=data_dir,
        log_dir=log_dir,
        db_path=data_dir / "atlas.sqlite3",
        symbols=symbols,
        timeframes=timeframes,
        refresh_seconds=refresh,
        analysis_bars=bars,
        dashboard_host=host,
        dashboard_port=port,
        backend=backend,
        risk=risk,
        mt5_path=mt5_path,
        mt5_timeout_ms=_as_int(mt5.get("timeout_ms", 5000), "mt5.timeout_ms"),
        max_consecutive_errors=max_errors,
    )


def load_settings(root: Path | str = PROJECT_ROOT) -> Settings:
    """Muat config.toml lalu timpa dengan config.local.toml bila ada."""
    root = Path(root).resolve()
    raw = _merge(_default_raw(), _read_toml(root / "config.toml"))
    local = root / "config.local.toml"
    if local.exists():
        raw = _merge(raw, _read_toml(local))
    return _build_settings(raw, root)


def _default_raw() -> dict[str, Any]:
    return {
        "app": {
            "backend": "mt5",
            "symbols": list(DEFAULT_SYMBOLS),
            "timeframes": list(KNOWN_TIMEFRAMES),
            "refresh_seconds": 5,
            "analysis_bars": 500,
            "data_dir": "data",
            "log_dir": "logs",
        },
        "dashboard": {"host": "127.0.0.1", "port": 8765},
        "risk": {
            "risk_normal_pct": 0.5,
            "risk_selected_pct": 0.75,
            "total_open_risk_pct": 1.5,
            "daily_loss_limit_pct": 2.0,
            "drawdown_limit_pct": 8.0,
            "atr_period": 14,
            "atr_multiplier": 2.0,
            "ema_fast": 20,
            "ema_slow": 50,
            "rsi_period": 14,
        },
        "mt5": {"path": "", "timeout_ms": 5000, "max_consecutive_errors": 3},
    }