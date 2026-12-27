import logging
from datetime import datetime

import pandas as pd

logger = logging.getLogger(__name__)

TIMEFRAME_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}
# Hanya nama lain untuk instrumen yang SAMA. Dulu semua simbol yang tidak ketemu diam-diam diganti emas.
SYMBOL_ALIASES = {"XAUUSD": ["XAUUSD", "XAUUSDm", "XAUUSD.m", "XAUUSDc", "XAUUSDz", "GOLD"]}
YFINANCE_SYMBOLS = {"XAUUSD": "GC=F", "EURUSD": "EURUSD=X", "GBPUSD": "GBPUSD=X", "USDJPY": "JPY=X", "DXY": "DX-Y.NYB", "US10Y": "^TNX"}


def base_symbol(symbol: str) -> str:
    s = symbol.upper().replace(".M", "")
    if s in ("GC=F", "GOLD"):
        return "XAUUSD"
    return s[:-1] if len(s) == 7 and s[-1] in "MCZ" else s


def rates_to_frame(rates, timeframe: str) -> pd.DataFrame:
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df = df.set_index("time").rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "tick_volume": "Volume"})
    df = df[["Open", "High", "Low", "Close", "Volume"]]
    df.attrs["timeframe"] = timeframe
    return df


class XauDataLoader:
    """Lilin OHLC yang SUDAH TUTUP, dari MT5 atau yfinance. Tidak membuat data makro tiruan."""

    def __init__(self, start_date="2021-01-01", end_date=None, timeframe: str = "H1"):
        if timeframe not in TIMEFRAME_MINUTES:
            raise ValueError(f"Timeframe tidak dikenal: {timeframe}")
        self.start_date = start_date
        self.end_date = end_date or datetime.now().strftime("%Y-%m-%d")
        self.timeframe = timeframe

    def fetch_data(self, symbol="XAUUSD", count=1500, timeframe: str | None = None) -> pd.DataFrame:
        tf = timeframe or self.timeframe
        df = self._from_mt5(symbol, count, tf)
        if df is None:
            df = self._from_yfinance(symbol, count, tf)
        if df is None or df.empty:
            raise RuntimeError(f"Data {symbol} {tf} tidak tersedia dari MT5 maupun yfinance.")
        return df

    def _from_mt5(self, symbol, count, tf):
        try:
            import MetaTrader5 as mt5
        except ImportError:
            return None
        if not mt5.initialize():
            logger.warning("MT5 initialize() gagal: %s", mt5.last_error())
            return None
        base = base_symbol(symbol)
        names = dict.fromkeys([symbol, *SYMBOL_ALIASES.get(base, [base, f"{base}m", f"{base}.m", f"{base}c"])])
        for name in names:
            info = mt5.symbol_info(name)
            if info is None:
                continue
            if not info.visible:
                mt5.symbol_select(name, True)
            # posisi 1 = lilin terakhir yang sudah tutup. Posisi 0 masih berjalan dan nilainya berubah terus.
            rates = mt5.copy_rates_from_pos(name, getattr(mt5, f"TIMEFRAME_{tf}"), 1, count)
            if rates is not None and len(rates):
                return rates_to_frame(rates, tf)
        return None

    def _from_yfinance(self, symbol, count, tf):
        ticker = YFINANCE_SYMBOLS.get(base_symbol(symbol))
        interval, period = {"M5": ("5m", "60d"), "M15": ("15m", "60d"), "M30": ("30m", "60d"), "H1": ("1h", "730d"), "D1": ("1d", "10y")}.get(tf, (None, None))
        if ticker is None or interval is None:
            return None
        try:
            import yfinance as yf
            g = yf.download(ticker, period=period, interval=interval, progress=False, auto_adjust=False)
        except Exception as e:
            logger.warning("yfinance gagal: %s", e)
            return None
        if g is None or g.empty:
            return None
        if isinstance(g.columns, pd.MultiIndex):
            g.columns = g.columns.get_level_values(0)
        g.index = pd.DatetimeIndex(g.index).tz_convert("UTC").tz_localize(None) if g.index.tz is not None else pd.DatetimeIndex(g.index)
        now = pd.Timestamp.now(tz="UTC").tz_localize(None)
        g = g[g.index + pd.Timedelta(minutes=TIMEFRAME_MINUTES[tf]) <= now]   # buang lilin yang belum tutup
        df = g[["Open", "High", "Low", "Close", "Volume"]].dropna().tail(count)
        df.index.name = "time"
        df.attrs["timeframe"] = tf
        return df
