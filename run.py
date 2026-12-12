"""Entry point CLI ATLAS AI V1.

Contoh:
    .venv\\Scripts\\python.exe run.py serve
    .venv\\Scripts\\python.exe run.py serve --auto-start
    .venv\\Scripts\\python.exe run.py monitor --backend mock
    .venv\\Scripts\\python.exe run.py analyze --symbol EURUSD --timeframe H1
    .venv\\Scripts\\python.exe run.py demo-check
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import replace
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Sequence

from atlas import __version__
from atlas.analysis import analyze
from atlas.config import ConfigError, Settings, load_settings
from atlas.dashboard import serve as serve_dashboard
from atlas.engine import Engine
from atlas.mt5_client import (
    BackendUnavailable,
    DemoViolation,
    MockMt5Client,
    Mt5ReadOnlyClient,
)
from atlas.monitor import Monitor
from atlas.risk import RiskResult, calculate_position_size
from atlas import storage

log = logging.getLogger("atlas.cli")


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    file_handler = RotatingFileHandler(log_dir / "atlas.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(stream)
    root.addHandler(file_handler)


def build_client(settings: Settings):
    if settings.mock_mode:
        return MockMt5Client(settings.symbols)
    return Mt5ReadOnlyClient(settings.symbols, settings.mt5_path, settings.mt5_timeout_ms)


def print_banner(settings: Settings) -> None:
    mode = "MODE SIMULASI DATA (sintetis - BUKAN data live)" if settings.mock_mode else "MODE LIVE MT5 (read-only, wajib demo)"
    print("=" * 78)
    print("ATLAS AI V1 - analisis read-only untuk MetaTrader 5")
    print(f"Mode: {mode}")
    print(f"Simbol: {', '.join(settings.symbols)}")
    print(f"Timeframe: {', '.join(settings.timeframes)}")
    print(
        "Batas risiko: "
        f"{settings.risk.risk_normal_pct}% normal / {settings.risk.risk_selected_pct}% pilihan, "
        f"total terbuka {settings.risk.total_open_risk_pct}%, "
        f"rugi harian {settings.risk.daily_loss_limit_pct}%, drawdown {settings.risk.drawdown_limit_pct}%."
    )
    print("Tidak ada pengiriman order, tidak ada trading otomatis.")
    print("=" * 78)


def _entry_price(spec) -> float | None:
    if spec.bid is not None and spec.ask is not None:
        return (float(spec.bid) + float(spec.ask)) / 2.0
    if spec.bid is not None:
        return float(spec.bid)
    if spec.ask is not None:
        return float(spec.ask)
    return None


def run_analysis(settings: Settings, client, symbol: str, timeframe: str, equity: float, save: bool = True) -> None:
    actual = client.resolve_symbol(symbol)
    candles = client.candles(actual, timeframe, settings.analysis_bars)
    result = analyze(actual, timeframe, candles, settings.risk)
    risk_pct = 0.75 if result.tier == "PILIHAN" else settings.risk.risk_normal_pct
    spec = client.symbol_spec(actual)
    entry = _entry_price(spec)
    label = f"{symbol} -> {actual}" if actual != symbol else symbol
    if result.status == "OK" and result.atr is not None and entry is not None:
        stop = entry - settings.risk.atr_multiplier * float(result.atr)
        risk = calculate_position_size(
            spec=spec, entry=entry, stop=stop, equity=equity, risk_pct=risk_pct
        )
    else:
        risk = RiskResult("NOT_COMPUTABLE", ("Indikator atau harga tidak lengkap; lot tidak dihitung.",), entry=entry)

    print(f"\n{label} {timeframe} - {result.status}")
    print(f"  Skor: {result.score if result.score is None else f'{result.score:+.2f}'} | Confidence: {result.confidence or '—'} | Kategori: {result.tier or '—'}")
    print(f"  Volatilitas: {result.volatility_regime or '—'} | ATR: {result.atr if result.atr is None else f'{result.atr:.8f}'}")
    for reason in result.reasons:
        print(f"  - {reason}")
    print(
        "  Risiko simulasi: "
        f"lots={risk.lots if risk.lots is None else f'{risk.lots:.2f}'} | "
        f"status={risk.status} | risiko={risk.actual_risk if risk.actual_risk is None else f'{risk.actual_risk:.2f}'} "
        f"| {risk.risk_pct if risk.risk_pct is None else f'{risk.risk_pct:.2f}%'}"
    )
    for reason in risk.reasons:
        print(f"    * {reason}")
    if save:
        with storage.connect(settings.db_path) as conn:
            storage.save_analysis(conn, result, risk)


def cmd_serve(args, settings: Settings) -> int:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    storage.init_db(settings.db_path)
    client = build_client(settings)
    engine = Engine(client, settings, settings.db_path)
    monitor = Monitor(engine, settings)
    if args.auto_start:
        monitor.start_loop()
    else:
        print("Monitor belum mulai. Tekan 'Mulai' di dashboard, atau jalankan dengan --auto-start.")
    print(f"Dashboard: http://{settings.dashboard_host}:{settings.dashboard_port}")
    print("Ctrl+C untuk mengakhiri.")
    try:
        serve_dashboard(settings, monitor)
    except KeyboardInterrupt:
        print("\nMenghentikan...")
    finally:
        monitor.stop_loop()
        client.shutdown()
    return 0


def cmd_monitor(args, settings: Settings) -> int:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    storage.init_db(settings.db_path)
    client = build_client(settings)
    engine = Engine(client, settings, settings.db_path)
    monitor = Monitor(engine, settings)
    monitor.start_loop()
    print("Pemantauan berjalan (console). Ctrl+C untuk menghentikan.")
    try:
        while True:
            import time

            time.sleep(1)
    except KeyboardInterrupt:
        print("\nMenghentikan...")
    finally:
        monitor.stop_loop()
        client.shutdown()
    return 0


def cmd_analyze(args, settings: Settings) -> int:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    storage.init_db(settings.db_path)
    client = build_client(settings)
    try:
        client.connect()
    except BackendUnavailable as exc:
        print(f"Terminal tidak dapat diakses: {exc}", file=sys.stderr)
        return 1
    try:
        account = client.account()
        print(f"Akun: {account.server} | {account.trade_mode} | balance={account.balance:.2f} {account.currency} | equity={account.equity:.2f}")
        if not account.is_demo:
            print("TINDAHKAN STOP: akun bukan demo.", file=sys.stderr)
            return 3
        symbols = [args.symbol] if args.symbol else list(settings.symbols)
        timeframes = [args.timeframe] if args.timeframe else list(settings.timeframes)
        for symbol in symbols:
            for timeframe in timeframes:
                try:
                    run_analysis(settings, client, symbol, timeframe, float(account.equity), save=True)
                except Exception as exc:
                    print(f"\n{symbol} {timeframe}: GAGAL - {exc}", file=sys.stderr)
        return 0
    finally:
        client.shutdown()


def cmd_demo_check(args, settings: Settings) -> int:
    client = build_client(settings)
    try:
        client.connect()
        account = client.account()
        print(f"Server: {account.server}")
        print(f"Mode akun: {account.trade_mode}")
        print(f"Demo: {'ya' if account.is_demo else 'TIDAK'}")
        print(f"Simulation: {'ya' if account.is_simulation else 'tidak'}")
        print(f"Balance: {account.balance:.2f} {account.currency}")
        print(f"Equity: {account.equity:.2f} {account.currency}")
        print("Kredensial tidak diminta atau disimpan.")
        return 0
    except DemoViolation as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 3
    except BackendUnavailable as exc:
        print(f"Terminal/akun tidak dapat diakses: {exc}", file=sys.stderr)
        return 1
    finally:
        client.shutdown()


def cmd_status(args, settings: Settings) -> int:
    print(f"ATLAS AI V1 {__version__} - status konfigurasi")
    print(f"Backend: {'mock (simulasi)' if settings.mock_mode else 'mt5 (read-only, wajib demo)'}")
    print(f"Simbol: {', '.join(settings.symbols)}")
    print(f"Timeframe: {', '.join(settings.timeframes)}")
    print(f"Refresh: {settings.refresh_seconds}s | Analysis bars: {settings.analysis_bars}")
    print(
        "Batas: "
        f"{settings.risk.risk_normal_pct}%/{settings.risk.risk_selected_pct}% | "
        f"total {settings.risk.total_open_risk_pct}% | harian {settings.risk.daily_loss_limit_pct}% | "
        f"drawdown {settings.risk.drawdown_limit_pct}%"
    )
    print(f"DB: {settings.db_path}")
    print(f"Log: {settings.log_dir / 'atlas.log'}")
    try:
        with storage.connect(settings.db_path) as conn:
            analyses = storage.recent_analyses(conn, 5)
            commands = storage.recent_commands(conn, 5)
        print(f"Analisis tersimpan: tampilkan 5 terbaru di bawah; perintah: {len(commands)}")
        for item in analyses:
            print(
                f"  {item.get('time')} | {item.get('symbol')} {item.get('timeframe')} | "
                f"skor={item.get('score')} | lots={(item.get('risk') or {}).get('lots')} | "
                f"status={(item.get('risk') or {}).get('status')}"
            )
    except Exception as exc:  # noqa: BLE001
        print(f"DB belum dapat dibaca (belum diinisialisasi?): {exc}")
    return 0


def cmd_init_db(args, settings: Settings) -> int:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    path = storage.init_db(settings.db_path)
    print(f"Schema SQLite dibuat: {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run.py", description="ATLAS AI V1 - analisis read-only MT5")
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--backend", choices=["mt5", "mock"], help="Timpa backend (default dari config).")

    sub.add_parser("serve", help="Jalankan pemantauan + dashboard lokal (default STOPPED).", parents=[common])
    serve_parser = sub.choices["serve"]
    serve_parser.add_argument("--auto-start", action="store_true", help="Mulai pemantauan otomatis.")

    sub.add_parser("monitor", help="Jalankan pemantauan di console (tanpa dashboard).", parents=[common])
    sub.add_parser("init-db", help="Buat schema SQLite.", parents=[common])
    sub.add_parser("demo-check", help="Periksa terminal/akun dan status demo (tanpa login).", parents=[common])
    sub.add_parser("status", help="Tampilkan konfigurasi dan ringkasan data tersimpan.", parents=[common])

    analyze_parser = sub.add_parser("analyze", help="Analisis sekali pakai dan simpan ke SQLite.", parents=[common])
    analyze_parser.add_argument("--symbol")
    analyze_parser.add_argument("--timeframe")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Konfigurasi tidak valid: {exc}", file=sys.stderr)
        return 2
    if getattr(args, "backend", None):
        settings = replace(settings, backend=args.backend)

    setup_logging(settings.log_dir)
    print_banner(settings)
    if settings.mock_mode:
        print("PERINGATAN: mode mock memakai data sintetis. Jangan menyebut hasil ini sebagai data live.\n")

    if args.command == "serve":
        return cmd_serve(args, settings)
    if args.command == "monitor":
        return cmd_monitor(args, settings)
    if args.command == "analyze":
        return cmd_analyze(args, settings)
    if args.command == "demo-check":
        return cmd_demo_check(args, settings)
    if args.command == "status":
        return cmd_status(args, settings)
    if args.command == "init-db":
        return cmd_init_db(args, settings)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())