"""Mesin state Start/Stop/Pause/Emergency Stop untuk ATLAS AI V1.

Emergency Stop menghentikan pemantauan dan memerlukan STOP lalu START
untuk dijalankan ulang. V1 tidak pernah mengirim order.
"""

from __future__ import annotations

import logging
import threading
import time
from enum import Enum
from typing import Any

from .config import Settings
from .engine import CycleResult, Engine
from .mt5_client import DemoViolation
from . import storage

log = logging.getLogger("atlas.monitor")


class MonitorState(str, Enum):
    STOPPED = "STOPPED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    ERROR = "ERROR"


_VALID_COMMANDS = {"START", "STOP", "PAUSE", "EMERGENCY"}
_ALLOWED_FROM = {
    "START": {MonitorState.STOPPED, MonitorState.PAUSED, MonitorState.ERROR},
    "STOP": {MonitorState.RUNNING, MonitorState.PAUSED, MonitorState.EMERGENCY_STOP, MonitorState.ERROR},
    "PAUSE": {MonitorState.RUNNING},
    "EMERGENCY": {
        MonitorState.STOPPED,
        MonitorState.RUNNING,
        MonitorState.PAUSED,
        MonitorState.EMERGENCY_STOP,
        MonitorState.ERROR,
    },
}


class Monitor:
    def __init__(self, engine: Engine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings
        self._state = MonitorState.STOPPED
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._started_at: float | None = None
        self._last_cycle: CycleResult | None = None
        self._last_error: str | None = None
        self._consecutive_errors = 0
        self._cycles = 0

    # --- state / kontrol ------------------------------------------------------
    @property
    def state(self) -> MonitorState:
        with self._lock:
            return self._state

    def request_command(self, command: str, actor: str = "dashboard") -> tuple[bool, str]:
        command = (command or "").strip().upper()
        if command not in _VALID_COMMANDS:
            return False, f"Perintah tidak dikenal: {command!r}"
        with self._lock:
            current = self._state
            if current not in _ALLOWED_FROM[command]:
                ok = False
                message = {
                    "START": f"Tidak boleh START dari {current.value}; STOP dulu bila sedang Emergency Stop.",
                    "STOP": f"Tidak ada proses yang berjalan untuk STOP ({current.value}).",
                    "PAUSE": f"PAUSE hanya berlaku saat RUNNING (sekarang {current.value}).",
                    "EMERGENCY": f"Emergency tidak valid dari {current.value}.",
                }[command]
            else:
                ok = True
                message = {
                    "START": "Memulai pemantauan.",
                    "STOP": "Menghentikan pemantauan.",
                    "PAUSE": "Memenkan pemantauan.",
                    "EMERGENCY": "Emergency Stop aktif.",
                }[command]
                if command == "START":
                    self._state = MonitorState.RUNNING
                    self._consecutive_errors = 0
                    self._last_error = None
                    self._started_at = time.time()
                    if self._thread is None or not self._thread.is_alive():
                        self._start_thread()
                elif command == "STOP":
                    self._state = MonitorState.STOPPED
                    self._started_at = None
                elif command == "PAUSE":
                    self._state = MonitorState.PAUSED
                else:
                    self._state = MonitorState.EMERGENCY_STOP
                    self._last_error = "Emergency Stop aktif."
                    with storage.transaction(self.engine.db_path) as conn:
                        storage.record_audit(
                            conn,
                            "emergency_stop",
                            {"reason": "Emergency Stop diminta pengguna.", "simulation_mode": self.settings.mock_mode},
                            ts=int(time.time()),
                        )
            with storage.transaction(self.engine.db_path) as conn:
                storage.record_command(
                    conn,
                    command,
                    actor,
                    "OK" if ok else "REJECTED",
                    {"from": current.value, "message": message},
                )
                storage.record_audit(
                    conn,
                    "command" if ok else "command_rejected",
                    {"command": command, "actor": actor, "from": current.value, "message": message},
                    ts=int(time.time()),
                )
        return ok, message

    def _emediate(self, reason: str) -> None:
        """Dipakai oleh loop saat gate/akun memaksa berhenti."""
        with self._lock:
            if self._state in (MonitorState.EMERGENCY_STOP, MonitorState.STOPPED):
                return
            self._state = MonitorState.EMERGENCY_STOP
            self._last_error = reason
            self._consecutive_errors = 0
            with storage.transaction(self.engine.db_path) as conn:
                storage.record_audit(
                    conn,
                    "emergency_stop",
                    {"reason": reason, "simulation_mode": self.settings.mock_mode},
                    ts=int(time.time()),
                )
        log.warning("Emergency Stop otomatis: %s", reason)

    def _start_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="atlas-monitor", daemon=True)
        self._thread.start()

    def start_loop(self) -> None:
        """Mulai loop (dipakai CLI mode monitor)."""
        with self._lock:
            self._state = MonitorState.RUNNING
            self._started_at = time.time()
            self._start_thread()

    def stop_loop(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._state = MonitorState.STOPPED
            self._started_at = None
        thread = self._thread
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=5)

    # --- loop -----------------------------------------------------------------
    def _run(self) -> None:
        refresh = max(1, self.settings.refresh_seconds)
        while not self._stop_event.is_set():
            with self._lock:
                state = self._state
            if state is not MonitorState.RUNNING:
                self._stop_event.wait(refresh)
                continue
            try:
                result = self.engine.cycle()
                self._cycles += 1
                with self._lock:
                    self._last_cycle = result
                    self._consecutive_errors = 0
                    self._last_error = None
                if result.gate is not None and result.gate.status == "BLOCKED":
                    self._emediate("Gate batas risiko dilanggar: " + "; ".join(result.gate.reasons))
            except DemoViolation as exc:
                with self._lock:
                    self._consecutive_errors += 1
                    self._last_error = str(exc)
                self._emediate(f"Akun/demo tidak dapat dipastikan: {exc}")
            except Exception as exc:  # noqa: BLE001 - diperlukan agar loop tetap terkendali
                with self._lock:
                    self._consecutive_errors += 1
                    self._last_error = str(exc)
                    failures = self._consecutive_errors
                if failures >= self.settings.max_consecutive_errors:
                    with self._lock:
                        if self._state is not MonitorState.EMERGENCY_STOP:
                            self._state = MonitorState.ERROR
                    with storage.transaction(self.engine.db_path) as conn:
                        storage.record_audit(
                            conn,
                            "backend_error",
                            {"error": str(exc), "consecutive_errors": failures},
                            ts=int(time.time()),
                        )
                    log.error("Backend error (%d kali): %s", failures, exc)
                else:
                    log.warning("Percobaan siklus gagal (%d/%d): %s", failures, self.settings.max_consecutive_errors, exc)
            self._stop_event.wait(refresh)

    # --- status ---------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        with self._lock:
            state = self._state
            last_cycle = self._last_cycle
            last_error = self._last_error
            started = self._started_at
            consecutive = self._consecutive_errors
            cycles = self._cycles
        now = time.time()
        age = round(now - last_cycle.ts, 1) if last_cycle else None
        return {
            "state": state.value,
            "state_label": _state_label(state),
            "started_at": _iso(started) if started else None,
            "uptime_seconds": round(now - started, 1) if started else None,
            "last_cycle_ts": last_cycle.ts if last_cycle else None,
            "last_cycle_time": _iso(last_cycle.ts) if last_cycle else None,
            "last_cycle_age_seconds": age,
            "connected": bool(last_cycle is not None and age is not None and age <= max(30, self.settings.refresh_seconds * 4)),
            "last_cycle": _cycle_summary(last_cycle),
            "account": _account_summary(last_cycle.account) if last_cycle and last_cycle.account else None,
            "gate": last_cycle.gate.to_dict() if last_cycle and last_cycle.gate else None,
            "open_risk": _open_risk_summary(last_cycle.open_risk) if last_cycle and last_cycle.open_risk else None,
            "last_error": last_error,
            "consecutive_errors": consecutive,
            "cycles": cycles,
            "simulation_mode": self.settings.mock_mode,
            "refresh_seconds": self.settings.refresh_seconds,
        }


