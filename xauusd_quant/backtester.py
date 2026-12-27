import logging
import numpy as np
import pandas as pd

from xauusd_quant.metrics import daily_sharpe, max_drawdown_pct, profit_factor, t_stat
from xauusd_quant.monte_carlo import MonteCarloEngine  # noqa: F401  (satu mesin Monte Carlo untuk semua pemanggil)
from xauusd_quant.risk import lot_for_risk, ratchet_stop

logger = logging.getLogger(__name__)


class XauBacktester:
    """Backtest lilin OHLC (harga bid, seperti lilin MT5).

    - Sinyal lilin t dieksekusi di harga BUKA lilin t+1.
    - BUY masuk di ask (bid + spread) dan keluar di bid; SELL sebaliknya.
    - Slippage selalu merugikan, dan acaknya memakai seed supaya hasil bisa diulang.
    - Lilin yang dibuka melewati SL diisi di harga buka, bukan di harga SL.
    - SL dan TP tersentuh di lilin yang sama dihitung SL (asumsi terburuk).
    - Equity memuat posisi yang masih mengambang, jadi drawdown tidak terlalu kecil.
    """

    def __init__(self, initial_balance: float = 10000.0, risk_per_trade: float = 0.01,
                 atr_multiplier_sl: float = 1.5, atr_multiplier_tp: float = 1.6,
                 spread_usd: float = 0.30, slippage_std_usd: float = 0.10,
                 contract_size: float = 100.0, min_lot: float = 0.01, lot_step: float = 0.01,
                 max_risk_per_trade: float = 0.03, trailing: bool = False, max_bars: int = 0, seed: int = 42):
        self.initial_balance = float(initial_balance)
        self.risk_per_trade = risk_per_trade
        self.atr_multiplier_sl = atr_multiplier_sl
        self.atr_multiplier_tp = atr_multiplier_tp
        self.spread_usd = spread_usd
        self.slippage_std_usd = slippage_std_usd
        self.contract_size = contract_size
        self.min_lot = min_lot
        self.lot_step = lot_step
        self.max_risk_per_trade = max_risk_per_trade
        self.trailing = trailing
        self.max_bars = max_bars
        self.seed = seed

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aturan dasar EMA20/50 + RSI. Tidak dipakai kalau kolom Signal sudah ada."""
        df = df.copy()
        up, r = df["EMA20"] > df["EMA50"], df["RSI"]
        df["Signal"] = np.where(up & (r > 50) & (r < 70), 1, np.where(~up & (r > 30) & (r < 50), -1, 0))
        return df

    def run_backtest(self, df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
        if "Signal" not in df.columns:
            df = self.generate_signals(df)
        rng = np.random.default_rng(self.seed)
        o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
        atr, sig = df["ATR"].to_numpy(float), df["Signal"].to_numpy(int)
        spread = df["Spread"].to_numpy(float) if "Spread" in df.columns else np.full(len(df), self.spread_usd)
        slip = lambda: abs(rng.normal(0.0, self.slippage_std_usd)) if self.slippage_std_usd > 0 else 0.0

        balance, skipped, pos, trades = self.initial_balance, 0, None, []
        equity = np.empty(len(df))

        def close(i, price, reason):
            nonlocal balance, pos
            gross = pos["side"] * (price - pos["entry"])
            pnl = gross * pos["lot"] * self.contract_size
            trades.append({"Entry_Time": pos["time"], "Exit_Time": df.index[i], "Type": "LONG" if pos["side"] > 0 else "SHORT",
                           "Entry_Price": pos["entry"], "Exit_Price": price, "Lot": pos["lot"], "PnL_USD": pnl,
                           "PnL_Pct": 100.0 * pnl / balance, "R": gross / pos["risk"], "Balance": balance + pnl, "Exit_Reason": reason})
            balance += pnl
            pos = None

        for i in range(len(df)):
            ask = spread[i]
            if pos is None and i > 0 and sig[i - 1] != 0 and np.isfinite(atr[i - 1]) and atr[i - 1] > 0:
                side, dist = int(np.sign(sig[i - 1])), atr[i - 1] * self.atr_multiplier_sl
                lot = lot_for_risk(balance, self.risk_per_trade, dist, self.contract_size, self.min_lot, self.lot_step,
                                   max_risk_pct=self.max_risk_per_trade)
                if lot <= 0:
                    skipped += 1
                else:
                    entry = o[i] + ask + slip() if side > 0 else o[i] - slip()
                    pos = dict(side=side, entry=entry, sl=entry - side * dist, tp=entry + side * atr[i - 1] * self.atr_multiplier_tp,
                               lot=lot, risk=dist, time=df.index[i], bar=i)
            if pos is not None:
                s, off = pos["side"], (0.0 if pos["side"] > 0 else ask)   # SELL ditutup di ask
                op, worst, best = o[i] + off, (l[i] if s > 0 else h[i]) + off, (h[i] if s > 0 else l[i]) + off
                if i > pos["bar"] and s * (op - pos["sl"]) <= 0:
                    close(i, op - s * slip(), "SL_GAP")
                elif self.max_bars and i - pos["bar"] >= self.max_bars:
                    close(i, op - s * slip(), "TIME")
                elif s * (worst - pos["sl"]) <= 0:
                    close(i, pos["sl"] - s * slip(), "SL")
                elif s * (best - pos["tp"]) >= 0:
                    close(i, pos["tp"], "TP")
                elif self.trailing:
                    new = ratchet_stop(s > 0, pos["entry"], c[i] + off, pos["sl"])
                    pos["sl"] = new if new is not None else pos["sl"]
            if pos is not None and i == len(df) - 1:
                close(i, c[i] + (0.0 if pos["side"] > 0 else ask), "END")
            floating = 0.0 if pos is None else pos["side"] * (c[i] + (0.0 if pos["side"] > 0 else ask) - pos["entry"]) * pos["lot"] * self.contract_size
            equity[i] = balance + floating
            if equity[i] <= 0:
                logger.warning("[Backtest] Akun habis di %s", df.index[i])
                if pos is not None:
                    close(i, c[i] + (0.0 if pos["side"] > 0 else ask), "STOP_OUT")
                equity[i:] = max(balance, 0.0)
                break

        trades_df = pd.DataFrame(trades)
        return trades_df, self._calculate_metrics(trades_df, pd.Series(equity, index=df.index), skipped)

    def _calculate_metrics(self, trades_df: pd.DataFrame, equity: pd.Series, skipped: int = 0) -> dict:
        base = {"Total_Trades": 0, "Win_Rate_%": 0.0, "Profit_Factor": 0.0, "Expectancy_R": 0.0, "T_Stat_R": 0.0, "Total_Return_%": 0.0,
                "Max_Drawdown_%": 0.0, "Sharpe_Ratio": 0.0, "Final_Balance": round(self.initial_balance, 2),
                "Skipped_Lot_Too_Risky": skipped, "Equity_Curve": [self.initial_balance]}
        if trades_df.empty:
            return base
        curve = np.r_[self.initial_balance, equity.to_numpy()]
        final = float(trades_df["Balance"].iloc[-1])
        sharpe = daily_sharpe(equity, self.initial_balance) if isinstance(equity.index, pd.DatetimeIndex) else float("nan")
        base.update({"Total_Trades": len(trades_df), "Win_Rate_%": round(float((trades_df["PnL_USD"] > 0).mean() * 100), 2),
                     "Profit_Factor": round(profit_factor(trades_df["PnL_USD"]), 2), "Expectancy_R": round(float(trades_df["R"].mean()), 3),
                     "T_Stat_R": round(t_stat(trades_df["R"]), 2), "Total_Return_%": round((final / self.initial_balance - 1) * 100, 2),
                     "Max_Drawdown_%": round(max_drawdown_pct(curve), 2), "Sharpe_Ratio": round(sharpe, 2),
                     "Final_Balance": round(final, 2), "Equity_Curve": curve.tolist()})
        return base
