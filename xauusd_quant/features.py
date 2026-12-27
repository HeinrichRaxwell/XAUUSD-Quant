"""Fitur kuantitatif. Aturan utama: nilai di lilin t hanya boleh memakai lilin <= t.

Satuan: jarak harga dinyatakan dalam kelipatan ATR supaya artinya sama di emas $1.300 maupun $4.000.
"""
import numpy as np
import pandas as pd

EPS = 1e-12
SWING_WINDOW = 3  # pivot butuh 3 lilin di kiri DAN 3 di kanan, jadi baru sah 3 lilin kemudian

# Kolom yang dipakai model ML. DXY/US10Y sengaja tidak ada: di versi lama keduanya dibuat dari
# harga emas sendiri (korelasi 0,996 dengan momentum emas), jadi bukan informasi makro.
MODEL_FEATURES = [
    "EMA20_Dist", "EMA50_Dist", "EMA_Spread", "Trend_EMA50", "RSI", "ATR_Pct", "ATR_Ratio",
    "BB_Position", "BB_Width", "Stoch_K", "Stoch_D", "MACD_Line_ATR", "MACD_Hist_ATR",
    "ADX14", "Plus_DI", "Minus_DI", "Supply_Zone_Dist", "Demand_Zone_Dist",
    "FVG_Bull", "FVG_Bear", "Pinbar_Bull", "Pinbar_Bear", "Engulf_Bull", "Engulf_Bear",
    "Doji", "Inside_Bar", "Morning_Star", "Evening_Star", "Three_White_Soldiers",
    "Three_Black_Crows", "Hammer", "Shooting_Star", "Double_Top", "Double_Bottom",
    "Head_Shoulders_Bear", "Head_Shoulders_Bull", "Triangle_Asc", "Triangle_Desc",
    "Triangle_Sym", "Flag_Bull", "Flag_Bear", "Harmonic_Fib_Score",
    "Ret_1", "Ret_5", "Ret_20", "Hour_Sin", "Hour_Cos",
]


