"""ATLAS AI offline research prototype.

Scope:
- Reads OHLCV candles from the local SQLite database in read-only mode.
- Builds features from closed bars only and targets the next bar's direction.
- Chronological train/validation/test split; the test segment is touched once.
- Compares logistic regression with a transparent EMA/RSI rule and no trade.
- Writes metrics and metadata only. It has no order functions and no MT5/live path.

This is a research pilot, not an EA, not trading advice, and not evidence of
profitability. Spread, commission, swap, and slippage are unknown for the
available OHLC data, so result_complete is always false.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Config:
    db_path: str = r"C:\ATLAS AI\data\atlas.sqlite3"
    symbol: str = "EURUSDm"
    timeframe: str = "M30"
    lookback: int = 20
    train_frac: float = 0.60
    val_frac: float = 0.20
    threshold: float = 0.60
    lr: float = 0.10
    epochs: int = 400
    l2: float = 1e-4


def load_candles(db_path: str, symbol: str, timeframe: str) -> np.ndarray:
    """Return rows ordered by time: ts, open, high, low, close, volume."""
    path = Path(db_path).resolve()
    uri = f"file:{path.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        rows = con.execute(
            "SELECT ts, open, high, low, close, volume "
            "FROM candles WHERE symbol = ? AND timeframe = ? ORDER BY ts",
            (symbol, timeframe),
        ).fetchall()
    finally:
        con.close()
    if not rows:
        raise ValueError(f"no candles for {symbol} {timeframe} in {db_path}")
    return np.asarray(rows, dtype=float)


def _ema(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full(values.shape, np.nan, dtype=float)
    if len(values) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    out[period - 1] = float(np.mean(values[:period]))
    for i in range(period, len(values)):
        out[i] = alpha * values[i] + (1.0 - alpha) * out[i - 1]
    return out


def _rsi(close: np.ndarray, period: int = 14) -> np.ndarray:
    out = np.full(close.shape, np.nan, dtype=float)
    if len(close) <= period:
        return out
    delta = np.diff(close)
    gain = np.maximum(delta, 0.0)
    loss = np.maximum(-delta, 0.0)
    avg_gain = float(np.mean(gain[:period]))
    avg_loss = float(np.mean(loss[:period]))
    out[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    for i in range(period, len(close) - 1):
        avg_gain = (avg_gain * (period - 1) + gain[i]) / period
        avg_loss = (avg_loss * (period - 1) + loss[i]) / period
        out[i + 1] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    return out


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    out = np.full(close.shape, np.nan, dtype=float)
    n = len(close)
    if n <= period:
        return out
    prev_close = np.r_[close[0], close[:-1]]
    tr = np.maximum.reduce([high - low, np.abs(high - prev_close), np.abs(low - prev_close)])
    atr = float(np.mean(tr[:period]))
    out[period] = atr
    for i in range(period, n):
        atr = (atr * (period - 1) + tr[i]) / period
        out[i] = atr
    return out


def build_features(
    bars: np.ndarray, lookback: int = 20
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """Build features at bar i using bars <= i; target uses bar i+1.

    Returns X, y, next_return, sample_bar_indices, rule_positions, feature_names.
    """
    if bars.ndim != 2 or bars.shape[1] < 6 or len(bars) < 60:
        raise ValueError("bars must be an (n, >=6) array with at least 60 rows")
    ts = bars[:, 0]
    _open = bars[:, 1]
    high = bars[:, 2]
    low = bars[:, 3]
    close = bars[:, 4]
    _volume = bars[:, 5]
    n = len(close)
    ret = np.zeros(n, dtype=float)
    ret[1:] = np.log(close[1:] / close[:-1])
    ema20 = _ema(close, 20)
    ema50 = _ema(close, 50)
    rsi = _rsi(close, 14)
    atr = _atr(high, low, close, 14)

    min_period = max(50, lookback + 10)
    idx = np.arange(min_period, n - 1)
    y = (close[idx + 1] > close[idx]).astype(int)
    next_ret = close[idx + 1] / close[idx] - 1.0

    rule = np.zeros(n, dtype=int)
    rule[idx] = (
        (ema20[idx] > ema50[idx]) & (rsi[idx] > 50.0) & (rsi[idx] < 70.0)
    ).astype(int)

    X = np.column_stack(
        [
            ret[idx],
            (ema20[idx] - ema50[idx]) / atr[idx],
            (rsi[idx] - 50.0) / 50.0,
            atr[idx] / close[idx],
        ]
    )
    valid = (
        np.isfinite(X).all(axis=1)
        & np.isfinite(y)
        & np.isfinite(next_ret)
        & (atr[idx] > 0)
        & (close[idx] > 0)
    )
    idx = idx[valid]
    X = X[valid]
    y = y[valid]
    next_ret = next_ret[valid]
    rule = rule[idx]

    names = [
        "log_return",
        "ema20_minus_ema50_over_atr",
        "rsi_minus_50_over_50",
        "atr_over_close",
    ]
    return X, y, next_ret, idx, rule, names


def chronological_split(
    n: int, train_frac: float = 0.60, val_frac: float = 0.20
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Contiguous, non-overlapping chronological split. No shuffling."""
    if n < 20:
        raise ValueError("need at least 20 samples for a meaningful split")
    if not (0.0 < train_frac < 1.0 and 0.0 < val_frac < 1.0):
        raise ValueError("fractions must be between 0 and 1")
    if train_frac + val_frac >= 1.0:
        raise ValueError("train_frac + val_frac must be less than 1")
    n_train = int(n * train_frac)
    n_val = int(n * val_frac)
    n_test = n - n_train - n_val
    if min(n_train, n_val, n_test) < 2:
        raise ValueError("each split needs at least 2 samples")
    train = np.arange(0, n_train)
    val = np.arange(n_train, n_train + n_val)
    test = np.arange(n_train + n_val, n)
    return train, val, test


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))


