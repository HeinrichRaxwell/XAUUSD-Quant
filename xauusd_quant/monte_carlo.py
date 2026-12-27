import logging
import math

import numpy as np
import pandas as pd

from xauusd_quant.metrics import max_drawdown_pct  # noqa: F401

logger = logging.getLogger(__name__)


def bar_step_seconds(index) -> int:
    """Lebar lilin = median selisih waktu, jadi jeda akhir pekan tidak ikut terhitung."""
    t = pd.DatetimeIndex(pd.to_datetime(index))
    return int(pd.Series(t).diff().median().total_seconds()) if len(t) > 1 else 3600


class MonteCarloEngine:
    """Dua simulasi terpisah: bootstrap hasil trade (risiko akun) dan jalur harga GBM (sebaran harga)."""

    def __init__(self, initial_balance: float = 10000.0, ruin_threshold_pct: float = 30.0, seed: int = 42):
        self.initial_balance = float(initial_balance)
        self.ruin_threshold_pct = ruin_threshold_pct
        self.ruin_balance = self.initial_balance * (1.0 - ruin_threshold_pct / 100.0)
        self.seed = seed

    # ---------------------------------------------------------------- akun
    def run_trade_bootstrapping(self, trades_df: pd.DataFrame, num_simulations: int = 2000,
                                noise_std_pct: float = 0.0, block: int = 5) -> dict:
        """Mengacak ulang return trade (dengan pengembalian, per blok supaya rentetan rugi tetap ada).

        Butuh kolom PnL_Pct (persen dari saldo). PnL_USD saja juga bisa: dibagi saldo sebelum trade.
        Kembalian {} kalau tidak ada trade: TIDAK ADA angka risiko, bukan risiko nol.
        """
        if trades_df.empty:
            return {}
        if "PnL_Pct" in trades_df.columns:
            r = trades_df["PnL_Pct"].to_numpy(float) / 100.0
        elif "PnL_USD" in trades_df.columns:
            p = trades_df["PnL_USD"].to_numpy(float)
            r = p / (self.initial_balance + np.r_[0.0, np.cumsum(p)[:-1]])
        else:
            raise ValueError("trades_df harus punya kolom PnL_Pct atau PnL_USD")

        rng, n = np.random.default_rng(self.seed), len(r)
        block = max(1, min(block, n))
        starts = rng.integers(0, n, size=(num_simulations, math.ceil(n / block)))
        idx = ((starts[:, :, None] + np.arange(block)) % n).reshape(num_simulations, -1)[:, :n]
        sim = r[idx] + (rng.normal(0.0, noise_std_pct / 100.0, idx.shape) if noise_std_pct > 0 else 0.0)
        paths = np.empty((num_simulations, n + 1))
        paths[:, 0] = self.initial_balance
        paths[:, 1:] = self.initial_balance * np.cumprod(np.maximum(1.0 + sim, 0.0), axis=1)

        peak = np.maximum.accumulate(paths, axis=1)      # puncak memuat saldo awal
        dd = ((peak - paths) / peak).max(axis=1) * 100.0
        final = paths[:, -1]
        p5 = np.percentile(final / self.initial_balance - 1.0, 5) * 100.0
        m = {"Simulations_Run": num_simulations,
             "Risk_of_Ruin_%": round(float((paths.min(axis=1) <= self.ruin_balance).mean() * 100), 2),
             "VaR_95_%": round(float(max(0.0, -p5)), 2),            # rugi, tidak pernah negatif
             "Prob_Loss_%": round(float((final < self.initial_balance).mean() * 100), 2),
             "Median_Final_Balance": round(float(np.median(final)), 2),
             "Max_Drawdown_P95_%": round(float(np.percentile(dd, 95)), 2),
             "Max_Drawdown_Median_%": round(float(np.median(dd)), 2)}
        return {**m, "Metrics": m, "Equity_Paths": paths, "Equity_Curves": paths,
                "Percentiles": {f"P{q}": np.percentile(paths, q, axis=0) for q in (5, 25, 50, 75, 95)}}

    # ---------------------------------------------------------------- harga
    def run_price_monte_carlo(self, df: pd.DataFrame, forecast_bars: int = 10, num_simulations: int = 10000,
                              lookback: int = 100) -> dict:
        """GBM: ln(S_T/S_0) ~ N(mu*T, sigma^2*T), mu dan sigma dari log-return `lookback` lilin terakhir.

        mu sudah rata-rata LOG-return, jadi tidak dikurangi 0,5*sigma^2 lagi. Arah = tanda mu, dihitung pasti,
        tidak dari hasil acak. Drift_T_Stat menunjukkan seberapa kuat arah itu; |t| < 2 berarti belum bisa
        dibedakan dari nol, dan itu keadaan yang biasa.
        """
        if df.empty or "Close" not in df.columns or len(df) < 3:
            raise ValueError("Data harga tidak cukup untuk Monte Carlo")
        c = df["Close"].to_numpy(float)
        s0, lr = c[-1], np.diff(np.log(c[-lookback - 1:]))
        mu, sigma = float(lr.mean()), float(lr.std(ddof=1))
        stamp = df["time"].iloc[-1] if "time" in df.columns else df.index[-1]
        seed = int(pd.Timestamp(stamp).timestamp()) if not isinstance(stamp, (int, np.integer)) else int(stamp)
        z = np.random.default_rng(seed).standard_normal((num_simulations, forecast_bars))
        paths = np.empty((num_simulations, forecast_bars + 1))
        paths[:, 0] = s0
        paths[:, 1:] = s0 * np.exp(np.cumsum(mu + sigma * z, axis=1))
        T, sd = forecast_bars, sigma * math.sqrt(forecast_bars)
        q = lambda k: round(float(s0 * math.exp(mu * T + k * sd)), 2)   # kuantil pasti lognormal
        phi = 0.5 * (1.0 + math.erf(mu * T / (sd * math.sqrt(2)))) if sd > 0 else float(mu >= 0)
        return {"S0_Current": float(s0), "P10_Price": q(-1.2815515655), "P50_Price": q(0.0), "P90_Price": q(1.2815515655),
                "Drift_Direction": "BUY" if mu >= 0 else "SELL", "Prob_Up_%": round(100 * phi, 1),
                "Drift_T_Stat": round(mu / sigma * math.sqrt(len(lr)), 2) if sigma > 0 else 0.0,
                "Price_Paths": paths}

    def generate_stochastic_price_paths(self, initial_price: float = 2000.0, num_days: int = 252, num_paths: int = 100,
                                        annual_drift: float = 0.06, annual_volatility: float = 0.18,
                                        jump_lambda: float = 12, jump_std: float = 0.02, jump_mean: float = 0.0) -> np.ndarray:
        """Merton jump-diffusion. Drift dikompensasi supaya E[S_T] = S_0 * exp(annual_drift * T)."""
        rng, dt = np.random.default_rng(self.seed), 1.0 / 252.0
        k = math.exp(jump_mean + 0.5 * jump_std ** 2) - 1.0
        z = rng.standard_normal((num_paths, num_days))
        jumps = rng.poisson(jump_lambda * dt, (num_paths, num_days))
        # jumlah N lompatan normal punya simpangan baku sqrt(N)*jump_std, bukan N*jump_std
        jump = jump_mean * jumps + jump_std * np.sqrt(jumps) * rng.standard_normal((num_paths, num_days))
        x = (annual_drift - 0.5 * annual_volatility ** 2 - jump_lambda * k) * dt + annual_volatility * math.sqrt(dt) * z + jump
        return np.c_[np.full(num_paths, float(initial_price)), initial_price * np.exp(np.cumsum(x, axis=1))]
