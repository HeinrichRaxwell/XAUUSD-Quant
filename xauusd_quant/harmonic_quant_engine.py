"""Deteksi pola harmonik XABCD dan zona balik (PRZ)."""
import logging

import numpy as np
import pandas as pd

from xauusd_quant.features import atr, confirmed_swings
from xauusd_quant.monte_carlo import MonteCarloEngine, bar_step_seconds

logger = logging.getLogger(__name__)

# Rentang rasio per pola. `ad_xa`: kaki AD dibanding XA. `cd_xc`: khusus Cypher dan Shark, titik D diukur
# terhadap kaki XC, bukan XA. Rasio yang tidak berlaku untuk suatu pola tidak ditulis.
HARMONIC_SPECS = {
    "Gartley":   {"ab_xa": (0.618, 0.618), "bc_ab": (0.382, 0.886), "cd_bc": (1.130, 1.618), "ad_xa": (0.786, 0.786)},
    "Bat":       {"ab_xa": (0.382, 0.500), "bc_ab": (0.382, 0.886), "cd_bc": (1.618, 2.618), "ad_xa": (0.886, 0.886)},
    "Alt Bat":   {"ab_xa": (0.382, 0.382), "bc_ab": (0.382, 0.886), "cd_bc": (2.000, 3.618), "ad_xa": (1.130, 1.130)},
    "Butterfly": {"ab_xa": (0.786, 0.786), "bc_ab": (0.382, 0.886), "cd_bc": (1.618, 2.240), "ad_xa": (1.270, 1.410)},
    "Crab":      {"ab_xa": (0.382, 0.618), "bc_ab": (0.382, 0.886), "cd_bc": (2.618, 3.618), "ad_xa": (1.618, 1.618)},
    "Deep Crab": {"ab_xa": (0.886, 0.886), "bc_ab": (0.382, 0.886), "cd_bc": (2.000, 3.618), "ad_xa": (1.618, 1.618)},
    "Cypher":    {"ab_xa": (0.382, 0.618), "bc_ab": (1.130, 2.618), "xc_xa": (1.272, 1.414), "cd_xc": (0.786, 0.786)},
    "Shark":     {"ab_xa": (0.382, 0.618), "bc_ab": (1.130, 1.618), "cd_bc": (1.618, 2.240), "cd_xc": (0.886, 1.130)},
}


def detect_pivots(df: pd.DataFrame, left_bars: int = 3, right_bars: int = 3):
    """Swing high/low bergantian: (indeks, waktu, 'HIGH'|'LOW', harga). Pivot sah `right_bars` lilin sesudahnya."""
    if left_bars != right_bars:
        raise ValueError("left_bars dan right_bars harus sama")
    sh, sl = confirmed_swings(df["High"].to_numpy(float), df["Low"].to_numpy(float), right_bars)
    t = pd.to_datetime(df["time"] if "time" in df.columns else df.index)
    ts = lambda i: int(pd.Timestamp(t.iloc[i] if hasattr(t, "iloc") else t[i]).timestamp())
    raw = sorted([(i, ts(i), "HIGH", p) for i, p in sh] + [(i, ts(i), "LOW", p) for i, p in sl], key=lambda p: p[0])
    out = []
    for p in raw:
        if out and out[-1][2] == p[2]:
            if (p[3] > out[-1][3]) if p[2] == "HIGH" else (p[3] < out[-1][3]):
                out[-1] = p
        else:
            out.append(p)
    return out


def leg_ratios(x, a, b, c, d) -> dict:
    xa, ab, bc, cd, xc = abs(a - x), abs(b - a), abs(c - b), abs(d - c), abs(c - x)
    if min(xa, ab, bc, xc) < 1e-9:
        return {}
    return {"ab_xa": ab / xa, "bc_ab": bc / ab, "cd_bc": cd / bc, "ad_xa": abs(d - a) / xa, "xc_xa": xc / xa, "cd_xc": cd / xc}


def pattern_error(name: str, ratios: dict) -> float:
    """Selisih relatif terbesar dari rentang pola (0 = semua rasio di dalam rentang)."""
    err = 0.0
    for k, (lo, hi) in HARMONIC_SPECS[name].items():
        v = ratios[k]
        err = max(err, (lo - v) / lo if v < lo else (v - hi) / hi if v > hi else 0.0)
    return err


def validate_fib_ratios(pattern_name: str, ratios: dict, tolerance: float = 0.05) -> bool:
    return pattern_name in HARMONIC_SPECS and bool(ratios) and pattern_error(pattern_name, ratios) <= tolerance


