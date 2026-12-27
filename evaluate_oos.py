"""Bandingkan tiga susunan di data out-of-sample yang sama (walk-forward)."""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from xauusd_quant.backtester import XauBacktester
from xauusd_quant.data_loader import XauDataLoader
from xauusd_quant.features import FeatureEngineer
from xauusd_quant.ml_model import XauMLModel
from xauusd_quant.monte_carlo import MonteCarloEngine

ROWS = ["Total_Trades", "Win_Rate_%", "Profit_Factor", "Expectancy_R", "T_Stat_R", "Total_Return_%", "Max_Drawdown_%", "Sharpe_Ratio", "Risk_of_Ruin_%"]


def evaluate(feats: pd.DataFrame, train_bars: int = 1500, step: int = 500, threshold: float = 0.65, balance: float = 10000.0) -> dict:
    model = XauMLModel(prob_threshold=threshold)
    proba = model.walk_forward(feats, train_bars, step)
    te, sig = feats.loc[proba.index], model.signals_from_proba(proba)
    trend = np.where((te["Close"] > te["EMA50"]) & (te["ADX14"] >= 20), 1, np.where((te["Close"] < te["EMA50"]) & (te["ADX14"] >= 20), -1, 0))
    setups = {"A: aturan EMA+RSI": (None, dict(atr_multiplier_tp=3.0)), "B: ML": (sig, dict(trailing=True)), "C: ML + tren ADX": (sig.where(sig == trend, 0), dict(trailing=True))}
    out = {}
    for name, (s, kw) in setups.items():
        trades, m = XauBacktester(initial_balance=balance, **kw).run_backtest(te if s is None else te.assign(Signal=s))
        out[name] = {**m, "Risk_of_Ruin_%": MonteCarloEngine(balance).run_trade_bootstrapping(trades).get("Risk_of_Ruin_%", float("nan"))}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeframe", default="H1")
    ap.add_argument("--bars", type=int, default=10000)
    a = ap.parse_args()
    res = evaluate(FeatureEngineer().add_features(XauDataLoader(timeframe=a.timeframe).fetch_data(count=a.bars)))
    print(pd.DataFrame(res).loc[ROWS].to_string())
    fig, ax = plt.subplots(figsize=(10, 5))
    for name, m in res.items():
        ax.plot(m["Equity_Curve"], label=name)
    ax.set(title=f"Equity out-of-sample, walk-forward ({a.timeframe})", xlabel="Lilin", ylabel="Saldo ($)")
    ax.legend(); ax.grid(alpha=0.3)
    os.makedirs("output", exist_ok=True)
    plt.savefig("output/oos_comparison_report.png", dpi=150)