def _account_summary(account: Any) -> dict[str, Any] | None:
    if account is None:
        return None
    return {
        "server": getattr(account, "server", None),
        "trade_mode": getattr(account, "trade_mode", None),
        "is_demo": getattr(account, "is_demo", None),
        "is_simulation": getattr(account, "is_simulation", None),
        "balance": getattr(account, "balance", None),
        "equity": getattr(account, "equity", None),
        "currency": getattr(account, "currency", None),
        "leverage": getattr(account, "leverage", None),
    }


def _open_risk_summary(open_risk: Any) -> dict[str, Any] | None:
    if open_risk is None:
        return None
    return {
        "total_amount": open_risk.total_amount,
        "complete": open_risk.complete,
        "items": [
            {
                "symbol": item.symbol,
                "side": item.side,
                "volume": item.volume,
                "price_open": item.price_open,
                "stop": item.stop,
                "risk_amount": item.risk_amount,
                "note": item.note,
            }
            for item in open_risk.items
        ],
        "reasons": list(open_risk.reasons),
    }


def _state_label(state: MonitorState) -> str:
    return {
        MonitorState.STOPPED: "Berhenti",
        MonitorState.RUNNING: "Berjalan",
        MonitorState.PAUSED: "Dijeda",
        MonitorState.EMERGENCY_STOP: "Stop Darurat",
        MonitorState.ERROR: "Error",
    }[state]


def _cycle_summary(result: CycleResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    return {
        "ts": result.ts,
        "time": _iso(result.ts),
        "analyses_ok": result.analyses_ok,
        "analyses_skipped": result.analyses_skipped,
        "errors": list(result.errors),
        "gate_status": result.gate.status if result.gate else None,
        "gate_reasons": list(result.gate.reasons) if result.gate else [],
    }


def _iso(ts: float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")