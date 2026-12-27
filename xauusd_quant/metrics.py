"""Statistik hasil trading, satu rumus untuk backtester, dashboard, dan laporan."""
import numpy as np
import pandas as pd

TRADING_DAYS = 252


def profit_factor(pnl) -> float:
    p = np.asarray(pnl, dtype=float)
    gain, loss = p[p > 0].sum(), -p[p < 0].sum()
    return float(gain / loss) if loss > 0 else (float("inf") if gain > 0 else 0.0)


def max_drawdown_pct(equity) -> float:
    """Penurunan terbesar dari puncak. `equity` harus memuat saldo awal sebagai titik pertama."""
    e = np.asarray(equity, dtype=float)
    if len(e) == 0:
        return 0.0
    peak = np.maximum.accumulate(e)
    return float(np.max((peak - e) / np.where(peak > 0, peak, np.nan)) * 100.0)


def daily_sharpe(equity: pd.Series, start_equity: float | None = None) -> float:
    """Sharpe tahunan dari return HARIAN (hari kerja), jadi tidak tergantung timeframe lilin."""
    if len(equity) < 2:
        return 0.0
    d = equity.groupby(equity.index.normalize()).last()
    d = d.reindex(pd.date_range(d.index[0], d.index[-1], freq="B").union(d.index)).ffill()
    if start_equity is not None:
        d = pd.concat([pd.Series([float(start_equity)], index=[d.index[0] - pd.Timedelta(days=1)]), d])
    r = d.pct_change().dropna()
    return float(r.mean() / r.std(ddof=1) * np.sqrt(TRADING_DAYS)) if len(r) > 1 and r.std(ddof=1) > 1e-15 else 0.0


def closed_trade_stats(pnls, times, balance_now: float) -> dict:
    """KPI dari trade yang sudah tutup di akun. Saldo awal = saldo sekarang dikurangi semua PnL-nya."""
    p = np.asarray(pnls, dtype=float)
    start = float(balance_now) - p.sum()
    eq = start + np.cumsum(p)
    if len(p) == 0:
        return dict(start_balance=start, equity=eq, win_rate_pct=0.0, profit_factor=0.0, net_pnl=0.0, max_drawdown_pct=0.0, sharpe_ratio=0.0)
    s = pd.Series(eq, index=pd.to_datetime(np.asarray(times), unit="s"))
    return dict(start_balance=start, equity=eq, win_rate_pct=float((p > 0).mean() * 100), profit_factor=profit_factor(p),
                net_pnl=float(p.sum()), max_drawdown_pct=max_drawdown_pct(np.r_[start, eq]),
                sharpe_ratio=daily_sharpe(s, start) if start > 0 else 0.0)


def t_stat(r) -> float:
    r = np.asarray(r, dtype=float)
    return float(r.mean() / r.std(ddof=1) * np.sqrt(len(r))) if len(r) > 1 and r.std(ddof=1) > 0 else 0.0
