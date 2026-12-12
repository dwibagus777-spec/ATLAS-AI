"""Analisis awal deterministik (aturan tetap) untuk ATLAS AI V1.

Tidak ada model pembelajaran mesin dan tidak ada probabilitas palsu.
Semua skor adalah gabungan transparan dari tren, momentum, volatilitas, dan
pola candle sederhana. Output ini BUKAN sinyal trading tervalidasi.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Sequence

from .config import RiskLimits
from .mt5_client import Candle

LIMITATIONS = (
    "Analisis awal berbasis aturan, bukan sinyal trading tervalidasi. "
    "Belum mempertimbangkan semua kondisi broker, eksekusi, dan likuiditas."
)


def _clip(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _sma(values: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = []
    window: list[float] = []
    for value in values:
        window.append(value)
        if len(window) > period:
            window.pop(0)
        out.append(sum(window) / len(window) if len(window) == period else None)
    return out


def _ema(values: Sequence[float], period: int) -> list[float | None]:
    if period <= 0 or len(values) < period:
        return [None] * len(values)
    alpha = 2.0 / (period + 1.0)
    out: list[float | None] = [None] * len(values)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    for index in range(period, len(values)):
        prev = out[index - 1]
        if prev is None:
            prev = seed
        out[index] = alpha * values[index] + (1.0 - alpha) * prev
    return out


def _wilder_rsi(closes: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if period < 2 or len(closes) <= period:
        return out
    gains = 0.0
    losses = 0.0
    for index in range(1, period + 1):
        change = closes[index] - closes[index - 1]
        if change >= 0:
            gains += change
        else:
            losses -= change
    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for index in range(period + 1, len(closes)):
        change = closes[index] - closes[index - 1]
        gain = change if change > 0 else 0.0
        loss = -change if change < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[index] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def _true_ranges(bars: Sequence[Candle]) -> list[float | None]:
    out: list[float | None] = [None]
    for previous, current in zip(bars, bars[1:]):
        candidates = (current.high - current.low, abs(current.high - previous.close), abs(current.low - previous.close))
        out.append(max(candidates))
    return out


def _atr_series(bars: Sequence[Candle], period: int) -> list[float | None]:
    tr = _true_ranges(bars)
    out: list[float | None] = [None] * len(bars)
    if period < 2 or len(bars) <= period:
        return out
    seed = sum(tr[1 : period + 1]) / period  # type: ignore[arg-type]
    out[period] = seed
    for index in range(period + 1, len(bars)):
        prev = out[index - 1]
        if prev is None:
            prev = seed
        out[index] = (prev * (period - 1) + tr[index]) / period  # type: ignore[arg-type]
    return out


def _atr(bars: Sequence[Candle], period: int) -> float | None:
    series = _atr_series(bars, period)
    return next((value for value in reversed(series) if value is not None), None)


def detect_patterns(candles: Sequence[Candle]) -> list[dict[str, object]]:
    """Pola candle sederhana pada candle terakhir (dan pembanding sebelumnya)."""
    if not candles:
        return []
    current = candles[-1]
    body = abs(current.close - current.open)
    candle_range = current.high - current.low
    if candle_range <= 0:
        return []
    upper_wick = current.high - max(current.open, current.close)
    lower_wick = min(current.open, current.close) - current.low
    up = current.close >= current.open
    found: list[dict[str, object]] = []

    if body / candle_range <= 0.10:
        found.append({"name": "DOJI", "direction": 0, "note": "Body sangat kecil; arah tidak jelas."})

    if body > 0 and lower_wick >= 2 * body and current.close > (current.open + current.close) / 2:
        found.append(
            {"name": "HAMMER_BULLISH", "direction": 1, "note": "Ekarat panjang di bawah, badan di atas."}
        )

    if body > 0 and upper_wick >= 2 * body and current.close < (current.open + current.close) / 2:
        found.append(
            {"name": "SHOOTING_STAR_BEARISH", "direction": -1, "note": "Ekarat panjang di atas, badan di bawah."}
        )

    if len(candles) >= 2:
        previous = candles[-2]
        if (
            up
            and previous.close < previous.open
            and current.close >= previous.open
            and current.open <= previous.close
        ):
            found.append(
                {"name": "BULLISH_ENGULFING", "direction": 1, "note": "Candle bullish menelan candle sebelumnya."}
            )
        if (
            not up
            and previous.close > previous.open
            and current.close <= previous.open
            and current.open >= previous.close
        ):
            found.append(
                {"name": "BEARISH_ENGULFING", "direction": -1, "note": "Candle bearish menelan candle sebelumnya."}
            )
    return found


@dataclass(frozen=True)
class AnalysisResult:
    symbol: str
    timeframe: str
    ts: int
    bars_used: int
    status: str  # OK | INSUFFICIENT_DATA | DATA_UNAVAILABLE
    score: float | None
    confidence: str | None
    tier: str | None
    trend: float | None
    momentum: float | None
    candle_score: float | None
    volatility_regime: str | None
    atr: float | None
    atr_pct: float | None
    ema_fast: float | None
    ema_slow: float | None
    rsi: float | None
    sma20: float | None
    patterns: tuple[dict[str, object], ...]
    reasons: tuple[str, ...]
    limitations: str = LIMITATIONS

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "ts": self.ts,
            "time": datetime_iso(self.ts),
            "bars_used": self.bars_used,
            "status": self.status,
            "score": self.score,
            "confidence": self.confidence,
            "tier": self.tier,
            "trend": self.trend,
            "momentum": self.momentum,
            "candle_score": self.candle_score,
            "volatility_regime": self.volatility_regime,
            "atr": self.atr,
            "atr_pct": self.atr_pct,
            "ema_fast": self.ema_fast,
            "ema_slow": self.ema_slow,
            "rsi": self.rsi,
            "sma20": self.sma20,
            "patterns": list(self.patterns),
            "reasons": list(self.reasons),
            "limitations": self.limitations,
        }


def datetime_iso(ts: int) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


def analyze(
    symbol: str,
    timeframe: str,
    candles: Sequence[Candle],
    risk: RiskLimits,
    now_ts: int | None = None,
) -> AnalysisResult:
    if not candles:
        return AnalysisResult(
            symbol=symbol,
            timeframe=timeframe,
            ts=now_ts or 0,
            bars_used=0,
            status="DATA_UNAVAILABLE",
            score=None,
            confidence=None,
            tier=None,
            trend=None,
            momentum=None,
            candle_score=None,
            volatility_regime=None,
            atr=None,
            atr_pct=None,
            ema_fast=None,
            ema_slow=None,
            rsi=None,
            sma20=None,
            patterns=(),
            reasons=("Tidak ada data candle.",),
        )

    need = max(risk.ema_slow + 12, risk.rsi_period + 10, risk.atr_period + 10, 60)
    if len(candles) < need:
        return AnalysisResult(
            symbol=symbol,
            timeframe=timeframe,
            ts=now_ts or candles[-1].time,
            bars_used=len(candles),
            status="INSUFFICIENT_DATA",
            score=None,
            confidence=None,
            tier=None,
            trend=None,
            momentum=None,
            candle_score=None,
            volatility_regime=None,
            atr=None,
            atr_pct=None,
            ema_fast=None,
            ema_slow=None,
            rsi=None,
            sma20=None,
            patterns=(),
            reasons=(f"Perlu minimal {need} candle untuk analisis ini, diperoleh {len(candles)}.",),
        )

    closes = [c.close for c in candles]
    high = [c.high for c in candles]
    low = [c.low for c in candles]
    ema_fast_values = _ema(closes, risk.ema_fast)
    ema_slow_values = _ema(closes, risk.ema_slow)
    rsi_values = _wilder_rsi(closes, risk.rsi_period)
    atr_values = _atr_series(candles, risk.atr_period)
    sma20_values = _sma(closes, 20)

    ema_fast = next((v for v in reversed(ema_fast_values) if v is not None), None)
    ema_slow = next((v for v in reversed(ema_slow_values) if v is not None), None)
    rsi = next((v for v in reversed(rsi_values) if v is not None), None)
    atr = next((v for v in reversed(atr_values) if v is not None), None)
    sma20 = next((v for v in reversed(sma20_values) if v is not None), None)

    if None in (ema_fast, ema_slow, rsi, atr) or atr <= 0 or closes[-1] <= 0:
        return AnalysisResult(
            symbol=symbol,
            timeframe=timeframe,
            ts=candles[-1].time,
            bars_used=len(candles),
            status="DATA_UNAVAILABLE",
            score=None,
            confidence=None,
            tier=None,
            trend=None,
            momentum=None,
            candle_score=None,
            volatility_regime=None,
            atr=atr,
            atr_pct=None,
            ema_fast=ema_fast,
            ema_slow=ema_slow,
            rsi=rsi,
            sma20=sma20,
            patterns=(),
            reasons=("Data indikator tidak lengkap atau tidak valid (mis. ATR nol).",),
        )

    price = closes[-1]
    atr_pct = atr / price

    # Tren: harga vs EMA cepat, EMA cepat vs lambat, kemiringan EMA cepat.
    above_fast = 1.0 if price > ema_fast else -1.0
    fast_vs_slow = 1.0 if ema_fast > ema_slow else -1.0
    lookback = max(2, min(risk.ema_fast + 2, 10, len(ema_fast_values) - 1))
    slope_values = [v for v in ema_fast_values[-lookback - 1 :] if v is not None]
    if len(slope_values) >= 2:
        slope_raw = (slope_values[-1] - slope_values[0]) / max(atr, 1e-12)
    else:
        slope_raw = 0.0
    trend = 0.40 * above_fast + 0.40 * fast_vs_slow + 0.20 * _clip(slope_raw)

    # Momentum: RSI dibanding 50, plus harga vs SMA20 dalam satuan ATR.
    rsi_term = _clip((rsi - 50.0) / 50.0)
    sma_term = _clip((price - float(sma20)) / (2.0 * atr)) if sma20 is not None else 0.0
    momentum = 0.60 * rsi_term + 0.40 * sma_term

    patterns = tuple(detect_patterns(candles))
    if patterns:
        directions = [float(p["direction"]) for p in patterns]  # type: ignore[index]
        candle_score = _clip(sum(directions) / len(directions))
    else:
        candle_score = 0.0

    score = 0.45 * trend + 0.35 * momentum + 0.20 * candle_score

    # Confidence berdasarkan kesepakatan komponen dan kekuatan skor.
    components = [trend, momentum, candle_score]
    nonzero = [c for c in components if abs(c) >= 0.10]
    dominant_sign = 0
    if nonzero:
        dominant_sign = 1 if sum(1 for c in nonzero if c > 0) >= sum(1 for c in nonzero if c < 0) else -1
    agreement = len(nonzero) >= 2 and sum(1 for c in nonzero if (1 if c > 0 else -1) == dominant_sign) == len(nonzero)
    if abs(score) >= 0.60 and agreement:
        confidence = "HIGH"
    elif abs(score) >= 0.30:
        confidence = "MEDIUM"
    else:
        confidence = "LOW"

    # Volatilitas: posisi ATR terkini terhadap median ATR terakhir <=100 candle.
    recent = [v for v in atr_values[-100:] if v is not None]
    median_atr = statistics.median(recent) if recent else atr
    if median_atr and median_atr > 0:
        ratio = atr / median_atr
    else:
        ratio = 1.0
    if ratio < 0.70:
        regime = "LOW"
    elif ratio <= 1.30:
        regime = "NORMAL"
    else:
        regime = "HIGH"

    tier: str
    if abs(score) >= 0.60 and confidence == "HIGH" and regime != "HIGH":
        tier = "PILIHAN"
    else:
        tier = "NORMAL"

    reasons = [
        f"Harga {price:.5f} {'di atas' if above_fast > 0 else 'di bawah'} EMA {risk.ema_fast} ({ema_fast:.5f}).",
        f"EMA {risk.ema_fast} {'di atas' if fast_vs_slow > 0 else 'di bawah'} EMA {risk.ema_slow} ({ema_slow:.5f}).",
        f"RSI({risk.rsi_period}) = {rsi:.1f}.",
        f"ATR({risk.atr_period}) = {atr:.5f} ({atr_pct:.3%} dari harga).",
        f"Volatilitas {regime} (ATR / median 100 candle = {ratio:.2f}).",
        (
            "Pola candle: " + ", ".join(str(p["name"]) for p in patterns) + "."
            if patterns
            else "Pola candle terakhir: tidak ada pola kuat."
        ),
        f"Skor gabungan {score:+.2f} dengan confidence {confidence}.",
        f"Kategori risiko simulasi: {tier} ({'0.75%' if tier == 'PILIHAN' else '0.5%'} dari ekuitas).",
        "Skor ini bukan prediksi harga dan bukan sinyal tervalidasi.",
    ]

    return AnalysisResult(
        symbol=symbol,
        timeframe=timeframe,
        ts=candles[-1].time,
        bars_used=len(candles),
        status="OK",
        score=_clip(score),
        confidence=confidence,
        tier=tier,
        trend=_clip(trend),
        momentum=_clip(momentum),
        candle_score=_clip(candle_score),
        volatility_regime=regime,
        atr=atr,
        atr_pct=atr_pct,
        ema_fast=ema_fast,
        ema_slow=ema_slow,
        rsi=rsi,
        sma20=sma20,
        patterns=patterns,
        reasons=tuple(reasons),
    )