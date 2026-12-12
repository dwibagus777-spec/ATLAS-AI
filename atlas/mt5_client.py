"""Klien MetaTrader 5 read-only untuk ATLAS AI V1.

Yang TIDAK ada di kelas ini: order_send, order_check, trade_request,
position_close, positions_close, position_modify, atau fungsi penulis order
lainnya. Koneksi memakai terminal yang sudah login; kredensial tidak diminta.

Keselamatan:
- Gerbang demo menolak akun yang bukan DEMO.
- Nilai simbol yang hilang/meragukan ditandai, dibiarkan "tidak dapat dihitung".
- Proxy read-only hanya membuka fungsi baca yang diizinkan; akses fungsi lain
  langsung gagal.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Sequence

# --- Kalender timeframe yang diizinkan (hanya 7 timeframe V1) ---
# Catatan: SDK MetaTrader5 memakai nilai enum khusus untuk H1/H4/D1
# (16385/16387/16388), bukan jumlah detik. Pemisahan ini penting.
TF_SECONDS: dict[str, int] = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
}
MT5_TF_ENUM: dict[str, int] = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "M30": 30,
    "H1": 16385,
    "H4": 16387,
    "D1": 16388,
}
TF_TO_INT = MT5_TF_ENUM
INT_TO_TF: dict[int, str] = {value: key for key, value in MT5_TF_ENUM.items()}

# Banyak broker demo memakai suffix "m" (mis. EURUSDm). Cek nama persis dulu,
# lalu varian ini; jangan menebak harga pada simbol yang tidak ada.
SYMBOL_ALIASES: dict[str, tuple[str, ...]] = {
    "EURUSD": ("EURUSDm",),
    "GBPUSD": ("GBPUSDm",),
    "USDJPY": ("USDJPYm",),
    "XAUUSD": ("XAUUSDm", "XAUUSD247m"),
}

# Literal MT5 trade mode (diambil dari konstanta SDK agar proxy read-only tidak
# perlu membuka atribut modul yang tidak diizinkan).
TRADE_MODE_DEMO = 0
TRADE_MODE_TESTNET = 1
TRADE_MODE_REAL = 2

DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1
DEAL_ENTRY_OUT_BY = 2
DEAL_ENTRY_INOUT = 3
DEAL_TYPE_BUY = 0
DEAL_TYPE_SELL = 1

ORDER_TYPE_BUY = 0
ORDER_TYPE_SELL = 1

_ALLOWED_MT5_FUNCTIONS = frozenset(
    {
        "initialize",
        "shutdown",
        "account_info",
        "symbol_info",
        "symbol_select",
        "symbol_info_tick",
        "copy_rates_from_pos",
        "positions_get",
        "history_deals_get",
    }
)


class BackendUnavailable(RuntimeError):
    """Terminal MT5 tidak terhubung atau data tidak dapat diambil."""


class DemoViolation(RuntimeError):
    """Akun/server bukan demo, atau status demo tidak dapat dipastikan."""


class DataUnavailable(RuntimeError):
    """Data simbol/candle tidak lengkap atau meragukan."""


class ReadOnlyViolation(RuntimeError):
    """Percobaan akses fungsi yang tidak diizinkan (mode baca-saja)."""


class _ReadOnlyMT5:
    """Proxy pembatas: hanya fungsi baca yang dikenal dapat diakses."""

    def __init__(self, module: Any) -> None:
        self._module = module

    def __getattr__(self, name: str) -> Any:
        if name in _ALLOWED_MT5_FUNCTIONS:
            return getattr(self._module, name)
        raise ReadOnlyViolation(f"Fungsi MT5 tidak diizinkan (mode baca-saja): {name}")


@dataclass(frozen=True)
class AccountSnapshot:
    server: str
    trade_mode: str
    is_demo: bool
    is_simulation: bool
    balance: float
    equity: float
    currency: str
    leverage: str


@dataclass(frozen=True)
class SymbolSpec:
    symbol: str
    available: bool
    requested: str | None = None
    reason: str = ""
    point: float = 0.0
    tick_size: float = 0.0
    tick_value: float = 0.0
    contract_size: float = 0.0
    volume_min: float = 0.0
    volume_max: float = 0.0
    volume_step: float = 0.0
    stops_level_points: float = 0.0
    spread_points: int = 0
    bid: float | None = None
    ask: float | None = None

    @property
    def missing_fields(self) -> tuple[str, ...]:
        required = {
            "point": self.point,
            "tick_size": self.tick_size,
            "tick_value": self.tick_value,
            "contract_size": self.contract_size,
            "volume_min": self.volume_min,
            "volume_max": self.volume_max,
            "volume_step": self.volume_step,
        }
        return tuple(name for name, value in required.items() if not value or value <= 0)

    @property
    def calc_ready(self) -> bool:
        return self.available and not self.missing_fields and self.stops_level_points >= 0


@dataclass(frozen=True)
class Candle:
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True)
class Position:
    symbol: str
    volume: float
    price_open: float
    sl: float | None
    tp: float | None
    side: str  # "BUY" atau "SELL"


@dataclass(frozen=True)
class Deal:
    time: int
    symbol: str
    entry: str
    volume: float
    net_profit: float


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


class Mt5ReadOnlyClient:
    """Klien baca-saja yang terhubung ke terminal MetaTrader 5 yang sudah login."""

    def __init__(self, symbols: Sequence[str], mt5_path: str | None = None, timeout_ms: int = 5000) -> None:
        self._symbols = list(symbols)
        self._mt5_path = mt5_path
        self._timeout_ms = timeout_ms
        self._module: Any = None
        self._proxy: _ReadOnlyMT5 | None = None

    # --- instalasi / koneksi -------------------------------------------------
    def _load(self) -> None:
        if self._module is not None:
            return
        try:
            import MetaTrader5 as mt5  # type: ignore
        except Exception as exc:  # pragma: no cover - tergantung host
            raise BackendUnavailable(
                "Modul MetaTrader5 tidak tersedia. Pasang dependensi proyek (.venv) dulu."
            ) from exc
        self._module = mt5
        self._proxy = _ReadOnlyMT5(mt5)

    def connect(self) -> None:
        self._load()
        assert self._proxy is not None
        if self._proxy.initialize is None:  # pragma: no cover - pembenaran tipe
            raise BackendUnavailable("Inisialisasi MT5 tidak tersedia.")
        kwargs: dict[str, Any] = {"timeout": self._timeout_ms}
        if self._mt5_path:
            kwargs["path"] = self._mt5_path
        if not self._proxy.initialize(**kwargs):
            raise BackendUnavailable("Terminal MetaTrader 5 tidak dapat diinisialisasi atau belum/login.")

    def shutdown(self) -> None:
        if self._module is not None and self._proxy is not None:
            try:
                self._proxy.shutdown()
            except Exception:
                pass

    def ensure_connected(self) -> None:
        """Pastikan terminal terinisialisasi sebelum membaca data/siklus."""
        if self._module is None:
            self.connect()
            return
        try:
            if self._proxy.account_info() is not None:
                return
        except Exception:
            pass
        self.shutdown()
        self.connect()

    # --- akun ----------------------------------------------------------------
    def account(self) -> AccountSnapshot:
        self._load()
        assert self._proxy is not None
        info = self._proxy.account_info()
        if info is None:
            raise BackendUnavailable("Terminal belum login atau akun tidak dapat dibaca.")
        is_demo = int(info.trade_mode) == TRADE_MODE_DEMO
        if not is_demo:
            mode_name = {TRADE_MODE_TESTNET: "TESTNET", TRADE_MODE_REAL: "REAL"}.get(
                int(info.trade_mode), "UNKNOWN"
            )
            raise DemoViolation(f"Akun bukan demo (mode: {mode_name}). V1 hanya diizinkan pada demo.")
        return AccountSnapshot(
            server=str(info.server),
            trade_mode="DEMO",
            is_demo=True,
            is_simulation=False,
            balance=float(info.balance),
            equity=float(info.equity),
            currency=str(info.currency),
            leverage=str(info.leverage),
        )

    # --- simbol --------------------------------------------------------------
    def _find_symbol(self, symbol: str) -> str:
        """Simbol aktual yang tersedia, dengan alias bila nama persis tidak ada."""
        self._load()
        assert self._proxy is not None
        candidates = [symbol, *SYMBOL_ALIASES.get(symbol, ())]
        for candidate in dict.fromkeys(candidates):
            try:
                info = self._proxy.symbol_info(candidate)
                if info is None:
                    continue
                self._ensure_selected(candidate)
                info2 = self._proxy.symbol_info(candidate)
                if info2 is not None and (bool(info2.visible) or bool(info2.select)):
                    return candidate
            except Exception:
                continue
        return symbol

    def _ensure_selected(self, symbol: str) -> bool:
        """Pilih simbol di Market Watch (operasi baca/data, bukan order)."""
        try:
            if bool(self._proxy.symbol_select(symbol, True)):
                return True
        except Exception:
            pass
        try:
            info = self._proxy.symbol_info(symbol)
            return info is not None and bool(info.visible or info.select)
        except Exception:
            return False

    def resolve_symbol(self, symbol: str) -> str:
        """Publik: simbol aktual yang dipakai untuk membaca data."""
        return self._find_symbol(symbol)

    def symbol_spec(self, symbol: str) -> SymbolSpec:
        actual = self._find_symbol(symbol)
        self._load()
        assert self._proxy is not None
        info = self._proxy.symbol_info(actual)
        if info is None:
            return SymbolSpec(
                symbol=actual,
                requested=symbol if actual != symbol else None,
                available=False,
                reason="Simbol tidak ditemukan di terminal.",
            )
        tick = self._proxy.symbol_info_tick(actual)
        bid = float(tick.bid) if tick is not None and _finite(tick.bid) else None
        ask = float(tick.ask) if tick is not None and _finite(tick.ask) else None
        point = float(info.point)
        if tick is not None and bid is not None and ask is not None and point > 0:
            spread_points = int(round((ask - bid) / point))
        else:
            spread_points = int(getattr(info, "spread", 0) or 0)
        tick_size = float(
            getattr(info, "trade_tick_size", 0)
            or getattr(info, "tick_size", 0)
            or 0
        )
        tick_value = float(
            getattr(info, "trade_tick_value", 0)
            or getattr(info, "tick_value", 0)
            or 0
        )
        contract_size = float(
            getattr(info, "trade_contract_size", 0)
            or getattr(info, "contract_size", 0)
            or 0
        )
        return SymbolSpec(
            symbol=actual,
            requested=symbol if actual != symbol else None,
            available=bool(info.visible or info.select),
            reason="" if (info.visible or info.select) else "Simbol tidak tampil di Market Watch.",
            point=point,
            tick_size=tick_size,
            tick_value=tick_value,
            contract_size=contract_size,
            volume_min=float(info.volume_min),
            volume_max=float(info.volume_max),
            volume_step=float(info.volume_step),
            stops_level_points=float(info.trade_stops_level),
            spread_points=spread_points,
            bid=bid,
            ask=ask,
        )

    # --- harga / candle ------------------------------------------------------
    def candles(self, symbol: str, timeframe: str, bars: int) -> list[Candle]:
        if timeframe not in TF_TO_INT:
            raise DataUnavailable(f"Timeframe tidak diizinkan: {timeframe}")
        if bars < 1:
            raise DataUnavailable("Jumlah candle harus >= 1.")
        self._load()
        assert self._proxy is not None
        actual = self._find_symbol(symbol)
        self._ensure_selected(actual)
        rates = self._proxy.copy_rates_from_pos(actual, MT5_TF_ENUM[timeframe], 0, int(bars))
        if rates is None or len(rates) == 0:
            raise DataUnavailable(
                f"Tidak ada candle untuk {actual} (request {symbol}, {timeframe}). "
                "Pastikan simbol tersedia di Market Watch dan terminal memiliki data terkini."
            )
        candles: list[Candle] = []
        for row in rates:
            values = [row["open"], row["high"], row["low"], row["close"]]
            if not all(_finite(v) for v in values):
                raise DataUnavailable(f"Candle {symbol} {timeframe} memuat nilai tidak valid.")
            candles.append(
                Candle(
                    time=int(row["time"]),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=int(row["tick_volume"]),
                )
            )
        candles.sort(key=lambda c: c.time)
        return candles

    # --- posisi & riwayat (baca saja) ----------------------------------------
    def positions(self) -> list[Position]:
        self._load()
        assert self._proxy is not None
        raw = self._proxy.positions_get() or ()
        result: list[Position] = []
        for item in raw:
            result.append(
                Position(
                    symbol=str(item.symbol),
                    volume=float(item.volume),
                    price_open=float(item.price_open),
                    sl=float(item.sl) if _finite(item.sl) else None,
                    tp=float(item.tp) if _finite(item.tp) else None,
                    side="BUY" if int(item.type) == ORDER_TYPE_BUY else "SELL",
                )
            )
        return result

    def realized_between(self, start_ts: int, end_ts: int) -> list[Deal]:
        """Deal closing yang realized di rentang epoch detik (baca saja)."""
        self._load()
        assert self._proxy is not None
        from datetime import timedelta

        start = datetime.fromtimestamp(start_ts, tz=timezone.utc)
        end = datetime.fromtimestamp(end_ts, tz=timezone.utc)
        raw = self._proxy.history_deals_get(start, end) or ()
        deals: list[Deal] = []
        for item in raw:
            if int(item.type) not in (DEAL_TYPE_BUY, DEAL_TYPE_SELL):
                continue
            if int(item.entry) not in (DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_ENTRY_OUT_BY, DEAL_ENTRY_INOUT):
                continue
            commission = float(getattr(item, "commission", 0.0) or 0.0)
            swap = float(getattr(item, "swap", 0.0) or 0.0)
            deals.append(
                Deal(
                    time=int(item.time),
                    symbol=str(item.symbol),
                    entry="IN" if int(item.entry) == DEAL_ENTRY_IN else "OUT",
                    volume=float(item.volume),
                    net_profit=float(item.profit) + commission + swap,
                )
            )
        return deals

    # --- waktu ---------------------------------------------------------------
    @staticmethod
    def now_ts() -> int:
        return int(time.time())


class MockMt5Client:
    """Data sintetis untuk uji logika/dashboard. Tidak ada koneksi MT5 nyata."""

    _BASE = {
        "EURUSD": 1.0850,
        "GBPUSD": 1.2700,
        "USDJPY": 155.00,
        "XAUUSD": 2400.00,
    }
    # Volatilitas per bar pada H1; skala lain memakai akar waktu.
    _H1_VOL = {
        "EURUSD": 0.0006,
        "GBPUSD": 0.0007,
        "USDJPY": 0.45,
        "XAUUSD": 6.0,
    }

    def __init__(self, symbols: Sequence[str] | None = None) -> None:
        self._symbols = list(symbols or DEFAULT_SYMBOLS_FOR_MOCK)

    def connect(self) -> None:
        return None

    def shutdown(self) -> None:
        return None

    def account(self) -> AccountSnapshot:
        return AccountSnapshot(
            server="SIMULASI-LOCAL",
            trade_mode="DEMO",
            is_demo=True,
            is_simulation=True,
            balance=10000.0,
            equity=10000.0,
            currency="USD",
            leverage="1:100",
        )

    def symbol_spec(self, symbol: str) -> SymbolSpec:
        specs = {
            "EURUSD": (0.00001, 0.00001, 1.0, 100000.0, 0.01, 100.0, 0.01, 10, 1.08500, 1.08510),
            "GBPUSD": (0.00001, 0.00001, 1.0, 100000.0, 0.01, 100.0, 0.01, 10, 1.27000, 1.27010),
            "USDJPY": (0.001, 0.001, 0.67, 100000.0, 0.01, 100.0, 0.01, 10, 155.000, 155.010),
            "XAUUSD": (0.01, 0.01, 1.0, 100.0, 0.01, 50.0, 0.01, 20, 2400.00, 2400.10),
        }
        if symbol not in specs:
            return SymbolSpec(symbol=symbol, available=False, reason="Simbol tidak ada di mode simulasi.")
        point, tick_size, tick_value, contract, vmin, vmax, step, stops, bid, ask = specs[symbol]
        return SymbolSpec(
            symbol=symbol,
            available=True,
            point=point,
            tick_size=tick_size,
            tick_value=tick_value,
            contract_size=contract,
            volume_min=vmin,
            volume_max=vmax,
            volume_step=step,
            stops_level_points=stops,
            bid=bid,
            ask=ask,
        )

    def candles(self, symbol: str, timeframe: str, bars: int) -> list[Candle]:
        if timeframe not in TF_TO_INT:
            raise DataUnavailable(f"Timeframe tidak diizinkan: {timeframe}")
        import math
        import random
        import zlib

        tf_sec = TF_SECONDS[timeframe]
        bars = max(1, int(bars))
        seed = zlib.crc32(f"{symbol}|{timeframe}|{datetime.now(timezone.utc).date()}".encode()) % (2**32)
        rng = random.Random(seed)
        base_price = self._BASE.get(symbol, 1.0)
        scale = math.sqrt(tf_sec / 3600.0)
        vol = self._H1_VOL.get(symbol, 0.001) * scale
        now = int(time.time())
        start = now - bars * tf_sec
        start -= start % tf_sec
        candles: list[Candle] = []
        price = base_price
        for index in range(bars):
            open_price = price
            change = rng.gauss(0.0, vol) + 0.0001 * scale
            reversion = 0.01 * math.sqrt(tf_sec / 3600.0) * (base_price - price)
            candidate = open_price + change + reversion
            close_price = candidate if candidate > 0 else max(open_price * 0.5, 1e-9)
            spread = abs(rng.gauss(0.0, vol * 0.3)) + max(abs(open_price) * 1e-6, 1e-9)
            high = max(open_price, close_price) + spread
            low = min(open_price, close_price) - spread
            candles.append(
                Candle(
                    time=start + index * tf_sec,
                    open=float(open_price),
                    high=float(high),
                    low=float(low),
                    close=float(close_price),
                    volume=int(rng.randint(50, 500)),
                )
            )
            price = close_price
        return candles

    def positions(self) -> list[Position]:
        return []

    def ensure_connected(self) -> None:
        return None

    def resolve_symbol(self, symbol: str) -> str:
        return symbol

    def realized_between(self, start_ts: int, end_ts: int) -> list[Deal]:
        return []

    @staticmethod
    def now_ts() -> int:
        return int(time.time())


DEFAULT_SYMBOLS_FOR_MOCK = ("EURUSD", "GBPUSD", "USDJPY", "XAUUSD")