def fit_logistic(
    X: np.ndarray,
    y: np.ndarray,
    lr: float = 0.10,
    epochs: int = 400,
    l2: float = 1e-4,
) -> dict[str, Any]:
    """Full-batch logistic regression with L2; features standardized on train only."""
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd == 0] = 1.0
    Xs = (X - mu) / sd
    w = np.zeros(X.shape[1], dtype=float)
    b = 0.0
    for _ in range(epochs):
        p = _sigmoid(Xs @ w + b)
        err = p - y
        grad_w = (Xs.T @ err) / len(y) + l2 * w
        grad_b = float(np.mean(err))
        w -= lr * grad_w
        b -= lr * grad_b
    return {"weights": w, "bias": float(b), "mean": mu, "std": sd}


def predict(model: dict[str, Any], X: np.ndarray) -> np.ndarray:
    Xs = (X - model["mean"]) / model["std"]
    return _sigmoid(Xs @ model["weights"] + model["bias"])


def evaluate(positions: np.ndarray, next_ret: np.ndarray) -> dict[str, float]:
    p = np.asarray(positions, dtype=float)
    r = np.asarray(next_ret, dtype=float)
    strat = p * r
    equity = np.cumprod(1.0 + strat)
    total = float(equity[-1] - 1.0) if len(equity) else 0.0
    peak = np.maximum.accumulate(equity)
    dd = equity / peak - 1.0
    max_dd = float(dd.min()) if len(dd) else 0.0
    changes = int(np.sum(np.diff(np.r_[0, p.astype(int)]) != 0))
    active = p > 0
    wins = float(np.sum(strat[active & (strat > 0)]))
    losses = float(np.sum(strat[active & (strat < 0)]))
    if losses < 0:
        pf = wins / abs(losses)
    else:
        pf = float("inf") if wins > 0 else 0.0
    sharpe = (
        float(np.mean(strat) / np.std(strat) * math.sqrt(len(strat)))
        if len(strat) > 1 and np.std(strat) > 0
        else 0.0
    )
    return {
        "market_bars": int(active.sum()),
        "trades": changes,
        "net_return": total,
        "max_drawdown": max_dd,
        "profit_factor": pf,
        "sharpe": sharpe,
        "final_equity": float(equity[-1]) if len(equity) else 1.0,
    }


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()


