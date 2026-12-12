"""Runner Strategy Tester terisolasi untuk ATLAS AI.

Modul ini tidak memanggil API MT5 order dan tidak menulis ke terminal utama.
Jalannya hanya diaktifkan bila:
  * ada instalasi terminal tester terisolasi (exe + data folder khusus),
  * EA .ex5 ter kompilasi di proyek dengan manifest aturan lengkap,
  * pengguna memverifikasi jalur launch (`ATLAS_RUNNER_LAUNCH_VERIFIED=1`),
  * tidak ada job aktif.

Tanpa syarat itu, start_job mengembalikan BLOCKED dan tidak memulai proses.
Semua konfigurasi/log/laporan memakai nama unik; laporan lama tidak ditimpa.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import storage, strategy_lab

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNNER_ROOT = Path(os.environ.get("ATLAS_RUNNER_ROOT", str(PROJECT_ROOT / ".mt5-tester")))
RUNS_DIR = RUNNER_ROOT / "runs"
STATE_PATH = RUNNER_ROOT / "state.json"
ISOLATED_TERMINAL = RUNNER_ROOT / "terminal" / "terminal64.exe"
ISOLATED_DATA = RUNNER_ROOT / "data"
MAIN_TERMINAL = Path(r"C:\Program Files\MetaTrader 5\terminal64.exe")
MAIN_DATA_ROOT = Path(os.environ.get("APPDATA", "")) / "MetaQuotes" / "Terminal"
LABEL = storage.LAB_BACKTEST_LABEL
LOCK = threading.RLock()
_PROCESSES: dict[str, subprocess.Popen[bytes]] = {}
_MONITORS: dict[str, threading.Thread] = {}
_LOG_FILES: dict[str, Any] = {}
DB_PATH: Path | None = None


def configure_db(path: str | Path) -> None:
    global DB_PATH
    DB_PATH = Path(path)


def _db_path() -> Path:
    return DB_PATH or (PROJECT_ROOT / "data" / "atlas.sqlite3")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _epoch() -> float:
    return time.time()


def _new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _pid_alive(pid: int | None) -> bool:
    if not pid or int(pid) <= 0:
        return False
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {int(pid)}", "/NH", "/FO", "CSV"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return str(int(pid)) in result.stdout
    except (OSError, subprocess.SubprocessError):
        return False


def _process_start_time(pid: int) -> str | None:
    """Waktu mulai proses, untuk membuktikan PID bukan proses lain."""
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(Get-Process -Id {int(pid)} -ErrorAction Stop).StartTime.ToUniversalTime().ToString('o')",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        value = result.stdout.strip()
        return value or None
    except (OSError, subprocess.SubprocessError):
        return None


def _process_command_line(pid: int) -> str | None:
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(Get-CimInstance Win32_Process -Filter \"ProcessId={int(pid)}\").CommandLine",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        value = result.stdout.strip()
        return value or None
    except (OSError, subprocess.SubprocessError):
        return None


def _terminal_pids() -> set[int]:
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/NH", "/FO", "CSV"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    pids: set[int] = set()
    for line in result.stdout.splitlines():
        parts = line.split('","')
        for part in parts:
            part = part.strip('"')
            if part.isdigit():
                pids.add(int(part))
    return pids


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def _isolation_ready() -> tuple[bool, list[str], list[str]]:
    reasons: list[str] = []
    messages: list[str] = []
    if not ISOLATED_TERMINAL.is_file():
        reasons.append("ISOLATION_NOT_READY")
        messages.append(
            f"Terminal tester terisolasi tidak ditemukan: {ISOLATED_TERMINAL}. "
            "Jangan memakai/menghentikan terminal utama; siapkan instalasi terpisah dan data folder khusus."
        )
    if not ISOLATED_DATA.is_dir():
        reasons.append("ISOLATION_NOT_READY")
        messages.append(f"Data folder terisolasi tidak ditemukan: {ISOLATED_DATA}.")
    if ISOLATED_TERMINAL.exists() and MAIN_TERMINAL.exists():
        try:
            if ISOLATED_TERMINAL.resolve() == MAIN_TERMINAL.resolve():
                reasons.append("ISOLATION_NOT_READY")
                messages.append("Jalur terminal terisolasi identik dengan terminal utama; tolak.")
        except OSError:
            pass
    if _is_within(RUNNER_ROOT, MAIN_DATA_ROOT):
        reasons.append("ISOLATION_NOT_READY")
        messages.append("Root runner berada di bawah data folder terminal utama; tolak.")
    if not reasons:
        messages.append(
            "Instalasi dan data folder terisolasi terdeteksi; jalur launch tetap harus diverifikasi pengguna."
        )
    return not reasons, reasons, messages


def _launch_verified() -> bool:
    return os.environ.get("ATLAS_RUNNER_LAUNCH_VERIFIED", "0").lower() in {"1", "true", "yes", "on"}


def _find_compiled_ea(ea_path: str) -> tuple[Path | None, str | None]:
    """Temukan .ex5 yang benar-benar ada; jangan menebak dari nama .mq5."""
    path = Path(ea_path)
    if path.suffix.lower() == ".ex5":
        return (path if path.is_file() else None), None
    candidate = path.with_suffix(".ex5")
    if candidate.is_file():
        return candidate, None
    return None, "EA belum punya .ex5 ter kompilasi; compile manual/CLI dulu."


def _effective_parameters(manifest: Any, overrides: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    if manifest is None:
        return ["Manifest aturan tidak ada; parameter EA tidak dapat divalidasi."], overrides
    return strategy_lab.validate_parameters(manifest, overrides)


def _build_set(manifest: Any, parameters: dict[str, Any], set_name: str) -> str:
    lines = [f"// ATLAS backtest set {set_name} — hipotesis eksperimen, bukan janji profit."]
    if manifest is None:
        return "\n".join(lines) + "\n"
    for name, spec in manifest.inputs.items():
        default = spec.get("default") if isinstance(spec, dict) else spec
        value = parameters.get(name, default)
        if isinstance(value, bool):
            value = "true" if value else "false"
        lines.append(f"{name}={value}")
    return "\n".join(lines) + "\n"


def _build_ini(
    *,
    ea_name: str,
    ea_ex5: Path,
    symbol: str,
    timeframe: str,
    from_date: str,
    to_date: str,
    forward_date: str | None,
    model: int,
    forward_mode: int,
    deposit: float,
    currency: str,
    set_name: str,
    report_name: str,
    run_id: str,
) -> str:
    """Config tester eksplisit; kredensial tidak disertakan."""
    # MT5 tester INI memakai kunci Depost; dashboard menampilkannya sebagai deposit.
    lines = [
        "; ATLAS EMA Trend Pullback v0 — Research Only",
        f"; run_id={run_id}",
        "; Hipotesis eksperimen — bukan strategi tervalidasi dan bukan janji profit.",
        f"Expert={ea_name}.ex5",
        f"ExpertParameters={set_name}",
        f"Symbol={symbol}",
        f"Period={timeframe}",
        f"Model={int(model)}",
        f"Depost={float(deposit):.2f}",
        f"Currency={currency}",
        f"FromDate={from_date.replace('-', '')}",
        f"ToDate={to_date.replace('-', '')}",
        "Optimization=0",
        f"ForwardMode={int(forward_mode)}",
    ]
    if int(forward_mode) == 4 and forward_date:
        lines.append(f"ForwardDate={forward_date.replace('-', '')}")
    lines.extend(
        [
            "ShutdownTerminal=1",
            f"Report={report_name}",
        ]
    )
    return "\n".join(lines) + "\n"


def _job_public(job: dict[str, Any]) -> dict[str, Any]:
    """Job untuk dashboard tanpa kredensial/proses internal."""
    public = {key: value for key, value in job.items() if key not in {"_process", "_monitor"}}
    public["label"] = LABEL
    return public


def _active_state() -> dict[str, Any]:
    return _read_json(STATE_PATH)


def _load_job(run_id: str) -> dict[str, Any] | None:
    state = _active_state()
    job = state.get("job") if isinstance(state, dict) else None
    if isinstance(job, dict) and job.get("run_id") == run_id:
        return job
    return None


def _update_state(job: dict[str, Any]) -> None:
    _write_json(STATE_PATH, {"updated_at": _utc_now(), "job": job})


def _status() -> dict[str, Any]:
    isolation_ok, isolation_reasons, isolation_messages = _isolation_ready()
    launch_ok = _launch_verified()
    state = _active_state()
    job = state.get("job") if isinstance(state, dict) else None
    if not isinstance(job, dict):
        job = None
    active_job: dict[str, Any] | None = None
    if job is not None and job.get("status") == "RUNNING":
        pid = job.get("pid")
        if _pid_alive(pid):
            active_job = _job_public(job)
        else:
            # Proses mati; jangan klaim aktif. Batch status ini bukan pemenang jadwal.
            job["status"] = "STALE"
            job["finished_at"] = job.get("finished_at") or _utc_now()
            job["error"] = job.get("error") or "Proses tester tidak lagi hidup; status diperbarui menjadi STALE."
            _update_state(job)
    reasons: list[str] = []
    messages: list[str] = []
    if not isolation_ok:
        reasons.extend(isolation_reasons)
        messages.extend(isolation_messages)
    if not launch_ok:
        reasons.append("LAUNCH_PATH_UNVERIFIED")
        messages.append(
            "Jalankan/automasi launch belum diverifikasi. Set ATLAS_RUNNER_LAUNCH_VERIFIED=1 "
            "setelah memastikan perintah terminal terisolasi benar dan tidak menyentuh terminal utama."
        )
    compiled, compile_error = _find_compiled_ea(
        str(state.get("ea_path")) if state else str(PROJECT_ROOT / "experts" / "ATLAS_EMA_Trend_Pullback_v0.ex5")
    )
    # status() hanya memeriksa EA default; validasi EA terpilih terjadi saat start.
    if compiled is None and not state:
        reasons.append("EA_NOT_COMPILED")
        messages.append(compile_error or "EA default belum punya .ex5.")
    recent = []
    try:
        with storage.connect(_db_path()) as conn:
            recent = storage.recent_backtests(conn, 10)
    except Exception:
        recent = []
    return {
        "available": True,
        "ready": bool(isolation_ok and launch_ok),
        "launch_verified": launch_ok,
        "isolation_ready": isolation_ok,
        "reasons": list(dict.fromkeys(reasons)),
        "messages": list(dict.fromkeys(messages)),
        "manual_steps": [
            "Kompilasi EA .mq5 ke .ex5 (MetaEditor atau CLI terverifikasi); jangan jalankan di chart utama.",
            "Siapkan instalasi terminal terpisah/portable dan data folder khusus; jangan menyalin akun/login/data terminal utama.",
            "Pastikan histori/tick EURUSDm H1 untuk rentang 3 tahun tersedia di data folder terisolasi; jika real ticks tidak ada, pilih model fallback secara eksplisit, bukan diam-diam.",
            "Verifikasi perintah launch terisolasi dan /portable /config; lalu set ATLAS_RUNNER_LAUNCH_VERIFIED=1.",
            "Jalankan satu backtest dari Strategy Lab; tidak ada optimasi massal, cloud agent, atau jalannya otomatis saat aplikasi start.",
        ],
        "runner_root": str(RUNNER_ROOT),
        "runs_dir": str(RUNS_DIR),
        "isolated_terminal": str(ISOLATED_TERMINAL),
        "isolated_data": str(ISOLATED_DATA),
        "main_terminal": str(MAIN_TERMINAL),
        "main_terminal_exists": MAIN_TERMINAL.is_file(),
        "active_job": active_job,
        "last_job": _job_public(job) if job else None,
        "recent_backtests": recent,
        "label": LABEL,
    }


def start_job(
    config: strategy_lab.BacktestConfig,
    *,
    eas: tuple[strategy_lab.EAInfo, ...] | None = None,
    rules_statuses: tuple[strategy_lab.RulesStatus, ...] | None = None,
) -> dict[str, Any]:
    """Validasi, siapkan, dan (jakoibel) jalankan satu job tester terisolasi."""
    if eas is None:
        eas = strategy_lab.discover_eas()
    if rules_statuses is None:
        rules_statuses = tuple(strategy_lab.inspect_rules(ea) for ea in eas)
    eas = tuple(eas)
    rules_statuses = tuple(rules_statuses)
    effective = strategy_lab.effective_config(config)
    allowed_ea_paths = {ea.path for ea in eas}
    validation_errors = strategy_lab.validate_backtest_config(
        effective,
        allowed_symbols=strategy_lab.DEFAULT_SYMBOLS,
        allowed_ea_paths=allowed_ea_paths,
    )
    if validation_errors:
        return {
            "ok": False,
            "status": "INVALID_CONFIG",
            "code": "INVALID_CONFIG",
            "reasons": ["INVALID_CONFIG"],
            "messages": list(validation_errors),
            "errors": list(validation_errors),
            "job": None,
        }
    # Validasi semantik/EA/aturan/parameter tanpa mengklaim runner aktif.
    assessment = strategy_lab.assess_lab(
        eas=eas,
        rules_statuses=rules_statuses,
        config=effective,
        config_errors=(),
        runner_enabled=True,
    )
    if not assessment.can_run:
        return {
            "ok": False,
            "status": "BLOCKED",
            "code": "VALIDATION_BLOCKED",
            "reasons": list(assessment.reasons),
            "messages": list(assessment.messages),
            "errors": [],
            "job": None,
        }
    selected = strategy_lab._find_ea(eas, effective.ea_path)
    if selected is None:
        return {
            "ok": False,
            "status": "BLOCKED",
            "code": "EA_NOT_FOUND",
            "reasons": ["EA_NOT_FOUND"],
            "messages": ["EA terpilih tidak ditemukan."],
            "errors": [],
            "job": None,
        }
    rule_status = next((rule for rule in rules_statuses if rule.ea_path == selected.path), None)
    manifest = rule_status.manifest if rule_status is not None else None
    param_errors, effective_params = _effective_parameters(manifest, effective.parameters)
    if param_errors:
        return {
            "ok": False,
            "status": "BLOCKED",
            "code": "INVALID_PARAMETERS",
            "reasons": ["INVALID_PARAMETERS"],
            "messages": [f"Parameter: {error}" for error in param_errors],
            "errors": param_errors,
            "job": None,
        }
    compiled, compile_error = _find_compiled_ea(effective.ea_path)
    if compiled is None:
        return {
            "ok": False,
            "status": "BLOCKED",
            "code": "EA_NOT_COMPILED",
            "reasons": ["EA_NOT_COMPILED"],
            "messages": [compile_error or "EA .ex5 tidak ditemukan."],
            "errors": [],
            "job": None,
        }
    # Satu job aktif: tolak mulai lebih awal, sebelum membuat output/proses.
    with LOCK:
        active_state = _active_state()
        current = active_state.get("job") if isinstance(active_state, dict) else None
        if isinstance(current, dict) and current.get("status") == "RUNNING" and _pid_alive(current.get("pid")):
            return {
                "ok": False,
                "status": "DUPLICATE_JOB",
                "code": "DUPLICATE_JOB",
                "reasons": ["JOB_ACTIVE"],
                "messages": [f"Job aktif sudah ada: {current.get('run_id')} (PID {current.get('pid')}). Tidak ada proses baru."],
                "errors": [],
                "job": _job_public(current),
            }
    isolation_ok, isolation_reasons, isolation_messages = _isolation_ready()
    if not isolation_ok:
        return {
            "ok": False,
            "status": "BLOCKED",
            "code": "ISOLATION_NOT_READY",
            "reasons": isolation_reasons,
            "messages": isolation_messages,
            "errors": [],
            "job": None,
        }
    if not _launch_verified():
        return {
            "ok": False,
            "status": "BLOCKED",
            "code": "LAUNCH_PATH_UNVERIFIED",
            "reasons": ["LAUNCH_PATH_UNVERIFIED"],
            "messages": [
                "Jalankan/automasi launch belum diverifikasi. Siapkan/install isolated terminal/data, "
                "verifikasi perintah /portable /config, lalu set ATLAS_RUNNER_LAUNCH_VERIFIED=1."
            ],
            "errors": [],
            "job": None,
        }
    with LOCK:
        state = _active_state()
        current = state.get("job") if isinstance(state, dict) else None
        if isinstance(current, dict) and current.get("status") == "RUNNING" and _pid_alive(current.get("pid")):
            return {
                "ok": False,
                "status": "DUPLICATE_JOB",
                "code": "DUPLICATE_JOB",
                "reasons": ["JOB_ACTIVE"],
                "messages": [f"Job aktif sudah ada: {current.get('run_id')} (PID {current.get('pid')}). Tidak ada proses baru."],
                "errors": [],
                "job": _job_public(current),
            }
        run_id = _new_run_id()
        run_dir = RUNS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        report_name = f"ATLAS_EMA_Trend_Pullback_v0_{run_id}.htm"
        log_path = run_dir / "runner.log"
        ini_path = run_dir / "tester.ini"
        set_name = f"ATLAS_EMA_Trend_Pullback_v0_{run_id}.set"
        set_path = run_dir / set_name
        if ini_path.exists() or set_path.exists() or (RUNS_DIR / report_name).exists():
            return {
                "ok": False,
                "status": "BLOCKED",
                "code": "OUTPUT_COLLISION",
                "reasons": ["OUTPUT_COLLISION"],
                "messages": ["Nama output unik bentrok; jalankan ulang agar tidak menimpa."],
                "errors": [],
                "job": None,
            }
        forward_date = effective.forward_date
        if int(effective.forward_mode) == 4 and not forward_date:
            try:
                from datetime import timedelta

                start = datetime.strptime(effective.from_date, "%Y-%m-%d").date()
                end = datetime.strptime(effective.to_date, "%Y-%m-%d").date()
                span = end - start
                forward_date = (end - span / 3).isoformat()
            except ValueError:
                forward_date = None
        set_text = _build_set(manifest, effective_params, set_name)
        ini_text = _build_ini(
            ea_name=compiled.stem,
            ea_ex5=compiled,
            symbol=effective.symbol,
            timeframe=effective.timeframe,
            from_date=effective.from_date,
            to_date=effective.to_date,
            forward_date=forward_date,
            model=effective.model,
            forward_mode=effective.forward_mode,
            deposit=effective.deposit,
            currency=effective.currency,
            set_name=set_name,
            report_name=report_name,
            run_id=run_id,
        )
        # Salin EA .ex5 ke folder Experts isolasi dengan nama unik; jangan menyalin
        # basis data akun/kredensial/data folder terminal utama.
        isolated_experts = ISOLATED_DATA / "MQL5" / "Experts"
        isolated_experts.mkdir(parents=True, exist_ok=True)
        isolated_ea = isolated_experts / f"{compiled.stem}_{run_id}.ex5"
        try:
            if isolated_ea.exists():
                isolated_ea.unlink()
            isolated_ea.write_bytes(compiled.read_bytes())
        except OSError as exc:
            return {
                "ok": False,
                "status": "BLOCKED",
                "code": "ISOLATION_WRITE_FAILED",
                "reasons": ["ISOLATION_WRITE_FAILED"],
                "messages": [f"Gagal menulis EA ke data isolasi: {exc}"],
                "errors": [],
                "job": None,
            }
        # Ubah Expert pada INI agar memakai salinan unik di data isolasi.
        ini_text = ini_text.replace(f"Expert={compiled.stem}.ex5", f"Expert={isolated_ea.name}")
        set_path.write_text(set_text, encoding="utf-8")
        ini_path.write_text(ini_text, encoding="utf-8")
        log_path.write_text(
            "\n".join(
                [
                    f"ATLAS backtest runner — {LABEL}",
                    f"started_at={_utc_now()}",
                    f"run_id={run_id}",
                    f"ea={compiled}",
                    f"isolated_ea={isolated_ea}",
                    f"symbol={effective.symbol}",
                    f"timeframe={effective.timeframe}",
                    f"from={effective.from_date} to={effective.to_date}",
                    f"forward_date={forward_date or ''}",
                    f"deposit={effective.deposit} {effective.currency}",
                    f"model={effective.model} forward_mode={effective.forward_mode} optimization=0",
                    f"config_hash={strategy_lab._config_hash(effective)}",
                    "",
                    "Hipotesis eksperimen — bukan strategi tervalidasi dan bukan janji profit.",
                    "Hasil backtest historis bukan jaminan hasil live.",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        job = {
            "run_id": run_id,
            "job_id": run_id,
            "status": "RUNNING",
            "started_at": _utc_now(),
            "started_ts": _epoch(),
            "ea_name": effective.ea_name,
            "ea_path": str(compiled),
            "symbol": effective.symbol,
            "timeframe": effective.timeframe,
            "from_date": effective.from_date,
            "to_date": effective.to_date,
            "deposit": effective.deposit,
            "currency": effective.currency,
            "model": effective.model,
            "forward_mode": effective.forward_mode,
            "forward_date": forward_date,
            "optimization": 0,
            "parameters": effective_params,
            "config": {
                "ea_name": effective.ea_name,
                "ea_path": str(compiled),
                "symbol": effective.symbol,
                "timeframe": effective.timeframe,
                "from_date": effective.from_date,
                "to_date": effective.to_date,
                "deposit": effective.deposit,
                "currency": effective.currency,
                "model": effective.model,
                "forward_mode": effective.forward_mode,
                "optimization": 0,
                "parameters": effective_params,
                "forward_date": forward_date,
            },
            "config_hash": strategy_lab._config_hash(effective),
            "run_dir": str(run_dir),
            "ini_path": str(ini_path),
            "set_path": str(set_path),
            "log_path": str(log_path),
            "report_name": report_name,
            "report_path": str(RUNS_DIR / report_name),
            "isolated_exe": str(ISOLATED_TERMINAL),
            "isolated_ea": str(isolated_ea),
            "pid": None,
            "process_start_time": None,
            "command_line": None,
            "isolation_note": "Terminal/data folder terisolasi; terminal utama tidak diubah.",
            "error": None,
            "metrics": {},
            "parser_status": None,
            "parser_message": None,
            "label": LABEL,
        }
        # Simpan metadata sebelum launch; jika launch gagal, status FAILED/STALE.
        try:
            with storage.connect(_db_path()) as conn:
                storage.record_backtest_start(conn, job)
        except Exception as exc:
            job["status"] = "FAILED"
            job["error"] = f"Gagal menyimpan metadata: {exc}"
            _update_state(job)
            return {
                "ok": False,
                "status": "FAILED",
                "code": "STORAGE_FAILED",
                "reasons": ["STORAGE_FAILED"],
                "messages": [str(exc)],
                "errors": [],
                "job": _job_public(job),
            }
        _update_state(job)
        log_file = log_path.open("ab", buffering=0)
        _LOG_FILES[run_id] = log_file
        command = [str(ISOLATED_TERMINAL), "/portable", f"/config:{ini_path}"]
        job["command_line"] = " ".join(command)
        try:
            process = subprocess.Popen(
                command,
                cwd=str(ISOLATED_DATA),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        except OSError as exc:
            job["status"] = "FAILED"
            job["error"] = f"Gagal memulai terminal terisolasi: {exc}"
            _update_state(job)
            return {
                "ok": False,
                "status": "FAILED",
                "code": "LAUNCH_FAILED",
                "reasons": ["LAUNCH_FAILED"],
                "messages": [str(exc)],
                "errors": [],
                "job": _job_public(job),
            }
        job["pid"] = process.pid
        job["process_start_time"] = _process_start_time(process.pid)
        job["command_line"] = " ".join(command)
        _update_state(job)
        _PROCESSES[run_id] = process
        monitor = threading.Thread(target=_monitor_job, args=(run_id, process), daemon=True)
        _MONITORS[run_id] = monitor
        monitor.start()
        return {
            "ok": True,
            "status": "RUNNING",
            "code": "RUNNING",
            "reasons": [],
            "messages": ["Job Strategy Tester terisolasi dimulai; pantau di halaman Strategy Lab."],
            "errors": [],
            "job": _job_public(job),
        }


def _monitor_job(run_id: str, process: subprocess.Popen[bytes]) -> None:
    """Tunggu proses, verifikasi laporan job ini, lalu simpan hasil/parser."""
    try:
        _ = process.wait()
    except Exception:
        pass
    with LOCK:
        job = _load_job(run_id)
        if job is None:
            return
        if job.get("status") != "RUNNING":
            return
        log_file = _LOG_FILES.pop(run_id, None)
        if log_file is not None:
            try:
                log_file.close()
            except OSError:
                pass
        job["finished_at"] = _utc_now()
        # Laporan harus unik/terbaru untuk job ini; jangan baca file lama.
        report = RUNS_DIR / job.get("report_name", "")
        parsed = strategy_lab.parse_report(
            report,
            expected_path=report,
            started_at=job.get("started_ts"),
        )
        job["report_path"] = str(report)
        job["report_status"] = parsed.status
        job["parser_status"] = parsed.status
        job["parser_message"] = parsed.message
        job["metrics"] = parsed.metrics if parsed.ok else {}
        if parsed.ok:
            job["status"] = "SUCCEEDED" if parsed.status in {"PARSED", "PARSED_PARTIAL"} else "SUCCEEDED_PARSER_UNCERTAIN"
            job["error"] = None
        else:
            job["status"] = "FAILED"
            job["error"] = parsed.message
        with storage.connect(_db_path()) as conn:
            storage.finish_backtest(
                conn,
                run_id,
                status=job["status"],
                report_path=str(report),
                report_status=parsed.status,
                metrics=job["metrics"],
                parser_status=parsed.status,
                parser_message=parsed.message,
                finished_at=job["finished_at"],
                error=job["error"],
            )
        _update_state(job)
        _PROCESSES.pop(run_id, None)
        _MONITORS.pop(run_id, None)


def cancel_job(job_id: str | None) -> dict[str, Any]:
    """Batalkan hanya PID job yang dimulai aplikasi; tidak menyentuh terminal lain."""
    if not job_id:
        return {"ok": False, "reason": "NO_JOB_ID", "message": "ID job wajib diisi; tidak ada proses yang dihentikan."}
    state = _active_state()
    job = state.get("job") if isinstance(state, dict) else None
    if not isinstance(job, dict) or job.get("job_id") != job_id:
        return {
            "ok": False,
            "reason": "NO_ACTIVE_JOB",
            "message": "Tidak ada job milik aplikasi dengan ID tersebut; tidak ada proses yang dihentikan.",
        }
    if job.get("status") != "RUNNING":
        return {
            "ok": False,
            "reason": "NOT_ACTIVE",
            "message": f"Job {job_id} tidak aktif (status {job.get('status')}); tidak ada proses yang dihentikan.",
        }
    pid = job.get("pid")
    if not _pid_alive(pid):
        job["status"] = "STALE"
        job["finished_at"] = job.get("finished_at") or _utc_now()
        job["error"] = job.get("error") or "Proses sudah tidak ada; status STALE."
        _update_state(job)
        return {"ok": False, "reason": "NO_ACTIVE_JOB", "message": "Proses job tidak lagi hidup; status STALE, tidak ada yang dihentikan."}
    actual_start = _process_start_time(int(pid))
    command = _process_command_line(int(pid))
    expected_exe = str(ISOLATED_TERMINAL)
    expected_run = str(RUNS_DIR)
    owned = (
        actual_start == job.get("process_start_time")
        and command is not None
        and expected_exe.lower() in command.lower()
        and expected_run.lower() in command.lower()
    )
    if not owned:
        return {
            "ok": False,
            "reason": "NOT_OWNED",
            "message": "PID tidak terbukti milik job terisolasi ini (start time/command line tidak cocok); tidak ada proses yang dihentikan.",
        }
    try:
        result = subprocess.run(
            ["taskkill", "/PID", str(int(pid)), "/F"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "reason": "KILL_FAILED", "message": f"Gagal menghentikan PID job: {exc}"}
    if result.returncode != 0:
        return {
            "ok": False,
            "reason": "KILL_FAILED",
            "message": (result.stderr or result.stdout or "taskkill gagal").strip(),
        }
    job["status"] = "CANCELLED"
    job["finished_at"] = _utc_now()
    job["error"] = job.get("error") or "Dibatalkan oleh pengguna; hanya PID job terisolasi ini."
    _update_state(job)
    with storage.connect(_db_path()) as conn:
        storage.finish_backtest(
            conn,
            job["run_id"],
            status="CANCELLED",
            finished_at=job["finished_at"],
            error=job["error"],
        )
    return {
        "ok": True,
        "reason": "CANCELLED",
        "message": f"Job {job_id} dibatalkan; hanya PID {pid} milik job aplikasi yang dihentikan.",
        "job": _job_public(job),
    }


def status() -> dict[str, Any]:
    return _status()