def find_harmonic_pattern(df: pd.DataFrame, tolerance: float = 0.05, max_age_bars: int = 20):
    """Pola terbaru yang rasionya benar-benar cocok, atau None. Tidak pernah mengarang pola cadangan.

    Titik D paling tua `max_age_bars` lilin; lebih dari itu polanya sudah lewat.
    """
    piv = detect_pivots(df)
    for i in range(len(piv) - 5, -1, -1):
        p = piv[i:i + 5]
        age = len(df) - 1 - p[4][0]
        if age > max_age_bars:
            return None
        r = leg_ratios(*(q[3] for q in p))
        if not r:
            continue
        err, name = min((pattern_error(n, r), n) for n in HARMONIC_SPECS)
        if err <= tolerance:
            return {"pattern_name": name, "direction": "SELL" if p[4][2] == "HIGH" else "BUY",
                    "points": [{"label": l, "time": q[1], "price": round(q[3], 2)} for l, q in zip("XABCD", p)],
                    "ratios": {k: round(v, 3) for k, v in r.items()}, "fit_error_pct": round(100 * err, 2), "bars_since_d": age}
    return None


def calculate_prz(pattern: dict | None, df: pd.DataFrame, atr_period: int = 14, direction: str = "BUY") -> dict:
    """PRZ = irisan proyeksi D dari tiap rasio pola. Entry memakai harga SEKARANG; titik D sudah lewat."""
    if df.empty or "Close" not in df.columns:
        return {}
    price = float(df["Close"].iloc[-1])
    a = float(df["ATR"].iloc[-1]) if "ATR" in df.columns else float(atr(df, atr_period).iloc[-1])
    if not np.isfinite(a) or a <= 0:
        return {}
    if pattern:
        direction = pattern["direction"]
        X, A, B, C, D = (p["price"] for p in pattern["points"])
        s = 1.0 if direction == "BUY" else -1.0          # BUY: D di bawah A dan C
        spec, bands = HARMONIC_SPECS[pattern["pattern_name"]], []
        for key, origin, leg in (("ad_xa", A, abs(A - X)), ("cd_bc", C, abs(C - B)), ("cd_xc", C, abs(C - X))):
            if key in spec:
                bands.append(sorted(origin - s * k * leg for k in spec[key]))
        lo, hi = max(b[0] for b in bands), min(b[1] for b in bands)
        if lo > hi:                                       # tidak beririsan persis: ambil celah di antaranya
            lo, hi = hi, lo
        lo, hi = min(lo, D), max(hi, D)
    else:
        lo, hi = (float(df["Low"].tail(20).min()), None) if direction == "BUY" else (None, float(df["High"].tail(20).max()))
        lo, hi = (lo, lo + 0.5 * a) if hi is None else (hi - 0.5 * a, hi)
    s = 1.0 if direction == "BUY" else -1.0
    lv = lambda k: round(price + s * k * a, 2)
    return {"close": round(price, 2), "entry": round(price, 2), "sl": lv(-1.5), "tp": lv(1.6), "prz_tp1": lv(1.5), "prz_tp2": lv(2.5),
            "prz_tp3": lv(4.0), "prz_sl": lv(-1.5), "monte_target": round(price, 2), "zone_label": "DEMAND ZONE" if s > 0 else "SUPPLY ZONE",
            "zone_top": round(hi, 2), "zone_bottom": round(lo, 2), "prz_band_top": round(hi, 2), "prz_band_bottom": round(lo, 2)}


def draw_monte_carlo_projection(df: pd.DataFrame, forecast_bars: int = 10, num_simulations: int = 1) -> list:
    """Median GBM (S0*exp(mu*t)) di waktu lilin yang benar, dari lilin terakhir sampai `forecast_bars` ke depan."""
    if df.empty or "Close" not in df.columns or len(df) < 3:
        return []
    mc = MonteCarloEngine().run_price_monte_carlo(df, forecast_bars, max(num_simulations, 1))
    s0, growth = mc["S0_Current"], np.log(mc["P50_Price"] / mc["S0_Current"]) / forecast_bars
    t = pd.to_datetime(df["time"]) if "time" in df.columns else df.index
    last, step = int(pd.Timestamp(t.iloc[-1] if hasattr(t, "iloc") else t[-1]).timestamp()), bar_step_seconds(t)
    ks = sorted({0, *np.linspace(0, forecast_bars, 6).round().astype(int).tolist()})
    return [{"time": last + int(k) * step, "price": round(float(s0 * np.exp(growth * k)), 2)} for k in ks]