def run_pipeline(
    bars: np.ndarray, cfg: Config
) -> tuple[dict[str, Any], dict[str, Any]]:
    X, y, next_ret, idx, rule, names = build_features(bars, cfg.lookback)
    train, val, test = chronological_split(len(y), cfg.train_frac, cfg.val_frac)

    model = fit_logistic(X[train], y[train], cfg.lr, cfg.epochs, cfg.l2)

    best_thr = cfg.threshold
    best_acc = -1.0
    for thr in np.arange(0.40, 0.951, 0.05):
        pred = (predict(model, X[val]) >= thr).astype(int)
        acc = float(np.mean(pred == y[val]))
        if acc > best_acc:
            best_acc = acc
            best_thr = float(thr)

    probs_test = predict(model, X[test])
    logistic_pos = (probs_test >= best_thr).astype(int)
    ema_pos = rule[test]

    metrics = {
        "logistic": evaluate(logistic_pos, next_ret[test]),
        "ema_v0_long_flat": evaluate(ema_pos, next_ret[test]),
        "no_trade": evaluate(np.zeros(len(test), dtype=int), next_ret[test]),
        "test_accuracy_logistic": float(np.mean(logistic_pos == y[test])),
    }

    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "research_pilot_not_mt5",
        "data": {
            "source": cfg.db_path,
            "symbol": cfg.symbol,
            "timeframe": cfg.timeframe,
            "rows": int(len(bars)),
            "first_ts": int(bars[0, 0]),
            "last_ts": int(bars[-1, 0]),
            "first_ts_iso": _iso(bars[0, 0]),
            "last_ts_iso": _iso(bars[-1, 0]),
            "valid_samples": int(len(y)),
            "sample_first_bar_idx": int(idx[0]),
            "sample_last_bar_idx": int(idx[-1]),
        },
        "split": {
            "train": {"count": int(len(train)), "first_sample": int(train[0]), "last_sample": int(train[-1])},
            "validation": {"count": int(len(val)), "first_sample": int(val[0]), "last_sample": int(val[-1])},
            "test": {"count": int(len(test)), "first_sample": int(test[0]), "last_sample": int(test[-1])},
            "fractions": {"train": cfg.train_frac, "validation": cfg.val_frac, "test": round(1.0 - cfg.train_frac - cfg.val_frac, 6)},
            "shuffle": False,
        },
        "features": names,
        "target": "close[i+1] > close[i] (1 = up, 0 = down/flat); feature at i uses bars <= i",
        "model": {
            "type": "logistic_regression",
            "hyperparameters": {
                "lr": cfg.lr,
                "epochs": cfg.epochs,
                "l2": cfg.l2,
                "threshold_selected_on_validation": best_thr,
                "validation_accuracy": best_acc,
            },
            "weights": [float(v) for v in model["weights"]],
            "bias": float(model["bias"]),
        },
        "baselines": ["ema_v0_long_flat", "no_trade"],
        "costs": {
            "included": False,
            "spread": "unknown",
            "commission": "unknown",
            "swap": "unknown",
            "slippage": "unknown",
            "note": "OHLC data only; no tick/quote/fee data is available.",
        },
        "limitations": [
            "Short historical sample (not three years); results are a pilot, not statistically robust.",
            "Spread, commission, swap, and slippage are not included.",
            "Single symbol/timeframe; no broker/Exness execution or fill simulation.",
            "No MT5 Strategy Tester report; this is offline Python research only.",
            "One test evaluation after validation-based threshold selection; no repeated test optimization.",
        ],
        "result_complete": False,
        "order_path": "none",
        "integration": "none",
    }
    return metrics, metadata


def main() -> int:
    parser = argparse.ArgumentParser(description="ATLAS offline AI research prototype (no orders)")
    parser.add_argument("--db", default=Config.db_path)
    parser.add_argument("--symbol", default=Config.symbol)
    parser.add_argument("--timeframe", default=Config.timeframe)
    parser.add_argument("--output-dir", default=r"C:\ATLAS AI\research\ai_prototype\output")
    parser.add_argument("--epochs", type=int, default=Config.epochs)
    parser.add_argument("--lookback", type=int, default=Config.lookback)
    args = parser.parse_args()

    cfg = Config(
        db_path=args.db,
        symbol=args.symbol,
        timeframe=args.timeframe,
        lookback=args.lookback,
        epochs=args.epochs,
    )
    try:
        bars = load_candles(cfg.db_path, cfg.symbol, cfg.timeframe)
        metrics, metadata = run_pipeline(bars, cfg)
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 2

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    print(f"data: {cfg.symbol} {cfg.timeframe} rows={metadata['data']['rows']} samples={metadata['data']['valid_samples']}")
    print(f"split: train={metadata['split']['train']['count']} val={metadata['split']['validation']['count']} test={metadata['split']['test']['count']}")
    print(f"threshold (validation): {metadata['model']['hyperparameters']['threshold_selected_on_validation']:.2f}")
    print(f"logistic test accuracy: {metrics['test_accuracy_logistic']:.3f}")
    print(f"logistic net return: {metrics['logistic']['net_return']:.4%}  trades={metrics['logistic']['trades']}  maxDD={metrics['logistic']['max_drawdown']:.2%}")
    print(f"EMA v0   net return: {metrics['ema_v0_long_flat']['net_return']:.4%}  trades={metrics['ema_v0_long_flat']['trades']}")
    print(f"no trade net return: {metrics['no_trade']['net_return']:.4%}")
    print(f"result_complete={metadata['result_complete']} order_path={metadata['order_path']}")
    print(f"outputs: {out / 'metrics.json'}, {out / 'metadata.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
