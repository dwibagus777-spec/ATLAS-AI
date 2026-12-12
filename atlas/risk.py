"""Perhitungan risiko simulasi dan gate batas risiko untuk ATLAS AI V1.

Semua hasil di sini adalah PERKIRAAN untuk perencanaan. V1 tidak mengirim
order dan tidak mengeksekusi posisi. Jika salah satu input wajib tidak ada
atau meragukan, hasil ditandai "tidak dapat dihitung" — tidak ada tebakan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

from .config import RiskLimits
from .mt5_client import Position, SymbolSpec


def _finite(value: float | None) -> bool:
    return value is not None and math.isfinite(float(value))


def round_down_to_step(value: float, step: float) -> float | None:
    """Pembulatan ke bawah agar batas risiko tidak terlampaui."""
    if not _finite(value) or not _finite(step) or step <= 0:
        return None
    ratio = float(value) / float(step)
    nearest = round(ratio)
    if abs(ratio - nearest) < 1e-9:
        ratio = float(nearest)
    steps = math.floor(ratio)
    return round(steps * step, 10)


def risk_pct_for_tier(tier: str | None, risk: RiskLimits) -> float:
    if tier == "PILIHAN":
        return risk.risk_selected_pct
    return risk.risk_normal_pct


@dataclass(frozen=True)
class RiskResult:
    status: str  # OK | BELOW_MIN_LOT | ABOVE_MAX_LOT | STOP_TOO_CLOSE | NOT_COMPUTABLE | INSUFFICIENT_DATA
    reasons: tuple[str, ...]
    entry: float | None = None
    stop: float | None = None
    stop_distance: float | None = None
    equity: float | None = None
    risk_pct: float | None = None
    risk_amount: float | None = None
    loss_per_lot: float | None = None
    raw_lots: float | None = None
    lots: float | None = None
    actual_risk: float | None = None
    actual_risk_pct: float | None = None
    value_per_point: float | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reasons": list(self.reasons),
            "entry": self.entry,
            "stop": self.stop,
            "stop_distance": self.stop_distance,
            "equity": self.equity,
            "risk_pct": self.risk_pct,
            "risk_amount": self.risk_amount,
            "loss_per_lot": self.loss_per_lot,
            "raw_lots": self.raw_lots,
            "lots": self.lots,
            "actual_risk": self.actual_risk,
            "actual_risk_pct": self.actual_risk_pct,
            "value_per_point": self.value_per_point,
        }


def calculate_position_size(
    *,
    spec: SymbolSpec,
    entry: float,
    stop: float,
    equity: float,
    risk_pct: float,
) -> RiskResult:
    """Hitung lot berdasarkan risiko tetap, pembulatan ke bawah.

    Tidak melakukan bulat ke atas: menaikkan lot agar memenuhi minimum akan
    melampaui batas risiko, sehingga itu dilaporkan sebagai BELOW_MIN_LOT.
    """
    reasons: list[str] = []

    if not _finite(equity) or float(equity) <= 0:
        return RiskResult("INSUFFICIENT_DATA", ("Ekuitas tidak valid atau nol; risiko tidak dapat dihitung.",))
    if not _finite(risk_pct) or not (0 < float(risk_pct) <= 5.0):
        return RiskResult("INSUFFICIENT_DATA", ("Persentase risiko tidak valid (harus 0..5%).",))
    if not _finite(entry) or float(entry) <= 0:
        return RiskResult("INSUFFICIENT_DATA", ("Harga entry tidak valid.",))
    if not _finite(stop) or float(stop) <= 0:
        return RiskResult("INSUFFICIENT_DATA", ("Harga stop tidak valid.",))
    if math.isclose(float(entry), float(stop), rel_tol=0.0, abs_tol=1e-12):
        return RiskResult("INSUFFICIENT_DATA", ("Stop sama dengan entry; jarak stop nol.",))

    stop_distance = abs(float(entry) - float(stop))
    if stop_distance <= 0:
        return RiskResult("INSUFFICIENT_DATA", ("Jarak stop nol.",))

    if not spec.available:
        return RiskResult("NOT_COMPUTABLE", tuple(reasons + [spec.reason or "Simbol tidak tersedia."]), entry=float(entry), stop=float(stop), stop_distance=stop_distance, equity=float(equity), risk_pct=float(risk_pct))

    missing = spec.missing_fields
    if missing:
        return RiskResult(
            "NOT_COMPUTABLE",
            tuple(reasons + [f"Data simbol tidak lengkap/meragukan: {', '.join(missing)}."]),
            entry=float(entry),
            stop=float(stop),
            stop_distance=stop_distance,
            equity=float(equity),
            risk_pct=float(risk_pct),
        )

    min_stop_distance = spec.stops_level_points * spec.point
    if stop_distance < min_stop_distance:
        return RiskResult(
            "STOP_TOO_CLOSE",
            (
                f"Jarak stop {stop_distance:.10f} lebih dekat dari minimum broker "
                f"{min_stop_distance:.10f} ({spec.stops_level_points:.0f} poin).",
                "Tidak menghitung lot agar tidak memakai asumsi ulang tentang stop.",
            ),
            entry=float(entry),
            stop=float(stop),
            stop_distance=stop_distance,
            equity=float(equity),
            risk_pct=float(risk_pct),
        )

    value_per_point = spec.tick_value * spec.point / spec.tick_size
    loss_per_lot = stop_distance / spec.point * value_per_point
    if not _finite(loss_per_lot) or loss_per_lot <= 0:
        return RiskResult(
            "NOT_COMPUTABLE",
            ("Nilai per titik atau jarak stop tidak menghasilkan kerugian lot yang valid.",),
            entry=float(entry),
            stop=float(stop),
            stop_distance=stop_distance,
            equity=float(equity),
            risk_pct=float(risk_pct),
            value_per_point=value_per_point if _finite(value_per_point) else None,
        )

    risk_amount = float(equity) * float(risk_pct) / 100.0
    raw_lots = risk_amount / loss_per_lot
    lots = round_down_to_step(raw_lots, spec.volume_step)

    if lots is None or lots < spec.volume_min:
        return RiskResult(
            "BELOW_MIN_LOT",
            (
                f"Hitungan {raw_lots:.8f} lot lebih kecil dari lot minimum {spec.volume_min:g}. "
                "Tidak dibulatkan ke atas karena akan melebihi batas risiko.",
                "Saran: kecilkan risiko/stop, atau jangan memperlakukan ini sebagai posisi yang dapat dijalankan.",
            ),
            entry=float(entry),
            stop=float(stop),
            stop_distance=stop_distance,
            equity=float(equity),
            risk_pct=float(risk_pct),
            risk_amount=risk_amount,
            loss_per_lot=loss_per_lot,
            raw_lots=raw_lots,
            value_per_point=value_per_point,
        )

    capped = False
    if lots > spec.volume_max:
        capped_lots = round_down_to_step(spec.volume_max, spec.volume_step)
        if capped_lots is None or capped_lots < spec.volume_min:
            return RiskResult(
                "NOT_COMPUTABLE",
                ("Volume maksimum simbol tidak valid untuk langkah volume.",),
                entry=float(entry),
                stop=float(stop),
                stop_distance=stop_distance,
                equity=float(equity),
                risk_pct=float(risk_pct),
                risk_amount=risk_amount,
                loss_per_lot=loss_per_lot,
                raw_lots=raw_lots,
                value_per_point=value_per_point,
            )
        lots = capped_lots
        capped = True

    actual_risk = lots * loss_per_lot
    if actual_risk > risk_amount * 1.0001:
        return RiskResult(
            "NOT_COMPUTABLE",
            ("Pembulatan lot menghasilkan risiko melebihi anggaran; dihentikan agar tidak menebak.",),
            entry=float(entry),
            stop=float(stop),
            stop_distance=stop_distance,
            equity=float(equity),
            risk_pct=float(risk_pct),
            risk_amount=risk_amount,
            loss_per_lot=loss_per_lot,
            raw_lots=raw_lots,
            value_per_point=value_per_point,
        )

    status = "ABOVE_MAX_LOT" if capped else "OK"
    if capped:
        reasons.append(f"Lot dibatasi pada volume maksimum simbol {spec.volume_max:g}; risiko lebih kecil dari anggaran.")
    reasons.append(f"Risiko riil {actual_risk:.2f} {'' if True else ''}({actual_risk / float(equity) * 100:.3f}% dari ekuitas).")

    return RiskResult(
        status=status,
        reasons=tuple(reasons),
        entry=float(entry),
        stop=float(stop),
        stop_distance=stop_distance,
        equity=float(equity),
        risk_pct=float(risk_pct),
        risk_amount=risk_amount,
        loss_per_lot=loss_per_lot,
        raw_lots=raw_lots,
        lots=lots,
        actual_risk=actual_risk,
        actual_risk_pct=actual_risk / float(equity) * 100.0,
        value_per_point=value_per_point,
    )


@dataclass(frozen=True)
class OpenRiskItem:
    symbol: str
    side: str
    volume: float
    price_open: float
    stop: float | None
    risk_amount: float | None
    note: str


@dataclass(frozen=True)
class OpenRiskResult:
    total_amount: float | None
    complete: bool
    items: tuple[OpenRiskItem, ...]
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "total_amount": self.total_amount,
            "complete": self.complete,
            "items": [item.__dict__ for item in self.items],
            "reasons": list(self.reasons),
        }


def compute_open_risk(
    positions: Sequence[Position],
    specs: dict[str, SymbolSpec],
    prices: dict[str, float],
) -> OpenRiskResult:
    """Total risiko jika stop posisi terbuka mengenai (untuk gate 1.5%)."""
    items: list[OpenRiskItem] = []
    reasons: list[str] = []
    total = 0.0
    complete = True

    for position in positions:
        spec = specs.get(position.symbol)
        price = prices.get(position.symbol)
        if spec is None or not spec.available:
            complete = False
            items.append(OpenRiskItem(position.symbol, position.side, position.volume, position.price_open, position.sl, None, "Simbol atau data simbol tidak tersedia."))
            continue
        if position.sl is None:
            complete = False
            reasons.append(f"{position.symbol}: stop loss tidak ada; risiko tidak dapat dihitung.")
            items.append(OpenRiskItem(position.symbol, position.side, position.volume, position.price_open, None, None, "Stop loss tidak ada; risiko tidak dapat dihitung."))
            continue
        if price is None or not math.isfinite(price) or price <= 0:
            complete = False
            items.append(OpenRiskItem(position.symbol, position.side, position.volume, position.price_open, position.sl, None, "Harga terkini tidak tersedia."))
            continue
        if position.side == "BUY":
            if position.sl >= position.price_open:
                complete = False
                items.append(OpenRiskItem(position.symbol, position.side, position.volume, position.price_open, position.sl, None, "Stop BUY berada di atas harga entry (data meragukan)."))
                continue
            distance = position.price_open - position.sl
        else:
            if position.sl <= position.price_open:
                complete = False
                items.append(OpenRiskItem(position.symbol, position.side, position.volume, position.price_open, position.sl, None, "Stop SELL berada di bawah harga entry (data meragukan)."))
                continue
            distance = position.sl - position.price_open

        if not spec.calc_ready or distance <= 0:
            complete = False
            items.append(OpenRiskItem(position.symbol, position.side, position.volume, position.price_open, position.sl, None, "Data simbol tidak lengkap untuk menghitung risiko."))
            continue

        value_per_point = spec.tick_value * spec.point / spec.tick_size
        risk = distance / spec.point * value_per_point * position.volume
        if not math.isfinite(risk) or risk < 0:
            complete = False
            items.append(OpenRiskItem(position.symbol, position.side, position.volume, position.price_open, position.sl, None, "Perhitungan risiko tidak valid."))
            continue
        total += risk
        items.append(
            OpenRiskItem(
                symbol=position.symbol,
                side=position.side,
                volume=position.volume,
                price_open=position.price_open,
                stop=position.sl,
                risk_amount=risk,
                note="Risiko jika stop mengenai.",
            )
        )

    if not complete:
        reasons.append("Ada posisi/posisi dengan data tidak lengkap; total risiko terbuka tidak dapat dipastikan.")
    return OpenRiskResult(total_amount=total if complete else None, complete=complete, items=tuple(items), reasons=tuple(reasons))


@dataclass(frozen=True)
class GateResult:
    status: str  # OK | WARNING | BLOCKED | UNKNOWN
    reasons: tuple[str, ...]
    open_risk_pct: float | None = None
    daily_loss_pct: float | None = None
    drawdown_pct: float | None = None
    limits: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reasons": list(self.reasons),
            "open_risk_pct": self.open_risk_pct,
            "daily_loss_pct": self.daily_loss_pct,
            "drawdown_pct": self.drawdown_pct,
            "limits": self.limits,
        }


def evaluate_gate(
    *,
    equity: float,
    open_risk_total: float | None,
    open_risk_complete: bool,
    realized_today: float,
    day_start_balance: float | None,
    peak_equity: float | None,
    current_equity: float,
    risk: RiskLimits,
) -> GateResult:
    """Gate batas risiko; gagal tertutup (UNKNOWN) bila data tidak lengkap."""
    limits = {
        "total_open_risk_pct": risk.total_open_risk_pct,
        "daily_loss_limit_pct": risk.daily_loss_limit_pct,
        "drawdown_limit_pct": risk.drawdown_limit_pct,
    }
    reasons: list[str] = []

    if not math.isfinite(equity) or equity <= 0:
        return GateResult("UNKNOWN", ("Ekuitas tidak valid; gate tidak dapat dievaluasi.",), None, None, None, limits)

    open_risk_pct = (open_risk_total / equity * 100.0) if (open_risk_complete and open_risk_total is not None) else None
    if not open_risk_complete:
        reasons.append("Risiko terbuka tidak lengkap; total tidak dapat dipastikan.")

    daily_loss_pct: float | None = None
    if day_start_balance is not None and math.isfinite(day_start_balance) and day_start_balance > 0:
        daily_loss_pct = max(0.0, -float(realized_today)) / day_start_balance * 100.0
    else:
        reasons.append("Saldo awal hari tidak diketahui; rugi harian tidak dapat dihitung.")

    drawdown_pct: float | None = None
    if peak_equity is not None and math.isfinite(peak_equity) and peak_equity > 0:
        drawdown_pct = max(0.0, (peak_equity - current_equity) / peak_equity * 100.0)
    else:
        reasons.append("Puncak ekuitas tidak tersedia; drawdown tidak dapat dihitung.")

    if None in (open_risk_pct, daily_loss_pct, drawdown_pct):
        return GateResult("UNKNOWN", tuple(reasons) or ("Data gate tidak lengkap; status tidak diketahui.",), open_risk_pct, daily_loss_pct, drawdown_pct, limits)

    if open_risk_pct > risk.total_open_risk_pct:
        reasons.append(f"Risiko terbuka {open_risk_pct:.3f}% > batas {risk.total_open_risk_pct:.3f}%.")
    if daily_loss_pct >= risk.daily_loss_limit_pct:
        reasons.append(f"Rugi harian {daily_loss_pct:.3f}% >= batas {risk.daily_loss_limit_pct:.3f}%.")
    if drawdown_pct >= risk.drawdown_limit_pct:
        reasons.append(f"Drawdown {drawdown_pct:.3f}% >= batas {risk.drawdown_limit_pct:.3f}%.")

    if reasons:
        return GateResult("BLOCKED", tuple(reasons), open_risk_pct, daily_loss_pct, drawdown_pct, limits)

    warning_thresholds = (
        open_risk_pct > risk.total_open_risk_pct * 0.5,
        daily_loss_pct >= risk.daily_loss_limit_pct * 0.5,
        drawdown_pct >= risk.drawdown_limit_pct * 0.5,
    )
    if any(warning_thresholds):
        reasons.append("Peringatan: salah satu batas terisi lebih dari 50%.")
        return GateResult("WARNING", tuple(reasons), open_risk_pct, daily_loss_pct, drawdown_pct, limits)

    return GateResult("OK", ("Semua batas dalam ambang.",), open_risk_pct, daily_loss_pct, drawdown_pct, limits)