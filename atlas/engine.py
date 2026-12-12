"""Orkestrasi siklus pemantauan untuk ATLAS AI V1.

Siklus: akun/demo -> ekuitas -> simbol & harga -> risiko posisi terbuka ->
rugi harian -> gate batas risiko -> analisis per simbol/timeframe -> SQLite.
Tidak ada penulisan order di jalur ini.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .analysis import analyze
from .config import Settings
from .mt5_client import (
    BackendUnavailable,
    Candle,
    DemoViolation,
    MockMt5Client,
    Mt5ReadOnlyClient,
    SymbolSpec,
)
from .risk import (
    OpenRiskResult,
    RiskResult,
    calculate_position_size,
    compute_open_risk,
    evaluate_gate,
    risk_pct_for_tier,
)
from . import storage


@dataclass
class CycleResult:
    ts: int
    account: Any | None = None
    gate: Any | None = None
    open_risk: OpenRiskResult | None = None
    analyses_ok: int = 0
    analyses_skipped: int = 0
    errors: tuple[str, ...] = field(default_factory=tuple)


class Engine:
    def __init__(self, client: Mt5ReadOnlyClient | MockMt5Client, settings: Settings, db_path) -> None:
        self.client = client
        self.settings = settings
        self.db_path = db_path

    def cycle(self) -> CycleResult:
        self.client.ensure_connected()
        ts = self.client.now_ts()
        errors: list[str] = []
        analyses_ok = 0
        analyses_skipped = 0
        account = None
        gate = None
        open_risk: OpenRiskResult | None = None

        with storage.connect(self.db_path) as conn:
            account = self.client.account()
            storage.save_equity(conn, ts, account.balance, account.equity, account.currency)
            storage.prune_equity(conn, keep=10000)

            day_start = ts - (ts % 86400)  # hari UTC
            stored_day = storage.meta_get(conn, "day_start_day")
            if stored_day != str(day_start):
                storage.meta_set(conn, "day_start_day", str(day_start))
                storage.meta_set(conn, "day_start_balance", repr(float(account.balance)))
            day_start_balance = float(storage.meta_get(conn, "day_start_balance") or account.balance)

            peak = storage.equity_peak(conn)
            if peak is None or peak < account.equity:
                peak = float(account.equity)

            requested_symbols = list(self.settings.symbols)
            resolved = {symbol: self.client.resolve_symbol(symbol) for symbol in requested_symbols}
            positions = self.client.positions()
            keys: list[str] = []
            for symbol in requested_symbols:
                actual = resolved[symbol]
                if actual not in keys:
                    keys.append(actual)
            for position in positions:
                if position.symbol not in keys:
                    keys.append(position.symbol)

            specs = {key: self.client.symbol_spec(key) for key in keys}
            prices: dict[str, float] = {}
            for key, spec in specs.items():
                if spec.bid is not None and spec.ask is not None:
                    prices[key] = (spec.bid + spec.ask) / 2.0
                elif spec.bid is not None:
                    prices[key] = float(spec.bid)
                elif spec.ask is not None:
                    prices[key] = float(spec.ask)
                if not spec.available:
                    storage.record_audit(
                        conn,
                        "symbol_unavailable",
                        {"requested": key, "reason": spec.reason or "Simbol tidak tersedia."},
                        symbol=key,
                        timeframe=None,
                        ts=ts,
                    )

            open_risk = compute_open_risk(positions, specs, prices)
            deals = self.client.realized_between(day_start, ts)
            realized_today = sum(deal.net_profit for deal in deals)

            gate = evaluate_gate(
                equity=float(account.equity),
                open_risk_total=open_risk.total_amount,
                open_risk_complete=open_risk.complete,
                realized_today=realized_today,
                day_start_balance=day_start_balance,
                peak_equity=peak,
                current_equity=float(account.equity),
                risk=self.settings.risk,
            )

            if gate.status == "BLOCKED":
                storage.record_audit(
                    conn,
                    "gate_blocked",
                    {
                        "reasons": list(gate.reasons),
                        "open_risk_pct": gate.open_risk_pct,
                        "daily_loss_pct": gate.daily_loss_pct,
                        "drawdown_pct": gate.drawdown_pct,
                        "simulation_mode": self.settings.mock_mode,
                    },
                    ts=ts,
                )
                return CycleResult(
                    ts=ts,
                    account=account,
                    gate=gate,
                    open_risk=open_risk,
                    analyses_ok=0,
                    analyses_skipped=0,
                    errors=tuple(gate.reasons),
                )

            for symbol in requested_symbols:
                actual = resolved[symbol]
                spec = specs.get(actual)
                if spec is None or not spec.available:
                    analyses_skipped += 1
                    continue
                for timeframe in self.settings.timeframes:
                    try:
                        candles = self.client.candles(actual, timeframe, self.settings.analysis_bars)
                    except Exception as exc:
                        analyses_skipped += 1
                        message = f"{symbol} ({actual}) {timeframe}: {exc}"
                        errors.append(message)
                        storage.record_audit(
                            conn,
                            "data_unavailable",
                            {"error": str(exc)},
                            symbol=actual,
                            timeframe=timeframe,
                            ts=ts,
                        )
                        continue

                    storage.insert_candles(conn, actual, timeframe, candles)
                    result = analyze(actual, timeframe, candles, self.settings.risk, ts)
                    risk_pct = risk_pct_for_tier(result.tier, self.settings.risk)

                    if result.status != "OK" or result.atr is None:
                        risk = RiskResult(
                            "NOT_COMPUTABLE",
                            ("Indikator tidak lengkap; ukuran lot tidak dihitung.",),
                            entry=prices.get(actual),
                        )
                    else:
                        entry = prices.get(actual)
                        if entry is None:
                            risk = RiskResult(
                                "NOT_COMPUTABLE",
                                ("Harga terkini tidak tersedia; ukuran lot tidak dihitung.",),
                            )
                        else:
                            stop = entry - self.settings.risk.atr_multiplier * float(result.atr)
                            risk = calculate_position_size(
                                spec=spec,
                                entry=entry,
                                stop=stop,
                                equity=float(account.equity),
                                risk_pct=risk_pct,
                            )

                    storage.save_analysis(conn, result, risk, open_risk, simulation=self.settings.mock_mode)
                    analyses_ok += 1

            storage.record_audit(
                conn,
                "cycle",
                {
                    "simulation_mode": self.settings.mock_mode,
                    "symbols": resolved,
                    "account": {
                        "server": account.server,
                        "trade_mode": account.trade_mode,
                        "is_demo": account.is_demo,
                        "is_simulation": account.is_simulation,
                        "balance": account.balance,
                        "equity": account.equity,
                        "currency": account.currency,
                    },
                    "gate": gate.to_dict(),
                    "open_risk_complete": open_risk.complete,
                    "open_risk_total": open_risk.total_amount,
                    "analyses_ok": analyses_ok,
                    "analyses_skipped": analyses_skipped,
                    "errors": list(errors),
                },
                ts=ts,
            )

        return CycleResult(
            ts=ts,
            account=account,
            gate=gate,
            open_risk=open_risk,
            analyses_ok=analyses_ok,
            analyses_skipped=analyses_skipped,
            errors=tuple(errors),
        )