def wilder(x: pd.Series, period: int) -> pd.Series:
    """Perataan Wilder (RMA): alpha = 1/period."""
    return x.ewm(alpha=1.0 / period, adjust=False).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    d = close.diff().fillna(0.0)
    up, down = wilder(d.clip(lower=0.0), period), wilder((-d).clip(lower=0.0), period)
    total = up + down
    return (100.0 * up / total.where(total > EPS)).fillna(50.0)  # pasar diam = 50, bukan 0


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["Close"].shift()
    return pd.concat([df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Rata-rata sederhana True Range, sama dengan iATR bawaan MetaTrader 5."""
    return true_range(df).rolling(period).mean()


def confirmed_swings(high: np.ndarray, low: np.ndarray, window: int = SWING_WINDOW):
    """Swing fraktal beserta lilin saat swing itu SAH.

    Pivot di lilin j baru diketahui di lilin j+window. Kembalian: dua daftar (j, harga);
    pemanggil wajib memakai j + window sebagai waktu tersedianya.
    """
    n = len(high)
    if n < 2 * window + 1:
        return [], []
    hv = np.lib.stride_tricks.sliding_window_view(high, 2 * window + 1)
    lv = np.lib.stride_tricks.sliding_window_view(low, 2 * window + 1)
    sh = np.flatnonzero(high[window:n - window] >= hv.max(axis=1)) + window
    sl = np.flatnonzero(low[window:n - window] <= lv.min(axis=1)) + window
    return [(int(j), float(high[j])) for j in sh], [(int(j), float(low[j])) for j in sl]


def _last_pivots(pivots, n: int, window: int, k: int):
    """Harga dan posisi k pivot terakhir yang sudah sah di tiap lilin (kolom 0 = terbaru)."""
    price, pos = np.full((n, k), np.nan), np.full((n, k), np.nan)
    if pivots:
        j = np.array([p[0] for p in pivots]); v = np.array([p[1] for p in pivots])
        last = np.searchsorted(j + window, np.arange(n), side="right") - 1
        for c in range(k):
            ok = last - c >= 0
            price[ok, c], pos[ok, c] = v[last[ok] - c], j[last[ok] - c]
    return price, pos


class FeatureEngineer:
    """Menghitung semua fitur. DXY_Close / US10Y_Close opsional dan harus data ASLI."""

    def __init__(self, ema_fast=20, ema_slow=50, rsi_period=14, atr_period=14):
        self.ema_fast, self.ema_slow = ema_fast, ema_slow
        self.rsi_period, self.atr_period = rsi_period, atr_period

    def add_features(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        O, H, L, C = (df[c].astype(float) for c in ("Open", "High", "Low", "Close"))
        n = len(df)
        flag = lambda cond: pd.Series(np.asarray(cond, dtype=bool), index=df.index).astype(int)

        # 1. Tren
        df["EMA20"] = C.ewm(span=self.ema_fast, adjust=False).mean()
        df["EMA50"] = C.ewm(span=self.ema_slow, adjust=False).mean()
        df["ATR"] = atr(df, self.atr_period)
        A = df["ATR"].where(df["ATR"] > EPS)
        df["EMA20_Dist"], df["EMA50_Dist"] = (C - df["EMA20"]) / A, (C - df["EMA50"]) / A
        df["EMA_Spread"] = (df["EMA20"] - df["EMA50"]) / A
        df["Trend_EMA50"] = flag(C > df["EMA50"])
        df["ATR_Pct"] = 100.0 * df["ATR"] / C
        df["ATR_Ratio"] = df["ATR"] / df["ATR"].rolling(100, min_periods=20).mean()

        # 2. Momentum
        df["RSI"] = rsi(C, self.rsi_period)
        lo14, hi14 = L.rolling(14).min(), H.rolling(14).max()
        span = (hi14 - lo14).where(hi14 - lo14 > EPS)
        df["Stoch_K"] = (100.0 * (C - lo14) / span).where(span.notna() | lo14.isna(), 50.0)
        df["Stoch_D"] = df["Stoch_K"].rolling(3).mean()
        df["MACD_Line"] = C.ewm(span=12, adjust=False).mean() - C.ewm(span=26, adjust=False).mean()
        df["MACD_Signal"] = df["MACD_Line"].ewm(span=9, adjust=False).mean()
        df["MACD_Hist"] = df["MACD_Line"] - df["MACD_Signal"]
        df["MACD_Line_ATR"], df["MACD_Hist_ATR"] = df["MACD_Line"] / A, df["MACD_Hist"] / A
        for k in (1, 5, 20):
            df[f"Ret_{k}"] = (C - C.shift(k)) / (A * np.sqrt(k))

        # 3. Bollinger: simpangan baku populasi (ddof=0), sama dengan MT5 dan TradingView
        mid, sd = C.rolling(20).mean(), C.rolling(20).std(ddof=0)
        df["BB_Upper"], df["BB_Lower"] = mid + 2 * sd, mid - 2 * sd
        df["BB_Width"] = 4 * sd / mid
        df["BB_Position"] = ((C - df["BB_Lower"]) / (4 * sd).where(sd > EPS)).where((sd > EPS) | sd.isna(), 0.5)

        # 4. ADX Wilder
        up, down = H.diff(), -L.diff()
        tr = wilder(true_range(df), 14)
        tr = tr.where(tr > EPS)
        df["Plus_DI"] = (100 * wilder(up.where((up > down) & (up > 0), 0.0), 14) / tr).fillna(0.0)
        df["Minus_DI"] = (100 * wilder(down.where((down > up) & (down > 0), 0.0), 14) / tr).fillna(0.0)
        di = df["Plus_DI"] + df["Minus_DI"]
        df["ADX14"] = wilder((100 * (df["Plus_DI"] - df["Minus_DI"]).abs() / di.where(di > EPS)).fillna(0.0), 14)

        # 5. Zona dan FVG
        df["Supply_Zone_Dist"] = (H.rolling(20).max() - C) / A
        df["Demand_Zone_Dist"] = (C - L.rolling(20).min()) / A
        df["FVG_Bull"], df["FVG_Bear"] = flag(L > H.shift(2)), flag(H < L.shift(2))

        # 6. Pola lilin (definisi baku)
        body, rng = (C - O).abs(), H - L
        upper, lower = H - np.maximum(C, O), np.minimum(C, O) - L
        bull, bear = C > O, C < O
        b1, b2 = body.shift(1), body.shift(2)
        prev_bull, prev_bear = bull.shift(1, fill_value=False), bear.shift(1, fill_value=False)
        df["Pinbar_Bull"] = flag((lower > 2 * body) & (upper < body) & (rng > 0))
        df["Pinbar_Bear"] = flag((upper > 2 * body) & (lower < body) & (rng > 0))
        df["Engulf_Bull"] = flag(bull & prev_bear & (O <= C.shift()) & (C >= O.shift()) & (body > b1))
        df["Engulf_Bear"] = flag(bear & prev_bull & (O >= C.shift()) & (C <= O.shift()) & (body > b1))
        df["Doji"] = flag((body <= 0.10 * rng) & (rng > 0))
        df["Inside_Bar"] = flag((H <= H.shift()) & (L >= L.shift()))
        small, mid2 = b1 <= 0.3 * b2, (O.shift(2) + C.shift(2)) / 2
        df["Morning_Star"] = flag(bear.shift(2, fill_value=False) & small & bull & (C > mid2) & (b2 > 0.5 * A))
        df["Evening_Star"] = flag(bull.shift(2, fill_value=False) & small & bear & (C < mid2) & (b2 > 0.5 * A))
        solid = body > 0.5 * rng
        s3 = solid & solid.shift(1, fill_value=False) & solid.shift(2, fill_value=False)
        df["Three_White_Soldiers"] = flag(s3 & bull & prev_bull & bull.shift(2, fill_value=False) & (C > C.shift()) & (C.shift() > C.shift(2)))
        df["Three_Black_Crows"] = flag(s3 & bear & prev_bear & bear.shift(2, fill_value=False) & (C < C.shift()) & (C.shift() < C.shift(2)))
        df["Hammer"] = flag((lower >= 2 * body) & (upper <= 0.1 * rng) & (body > 0) & (C.shift() < df["EMA20"].shift()))
        df["Shooting_Star"] = flag((upper >= 2 * body) & (lower <= 0.1 * rng) & (body > 0) & (C.shift() > df["EMA20"].shift()))
        df["Piercing_Line"] = flag(prev_bear & bull & (O < C.shift()) & (C > (O.shift() + C.shift()) / 2) & (C < O.shift()))
        df["Dark_Cloud_Cover"] = flag(prev_bull & bear & (O > C.shift()) & (C < (O.shift() + C.shift()) / 2) & (C > O.shift()))

        # 7. Pola grafik dari swing yang sudah sah (bukan perbandingan lilin ke-5 dan ke-10)
        sh, sl = confirmed_swings(H.values, L.values)
        hp, hi = _last_pivots(sh, n, SWING_WINDOW, 3)
        lp, li = _last_pivots(sl, n, SWING_WINDOW, 3)
        a, c = df["ATR"].values, C.values
        with np.errstate(invalid="ignore"):
            near = lambda x, y, k: np.abs(x - y) <= k * a
            recent = lambda pos, k: np.arange(n) - pos <= k
            df["Swing_High"] = flag(hi[:, 0] == np.arange(n) - SWING_WINDOW)  # 1 di lilin KONFIRMASI
            df["Swing_Low"] = flag(li[:, 0] == np.arange(n) - SWING_WINDOW)
            neck_lo = lambda k: np.nanmin(np.where((li > hi[:, [k]]) & (li < hi[:, [0]]), lp, np.inf), axis=1)
            neck_hi = lambda k: np.nanmax(np.where((hi > li[:, [k]]) & (hi < li[:, [0]]), hp, -np.inf), axis=1)
            df["Double_Top"] = flag(near(hp[:, 0], hp[:, 1], 0.5) & (c < neck_lo(1)) & np.isfinite(neck_lo(1)) & recent(hi[:, 0], 20))
            df["Double_Bottom"] = flag(near(lp[:, 0], lp[:, 1], 0.5) & (c > neck_hi(1)) & np.isfinite(neck_hi(1)) & recent(li[:, 0], 20))
            head_t = np.minimum(hp[:, 1] - hp[:, 0], hp[:, 1] - hp[:, 2]) > 0.5 * a
            head_b = np.minimum(lp[:, 0] - lp[:, 1], lp[:, 2] - lp[:, 1]) > 0.5 * a
            df["Head_Shoulders_Bear"] = flag(head_t & near(hp[:, 0], hp[:, 2], 1.0) & (c < neck_lo(2)) & np.isfinite(neck_lo(2)) & recent(hi[:, 0], 20))
            df["Head_Shoulders_Bull"] = flag(head_b & near(lp[:, 0], lp[:, 2], 1.0) & (c > neck_hi(2)) & np.isfinite(neck_hi(2)) & recent(li[:, 0], 20))
            dh, dl = (hp[:, 0] - hp[:, 1]) / a, (lp[:, 0] - lp[:, 1]) / a
            inside = (c <= hp[:, 0]) & (c >= lp[:, 0])
            flat = lambda x: np.abs(x) <= 0.25
            df["Triangle_Asc"] = flag(flat(dh) & (dl > 0.25) & inside)
            df["Triangle_Desc"] = flag((dh < -0.25) & flat(dl) & inside)
            df["Triangle_Sym"] = flag((dh < -0.25) & (dl > 0.25) & inside)
            df["Wedge_Falling"] = flag((dh < -0.25) & (dl < -0.25) & (dh < dl) & inside)
            df["Wedge_Rising"] = flag((dh > 0.25) & (dl > 0.25) & (dl > dh) & inside)
            leg = hp[:, 0] - lp[:, 0]
            # Retracement diukur dari ujung kaki TERAKHIR, jadi sama benarnya untuk kaki naik dan turun
            retr = np.where(hi[:, 0] > li[:, 0], hp[:, 0] - c, c - lp[:, 0]) / np.where(leg > EPS, leg, np.nan)
        df["Harmonic_Fib_Score"] = np.exp(-np.abs(np.clip(np.nan_to_num(retr, nan=2.0), 0, 2) - 0.618))
        pole = (C.shift(4) - C.shift(14)) / A
        tight = (H.rolling(4).max() - L.rolling(4).min()) < 1.5 * A
        df["Flag_Bull"], df["Flag_Bear"] = flag((pole > 2) & tight), flag((pole < -2) & tight)

        # 8. Waktu
        ix = df.index if isinstance(df.index, pd.DatetimeIndex) else (pd.DatetimeIndex(df["time"]) if "time" in df.columns else None)
        hour = ix.hour + ix.minute / 60.0 if ix is not None else np.zeros(n)
        df["Hour_Sin"], df["Hour_Cos"] = np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24)

        # 9. Makro: hanya kalau datanya asli. US10Y adalah imbal hasil (persen), jadi dipakai selisih poin.
        need = MODEL_FEATURES + ["ATR", "MACD_Hist"]
        if "DXY_Close" in df.columns:
            df["DXY_Mom5"] = df["DXY_Close"].pct_change(5, fill_method=None)
        if "US10Y_Close" in df.columns:
            df["US10Y_Mom5"] = df["US10Y_Close"].diff(5)
        if {"DXY_Mom5", "US10Y_Mom5"} & set(df.columns):
            z = lambda s: s / s.rolling(250, min_periods=50).std()
            parts = [-z(df[k]) for k in ("DXY_Mom5", "US10Y_Mom5") if k in df.columns]
            df["Macro_Pressure"] = sum(parts) / len(parts)  # > 0 = mendukung emas

        warm = np.arange(n) >= min(self.ema_slow, max(n - 1, 0))  # buang pemanasan EMA50
        return df[warm & df[need].notna().all(axis=1).values]
