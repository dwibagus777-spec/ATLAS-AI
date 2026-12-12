"""Strategy Lab / backtest inspection and status for ATLAS AI.

Tahap ini sengaja hanya membaca dan menilai kesiapan. Modul ini tidak membuka
MetaTrader 5, tidak menjalankan proses, tidak memaksa order, dan tidak mem-
parse laporan. EA dan aturan harus benar-benar ada; tanpa keduanya, hasil yang
dipulangkan adalah status blocked, bukan angka backtest.

Aturan main:
- Tidak ada kredensial, password, token, atau nomor akun.
- Tidak ada pemanggilan API order live.
- Tidak ada optimasi massal, agen jaringan/cloud, atau jalannya otomatis.
- Pembatalan hanya boleh menargetkan proses yang dimulai aplikasi; karena
  belum ada runner/job, fungsi ini menolak dengan NO_ACTIVE_JOB.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_RULES: tuple[str, ...] = (
    "entry",
    "exit",
    "stop_loss",
    "take_profit",
    "position_size",
    "transaction_costs",
    "repeat_position_rule",
)

REQUIRED_RULE_LABELS: dict[str, str] = {
    "entry": "Aturan entry (simbol, waktu, kondisi, harga/fill).",
    "exit": "Aturan exit (TP/SL/trailing/manual).",
    "stop_loss": "Stop loss per posisi/strategi dan batas kerugian.",
    "take_profit": "Take profit per posisi/strategi.",
    "position_size": "Ukuran posisi/lot, langkah volume, dan batas maksimum.",
    "transaction_costs": "Biaya: spread, komisi, swap, dan slippage.",
    "repeat_position_rule": "Aturan posisi berulang/grid/recovery: maksimum lapisan, multiplikator, dan saat berhenti.",
}

PREREQUISITES: tuple[str, ...] = (
    "EA .ex5/.mq5 yang benar-benar ada dan tersedia, bukan nama atau asumsi.",
    "EA .ex5 ter kompilasi (bukan hanya .mq5), atau instruksi kompilasi manual dijalankan dengan aman.",
    "Manifest aturan eksplisit untuk entry, exit, stop loss, take profit, ukuran posisi, biaya, dan aturan posisi berulang.",
    "Data historis/tick yang cukup untuk simbol, timeframe, dan rentang tanggal yang dipilih.",
    "Strategy Tester MT5 beserta jalur proses tester terpisah yang aman; jangan memakai terminal live milik pengguna.",
    "Kredensial tidak disimpan; sesi demo/tester disiapkan dan dijalankan oleh pengguna di terminal terpisah.",
    "Laporan MT5 yang benar-benar dihasilkan, bukan laporan lama yang ditimpa atau angka yang diisi tebakan.",
    "Persetujuan eksplisit jika EA memakai grid/recovery/posisi berulang, termasuk batas maksimum lapisan, multiplikator, dan berhenti.",
)

TIMEFRAMES: tuple[str, ...] = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")

MODELS: dict[int, str] = {
    0: "Every tick",
    1: "1 minute OHLC",
    2: "Open prices only",
    3: "Math calculations",
    4: "Every tick based on real ticks",
}

FORWARD_MODES: dict[int, str] = {
    0: "Tanpa forward test",
    4: "Forward 1/3 (custom)",
}

DEFAULT_SYMBOLS: tuple[str, ...] = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "XAUUSD",
    "EURUSDm",
    "GBPUSDm",
    "USDJPYm",
    "XAUUSDm",
    "XAUUSD247m",
)

DATE_MIN = date(2000, 1, 1)
MAX_RANGE_DAYS = 5 * 366
MAX_DEPOSIT = 10_000_000.0
MAX_PARAMS = 64
MAX_PARAM_KEY = 64
MAX_PARAM_VALUE = 256

GRID_TOKENS = (
    "MaxLayers",
    "RecoveryMode",
    "Mult_Aggressive",
    "Mult_Conservative",
    "GetSmartLot",
    "LayerMult",
    "LayerStep",
)

ORDER_TOKENS = (
    "m_trade.Buy",
    "m_trade.Sell",
    "PositionClose",
    "OrderSend",
)

MT5_EXECUTABLE = Path(r"C:\Program Files\MetaTrader 5\terminal64.exe")
MT5_VERSION = "5.0.0.6230"


def _non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def _iso_mtime(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        return ""


@dataclass(frozen=True)
class EAInfo:
    name: str
    path: str
    compiled_path: str | None
    scope: str  # "project" or "terminal"
    kind: str  # "mq5", "ex5", or "mq5+ex5"
    size_bytes: int
    modified: str
    source_available: bool
    has_tester_guard: bool | None
    grid_indicators: tuple[str, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class RulesManifest:
    ea_name: str
    path: str
    entry: str
    exit: str
    stop_loss: str
    take_profit: str
    position_size: str
    transaction_costs: str
    repeat_position_rule: str
    inputs: dict[str, Any] = field(default_factory=dict)
    disclaimer: str = ""


@dataclass(frozen=True)
class RulesStatus:
    ea_path: str
    manifest: RulesManifest | None
    path: str | None
    missing: tuple[str, ...]
    parse_error: str | None


@dataclass(frozen=True)
class BacktestConfig:
    ea_name: str
    ea_path: str
    symbol: str
    timeframe: str
    from_date: str
    to_date: str
    deposit: float
    currency: str
    model: int
    forward_mode: int = 0
    optimization: int = 0
    parameters: dict[str, Any] = field(default_factory=dict)
    forward_date: str | None = None


@dataclass(frozen=True)
class LabAssessment:
    can_run: bool
    status: str
    reasons: tuple[str, ...]
    messages: tuple[str, ...]
    eas: tuple[EAInfo, ...]
    rules: tuple[RulesStatus, ...]
    config: BacktestConfig | None
    config_errors: tuple[str, ...]
    required_rules: tuple[str, ...]
    prerequisites: tuple[str, ...]
    runner_enabled: bool
    job_active: bool = False


@dataclass(frozen=True)
class RunResult:
    ok: bool
    status: str
    reasons: tuple[str, ...]
    messages: tuple[str, ...]
    errors: tuple[str, ...] = ()
    config_hash: str = ""


@dataclass(frozen=True)
class CancelResult:
    ok: bool
    reason: str
    message: str


@dataclass(frozen=True)
class ReportParseResult:
    ok: bool
    status: str
    metrics: dict[str, Any]
    message: str


def _describe_ea(
    source_path: Path | None,
    compiled_path: Path | None,
    project_root: Path,
) -> EAInfo:
    primary = source_path or compiled_path
    assert primary is not None
    name = primary.stem
    source = _read_text(source_path) if source_path is not None else None
    source_available = source is not None
    guard: bool | None = None
    grid: tuple[str, ...] = ()
    notes: list[str] = []

    if source is not None:
        guard = re.search(r"MQLInfoInteger\s*\(\s*MQL_TESTER\s*\)", source) is not None
        grid = tuple(token for token in GRID_TOKENS if token in source)
        orders = tuple(token for token in ORDER_TOKENS if token in source)
        if not guard:
            notes.append(
                "Tidak ada guard MQLInfoInteger(MQL_TESTER); sumber ini dapat berjalan di chart live."
            )
        if grid:
            notes.append(
                "Indikator grid/recovery/order berulang terdeteksi: " + ", ".join(grid) + "."
            )
        if orders:
            notes.append(
                "Ada API order/close (" + ", ".join(orders) + "); EA ini berpotensi mengirim/menutup order jika dipasang di chart live."
            )
    else:
        notes.append("Sumber .mq5 tidak ada/tidak dapat dibaca; aturan tidak dapat diverifikasi dari kode.")

    if compiled_path is not None and source_path is not None and compiled_path != source_path:
        notes.append(f"File kompilasi: {compiled_path.name}.")

    scope = "project" if _is_under(primary, project_root) else "terminal"
    kind = "mq5+ex5" if source_path is not None and compiled_path is not None else ("mq5" if source_path is not None else "ex5")
    size = 0
    for path in (source_path, compiled_path):
        if path is not None:
            try:
                size += path.stat().st_size
            except OSError:
                pass

    return EAInfo(
        name=name,
        path=str(source_path or compiled_path),
        compiled_path=str(compiled_path) if compiled_path is not None else None,
        scope=scope,
        kind=kind,
        size_bytes=size,
        modified=_iso_mtime(primary),
        source_available=source_available,
        has_tester_guard=guard,
        grid_indicators=grid,
        notes=tuple(notes),
    )


def scan_ea_dirs(
    directories: Iterable[str | Path],
    project_root: str | Path | None = None,
) -> tuple[EAInfo, ...]:
    """Scan satu tingkat direktori Experts; gabungkan .mq5/.ex5 berdasarkan nama."""
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    grouped: dict[str, list[Path]] = {}
    for directory in directories:
        folder = Path(directory)
        if not folder.is_dir():
            continue
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_file():
                continue
            if entry.suffix.lower() not in {".ex5", ".mq5"}:
                continue
            grouped.setdefault(entry.stem, []).append(entry)

    eas: list[EAInfo] = []
    for _stem, paths in grouped.items():
        source = next((path for path in paths if path.suffix.lower() == ".mq5"), None)
        compiled = next((path for path in paths if path.suffix.lower() == ".ex5"), None)
        if source is None and compiled is None:
            continue
        eas.append(_describe_ea(source, compiled, root))
    return tuple(sorted(eas, key=lambda item: (item.scope, item.name.lower())))


def default_ea_dirs(project_root: str | Path | None = None) -> tuple[Path, ...]:
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    directories = [root / "experts"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        terminal_root = Path(appdata) / "MetaQuotes" / "Terminal"
        if terminal_root.is_dir():
            try:
                for data_dir in sorted(terminal_root.iterdir()):
                    experts = data_dir / "MQL5" / "Experts"
                    if experts.is_dir():
                        directories.append(experts)
            except OSError:
                pass
    deduplicated: list[Path] = []
    seen: set[str] = set()
    for directory in directories:
        try:
            key = str(directory.resolve())
        except OSError:
            key = str(directory)
        if key not in seen:
            seen.add(key)
            deduplicated.append(directory)
    return tuple(deduplicated)


def discover_eas(project_root: str | Path | None = None) -> tuple[EAInfo, ...]:
    root = Path(project_root) if project_root is not None else PROJECT_ROOT
    return scan_ea_dirs(default_ea_dirs(root), root)


def inspect_rules(ea: EAInfo) -> RulesStatus:
    stem = Path(ea.path).stem
    for suffix in (".strategy.json", ".rules.json"):
        candidate = Path(ea.path).with_name(stem + suffix)
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - pesan error dibawa ke status
            return RulesStatus(ea.path, None, str(candidate), (), f"JSON tidak valid: {exc}")
        if not isinstance(data, dict):
            return RulesStatus(ea.path, None, str(candidate), (), "Manifest harus objek JSON.")
        missing = tuple(key for key in REQUIRED_RULES if not _non_empty_string(data.get(key)))
        if missing:
            return RulesStatus(ea.path, None, str(candidate), missing, None)
        return RulesStatus(
            ea.path,
            RulesManifest(
                ea_name=ea.name,
                path=str(candidate),
                entry=str(data["entry"]),
                exit=str(data["exit"]),
                stop_loss=str(data["stop_loss"]),
                take_profit=str(data["take_profit"]),
                position_size=str(data["position_size"]),
                transaction_costs=str(data["transaction_costs"]),
                repeat_position_rule=str(data["repeat_position_rule"]),
                inputs=data.get("inputs", {}) if isinstance(data.get("inputs", {}), dict) else {},
                disclaimer=str(data.get("disclaimer", "")),
            ),
            str(candidate),
            (),
            None,
        )
    return RulesStatus(ea.path, None, None, REQUIRED_RULES, None)


def validate_backtest_config(
    config: BacktestConfig,
    *,
    allowed_symbols: Iterable[str] | None = None,
    allowed_ea_paths: Iterable[str] | None = None,
) -> tuple[str, ...]:
    errors: list[str] = []

    if not _non_empty_string(config.ea_name):
        errors.append("Nama EA wajib diisi.")
    if not _non_empty_string(config.ea_path):
        errors.append("Path EA wajib diisi.")
    else:
        ea_path = Path(config.ea_path)
        if not ea_path.is_file():
            errors.append("File EA tidak ditemukan.")
        elif ea_path.suffix.lower() not in {".ex5", ".mq5"}:
            errors.append("Ekstensi EA harus .ex5 atau .mq5.")
        elif allowed_ea_paths is not None:
            try:
                resolved = ea_path.resolve()
            except OSError:
                resolved = ea_path
            allowed = {Path(path).resolve() for path in allowed_ea_paths}
            if resolved not in allowed:
                errors.append("EA tidak ada dalam daftar EA yang ditemukan/diizinkan.")

    symbol = config.symbol.strip().upper()
    if not symbol:
        errors.append("Simbol wajib diisi.")
    elif re.search(r"[/\\:*?\"<>|\[\]]", symbol) or len(symbol) > 64:
        errors.append("Format simbol tidak valid.")
    elif allowed_symbols is not None:
        allowed = {item.upper() for item in allowed_symbols}
        if symbol not in allowed:
            errors.append("Simbol tidak ada dalam daftar simbol yang diizinkan.")

    if config.timeframe not in TIMEFRAMES:
        errors.append("Timeframe tidak valid.")

    try:
        start = date.fromisoformat(config.from_date)
        end = date.fromisoformat(config.to_date)
    except ValueError:
        errors.append("Format tanggal harus YYYY-MM-DD.")
    else:
        if start > end:
            errors.append("Tanggal mulai tidak boleh lebih besar dari tanggal akhir.")
        if start < DATE_MIN:
            errors.append("Tanggal mulai terlalu awal (minimal 2000-01-01).")
        if end > date.today():
            errors.append("Tanggal akhir tidak boleh di masa depan.")
        if (end - start).days > MAX_RANGE_DAYS:
            errors.append(f"Rentang maksimal {MAX_RANGE_DAYS} hari.")

    if (
        isinstance(config.deposit, bool)
        or not isinstance(config.deposit, (int, float))
        or not math.isfinite(float(config.deposit))
        or float(config.deposit) <= 0
        or float(config.deposit) > MAX_DEPOSIT
    ):
        errors.append(f"Deposit harus angka lebih dari 0 dan maksimal {MAX_DEPOSIT:,.0f}.")

    if not re.fullmatch(r"[A-Z]{3}", config.currency.strip().upper()):
        errors.append("Mata uang harus kode tiga huruf, contoh USD.")

    if config.model not in MODELS:
        errors.append("Model tester tidak valid.")
    if config.forward_mode not in FORWARD_MODES:
        errors.append("Mode forward tidak valid.")
    elif config.forward_mode == 4:
        forward_date = config.forward_date or compute_forward_date(config)
        if forward_date is None:
            errors.append("Tanggal split forward 1/3 tidak dapat dihitung; periksa rentang tanggal.")
        else:
            try:
                split = date.fromisoformat(forward_date)
                start = date.fromisoformat(config.from_date)
                end = date.fromisoformat(config.to_date)
            except ValueError:
                errors.append("Format tanggal forward tidak valid.")
            else:
                if split <= start or split >= end:
                    errors.append("Tanggal forward harus berada di antara tanggal mulai dan akhir (split 1/3).")
    elif config.forward_date:
        errors.append("forward_date hanya berlaku dengan forward_mode=4 (forward 1/3).")
    if config.optimization != 0:
        errors.append("Optimasi massal tidak diaktifkan; gunakan optimization=0.")

    if not isinstance(config.parameters, dict):
        errors.append("Parameter harus berupa objek JSON.")
    elif len(config.parameters) > MAX_PARAMS:
        errors.append(f"Maksimul {MAX_PARAMS} parameter.")
    else:
        for key, value in config.parameters.items():
            if not isinstance(key, str) or not key or len(key) > MAX_PARAM_KEY:
                errors.append("Nama parameter harus string 1-64 karakter.")
                break
            if any(ord(char) < 32 or ord(char) == 127 for char in key):
                errors.append("Nama parameter mengandung karakter kontrol.")
                break
            if isinstance(value, (dict, list)):
                errors.append(f"Nilai parameter '{key}' tidak boleh objek/array.")
                break
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                if isinstance(value, float) and not math.isfinite(value):
                    errors.append(f"Nilai parameter '{key}' tidak boleh NaN/infinite.")
                    break
            elif isinstance(value, str):
                if len(value) > MAX_PARAM_VALUE or any(ord(char) < 32 or ord(char) == 127 for char in value):
                    errors.append(f"Nilai parameter '{key}' terlalu panjang atau mengandung karakter kontrol.")
                    break
            else:
                errors.append(f"Tipe nilai parameter '{key}' tidak valid.")
                break

    return tuple(errors)


def _dedupe(items: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return tuple(result)


def compute_forward_date(config: BacktestConfig) -> str | None:
    """Hitung tanggal split forward 1/3 (awal periode terakhir) untuk mode 4."""
    if config.forward_mode != 4:
        return None
    try:
        start = date.fromisoformat(config.from_date)
        end = date.fromisoformat(config.to_date)
    except ValueError:
        return None
    if end <= start:
        return None
    span = (end - start).days
    split = start + timedelta(days=max(1, int(span * 2 / 3)))
    if split >= end:
        split = end - timedelta(days=1)
    return split.isoformat()


def effective_config(config: BacktestConfig) -> BacktestConfig:
    """Kembalikan konfigurasi dengan tanggal forward 1/3 yang dihitung."""
    if config.forward_mode != 4:
        return config
    forward_date = config.forward_date or compute_forward_date(config)
    if forward_date is None:
        return config
    return replace(config, forward_date=forward_date)


def _find_ea(eas: Iterable[EAInfo], ea_path: str) -> EAInfo | None:
    target = Path(ea_path).resolve() if ea_path else None
    for ea in eas:
        try:
            path = Path(ea.path).resolve()
        except OSError:
            path = Path(ea.path)
        if target is not None and path == target:
            return ea
        if ea.compiled_path:
            try:
                compiled = Path(ea.compiled_path).resolve()
            except OSError:
                compiled = Path(ea.compiled_path)
            if target is not None and compiled == target:
                return ea
    return None


def validate_parameters(
    manifest: RulesManifest | None,
    parameters: dict[str, Any],
) -> tuple[list[str], dict[str, Any]]:
    """Validasi nama/tipe/range parameter terhadap manifest input EA."""
    if not isinstance(parameters, dict):
        return ["Parameter harus berupa objek JSON."], parameters
    if not manifest or not manifest.inputs:
        if parameters:
            return (
                ["Manifest tidak memuat skema input EA; parameter tidak dapat divalidasi."],
                parameters,
            )
        return [], parameters
    errors: list[str] = []
    effective: dict[str, Any] = {}
    for name, spec in manifest.inputs.items():
        if isinstance(spec, dict):
            default = spec.get("default")
            minimum = spec.get("min")
            maximum = spec.get("max")
            expected_type = str(spec.get("type", "double")).lower()
        else:
            default = spec
            minimum = maximum = None
            expected_type = "double"
        effective[name] = default
    for key, value in parameters.items():
        if key not in manifest.inputs:
            errors.append(f"Input EA tidak dikenal: {key}")
            continue
        spec = manifest.inputs[key]
        if not isinstance(spec, dict):
            spec = {"type": "double", "default": spec}
        expected_type = str(spec.get("type", "double")).lower()
        if expected_type == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                errors.append(f"Input '{key}' harus integer.")
                continue
        elif expected_type == "double":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                errors.append(f"Input '{key}' harus angka.")
                continue
            value = float(value)
        elif expected_type == "bool":
            if not isinstance(value, bool):
                errors.append(f"Input '{key}' harus boolean.")
                continue
        elif expected_type == "string":
            if not isinstance(value, str):
                errors.append(f"Input '{key}' harus string.")
                continue
        else:
            errors.append(f"Tipe input '{key}' tidak dikenal di manifest.")
            continue
        minimum = spec.get("min")
        maximum = spec.get("max")
        if minimum is not None:
            try:
                if float(value) < float(minimum):
                    errors.append(f"Input '{key}' harus >= {minimum}.")
                    continue
            except (TypeError, ValueError):
                pass
        if maximum is not None:
            try:
                if float(value) > float(maximum):
                    errors.append(f"Input '{key}' harus <= {maximum}.")
                    continue
            except (TypeError, ValueError):
                pass
        effective[key] = value
    return errors, effective


def assess_lab(
    *,
    eas: Iterable[EAInfo],
    rules_statuses: Iterable[RulesStatus],
    config: BacktestConfig | None = None,
    config_errors: Iterable[str] = (),
    runner_enabled: bool = False,
) -> LabAssessment:
    ea_list = tuple(eas)
    rules_list = tuple(rules_statuses)
    rules_by_path = {rule.ea_path: rule for rule in rules_list}
    reasons: list[str] = []
    messages: list[str] = []

    if not ea_list:
        reasons.append("NO_EA_FOUND")
        messages.append("Tidak ada EA .ex5/.mq5 yang ditemukan.")

    if not any(ea.scope == "project" for ea in ea_list):
        reasons.append("NO_ATLAS_EA")
        messages.append("Tidak ada EA di folder proyek ATLAS; EA di terminal tidak otomatis dipakai.")

    if config is None:
        messages.append("Formulir konfigurasi belum diisi.")
    else:
        effective = effective_config(config)
        if config_errors:
            reasons.append("INVALID_CONFIG")
            messages.extend(f"Konfigurasi: {error}" for error in config_errors)
        selected = _find_ea(ea_list, effective.ea_path)
        if selected is None:
            reasons.append("EA_NOT_FOUND")
            messages.append("EA terpilih tidak ditemukan.")
        else:
            rule_status = rules_by_path.get(selected.path)
            if rule_status is None or rule_status.manifest is None:
                reasons.append("NO_RULES_MANIFEST")
                if rule_status is not None and rule_status.parse_error:
                    messages.append(f"Manifest aturan tidak valid: {rule_status.parse_error}")
                elif rule_status is not None:
                    messages.append("Manifest aturan tidak lengkap: " + ", ".join(rule_status.missing))
                else:
                    messages.append("Tidak ada manifest aturan untuk EA terpilih.")
            if selected.scope != "project":
                reasons.append("EXTERNAL_EA_REQUIRES_REVIEW")
                messages.append(
                    "EA berada di terminal, bukan proyek ATLAS; penggunaan eksternal memerlukan tinjauan eksplisit."
                )
            if selected.grid_indicators:
                reasons.append("GRID_RECOVERY_EA")
                messages.append(
                    "Indikator grid/recovery/order berulang terdeteksi; jalankan hanya jika aturan dan batas risiko tercantum jelas."
                )
            if selected.has_tester_guard is False:
                reasons.append("NO_TESTER_GUARD")
                messages.append(
                    "Sumber EA tidak memegang guard MQLInfoInteger(MQL_TESTER); EA ini bisa berjalan di chart live."
                )
            if selected.compiled_path is None and Path(selected.path).suffix.lower() != ".ex5":
                reasons.append("EA_NOT_COMPILED")
                messages.append(
                    "EA terpilih belum punya file .ex5 ter kompilasi; kompilasi EA (manual/CLI) dulu sebelum runner Strategy Tester."
                )
            param_errors, _ = validate_parameters(
                rule_status.manifest if rule_status is not None else None,
                effective.parameters,
            )
            if param_errors:
                reasons.append("INVALID_PARAMETERS")
                messages.extend(f"Parameter: {error}" for error in param_errors)

    if not runner_enabled:
        reasons.append("RUNNER_NOT_ENABLED")
        messages.append("Runner backtest belum diaktifkan; tahap ini hanya inspeksi/status.")

    return LabAssessment(
        can_run=not reasons,
        status="READY" if not reasons else "BLOCKED",
        reasons=_dedupe(reasons),
        messages=_dedupe(messages),
        eas=ea_list,
        rules=rules_list,
        config=effective_config(config) if config is not None else None,
        config_errors=tuple(config_errors),
        required_rules=REQUIRED_RULES,
        prerequisites=PREREQUISITES,
        runner_enabled=runner_enabled,
        job_active=False,
    )


def _config_hash(config: BacktestConfig) -> str:
    payload = json.dumps(asdict(config), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def request_run(
    config: BacktestConfig,
    *,
    eas: Iterable[EAInfo],
    rules_statuses: Iterable[RulesStatus],
    runner_enabled: bool = False,
    allowed_symbols: Iterable[str] | None = None,
    allowed_ea_paths: Iterable[str] | None = None,
) -> RunResult:
    effective = effective_config(config)
    errors = validate_backtest_config(
        effective,
        allowed_symbols=allowed_symbols,
        allowed_ea_paths=allowed_ea_paths,
    )
    digest = _config_hash(effective)
    if errors:
        return RunResult(
            ok=False,
            status="INVALID_CONFIG",
            reasons=(),
            messages=(),
            errors=errors,
            config_hash=digest,
        )

    assessment = assess_lab(
        eas=eas,
        rules_statuses=rules_statuses,
        config=effective,
        config_errors=(),
        runner_enabled=runner_enabled,
    )
    if not assessment.can_run:
        return RunResult(
            ok=False,
            status="BLOCKED",
            reasons=assessment.reasons,
            messages=assessment.messages,
            config_hash=digest,
        )
    if not runner_enabled:
        return RunResult(
            ok=False,
            status="RUNNER_NOT_ENABLED",
            reasons=("RUNNER_NOT_ENABLED",),
            messages=("Runner backtest belum diaktifkan; tidak ada proses yang dimulai.",),
            config_hash=digest,
        )
    return RunResult(
        ok=True,
        status="READY",
        reasons=(),
        messages=("Konfigurasi dan EA/aturan siap pemeriksaan; runner belum dimulai. Konfirmasi lalu Mulai.",),
        config_hash=digest,
    )


def cancel_run(job_id: str | None) -> CancelResult:
    if not job_id:
        return CancelResult(False, "NO_JOB_ID", "ID job wajib diisi.")
    return CancelResult(
        False,
        "NO_ACTIVE_JOB",
        "Tidak ada job backtest yang dimulai aplikasi; tidak ada proses yang dihentikan. "
        "Pembatalan di masa depan hanya boleh menargetkan PID yang dimulai aplikasi, bukan proses MT5 lain.",
    )


def _decode_report_bytes(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if b"\x00" in data[:4096]:
        for encoding in ("utf-16-le", "utf-16-be"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("utf-8", errors="ignore")
        except Exception:
            return None


def _report_text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    text = _decode_report_bytes(data)
    if text is None:
        return None
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text


def _parse_number(raw: str | None) -> float | None:
    if raw is None:
        return None
    value = raw.strip().replace("\u2212", "-").replace("\u2013", "-")
    negative = value.startswith("(") and value.endswith(")")
    if negative:
        value = value[1:-1]
    value = re.sub(r"(?i)\b(dollars|usd|idr|eur|gbp)\b", "", value)
    value = value.replace("$", "").replace("€", "").replace("£", "").replace("%", "")
    value = value.replace("\u00a0", " ").replace(",", "").replace(" ", "")
    value = value.replace("—", "-").replace("–", "-")
    if value.lower() in {"", "-", "--", "n/a", "nan", "inf", "infinity", "-∞"}:
        return None
    try:
        number = float(value)
    except ValueError:
        match = re.search(r"[-+]?\d+(?:\.\d+)?", value)
        if not match:
            return None
        try:
            number = float(match.group(0))
        except ValueError:
            return None
    return -number if negative else number


def _metric(text: str, labels: tuple[str, ...]) -> tuple[float | None, bool]:
    pattern = r"(?i)(?:" + "|".join(re.escape(label) for label in labels) + r")\s*(?:[:\-]\s*)?(.{0,120})"
    match = re.search(pattern, text)
    if not match:
        return None, False
    segment = match.group(1) or ""
    number = _parse_number(segment)
    percent = bool(re.search(r"%", segment))
    return number, percent


def parse_report(
    path: str | Path,
    *,
    expected_path: str | Path | None = None,
    started_at: float | None = None,
) -> ReportParseResult:
    report = Path(path)
    if not report.is_file():
        return ReportParseResult(False, "REPORT_NOT_FOUND", {}, "File laporan tidak ditemukan.")
    if expected_path is not None:
        try:
            if report.resolve() != Path(expected_path).resolve():
                return ReportParseResult(
                    False,
                    "REPORT_PATH_MISMATCH",
                    {},
                    "Laporan tidak sesuai path/job yang dimulai; parsing dibatalkan.",
                )
        except OSError:
            return ReportParseResult(False, "REPORT_PATH_MISMATCH", {}, "Path laporan tidak valid.")
    if report.suffix.lower() not in {".htm", ".html"}:
        return ReportParseResult(
            False,
            "NOT_A_REPORT",
            {},
            "Parser hanya menerima laporan HTML (.htm/.html), bukan log/.tst.",
        )
    if started_at is not None:
        try:
            if report.stat().st_mtime < float(started_at) - 2:
                return ReportParseResult(
                    False,
                    "REPORT_STALE",
                    {},
                    "Laporan lebih lama dari mulai job; parsing dibatalkan.",
                )
        except OSError:
            return ReportParseResult(False, "REPORT_STALE", {}, "Timestamp laporan tidak terbaca.")

    text = _report_text(report)
    if text is None:
        return ReportParseResult(False, "REPORT_UNREADABLE", {}, "Isi laporan tidak dapat dibaca.")
    if not re.search(r"(?i)(net profit|total trades|profit factor|balance|equity)", text):
        return ReportParseResult(
            False,
            "PARSER_UNCERTAIN",
            {},
            "Format laporan MT5 tidak dikenali; tidak ada metrik yang dibaca atau ditebak.",
        )

    net_profit, _ = _metric(text, ("net profit", "laba bersih"))
    gross_profit, _ = _metric(text, ("gross profit", "laba kotor"))
    gross_loss, _ = _metric(text, ("gross loss", "rugi kotor"))
    transactions, _ = _metric(text, ("total trades", "transactions", "total transaction"))
    profit_factor, _ = _metric(text, ("profit factor", "faktor profit"))
    expected_payoff, _ = _metric(text, ("expected payoff", "payoff expected"))
    recovery_factor, _ = _metric(text, ("recovery factor", "faktor pemulihan"))
    sharpe, _ = _metric(text, ("sharpe ratio", "sharpe"))
    max_dd, max_dd_percent = _metric(text, ("maximum drawdown", "maximal drawdown", "max drawdown"))

    forward_metrics: dict[str, Any] = {}
    forward_match = re.search(r"(?i)\bforward\b(.{0,4000})", text)
    if forward_match:
        forward_net, _ = _metric(forward_match.group(1), ("net profit", "laba bersih"))
        forward_trades, _ = _metric(forward_match.group(1), ("total trades", "transactions"))
        if forward_net is not None:
            forward_metrics["forward_net_profit"] = forward_net
        if forward_trades is not None:
            forward_metrics["forward_transactions"] = int(round(forward_trades))

    metrics: dict[str, Any] = {
        "net_profit": net_profit,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "transactions": int(round(transactions)) if transactions is not None else None,
        "profit_factor": profit_factor,
        "expected_payoff": expected_payoff,
        "recovery_factor": recovery_factor,
        "sharpe_ratio": sharpe,
        "max_drawdown": max_dd,
        "max_drawdown_percent": max_dd_percent,
        "final_balance": None,
        "final_equity": None,
        "curve_available": False,
        "forward_available": bool(forward_metrics),
        **forward_metrics,
    }
    # Nilai akhir bila laporan memuat baris balance/equity akhir.
    final_balance, _ = _metric(text, ("balance", "final balance"))
    final_equity, _ = _metric(text, ("equity", "final equity"))
    metrics["final_balance"] = final_balance
    metrics["final_equity"] = final_equity
    # Kurva hanya diklai bila ada data deret yang jelas; laporan MT5 umumnya
    # memuat grafik gambar, bukan data deret yang dapat diparse.
    metrics["curve_available"] = bool(re.search(r"(?i)equity\s+curve|balance\s+curve", text))

    missing = [
        label
        for label, value in (
            ("net profit", net_profit),
            ("transactions", metrics["transactions"]),
            ("profit factor", profit_factor),
            ("maximum drawdown", max_dd),
        )
        if value is None
    ]
    if missing:
        status = "PARSED_PARTIAL"
        message = "Laporan terbaca, tetapi metrik berikut tidak ada/dapat diparse: " + ", ".join(missing) + ". Nilai yang tidak ditemukan ditampilkan sebagai —."
        ok = True
    else:
        status = "PARSED"
        message = "Laporan MT5 terbaca; metrik yang tersedia diparsing dari laporan job ini."
        ok = True
    return ReportParseResult(ok, status, metrics, message)


def mt5_inspection() -> dict[str, Any]:
    exists = MT5_EXECUTABLE.exists()
    return {
        "executable": str(MT5_EXECUTABLE),
        "exists": exists,
        "version": MT5_VERSION if exists else None,
        "company": "MetaQuotes Ltd.",
        "strategy_tester": "Fitur terminal; tidak dijalankan otomatis oleh aplikasi.",
        "note": "Inspeksi read-only; terminal, akun, dan konfigurasi tidak diubah.",
    }