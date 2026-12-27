"""Hasil walk-forward ML dipecah per periode. Semua periode memakai prediksi out-of-sample yang sama."""
import argparse

import pandas as pd

from xauusd_quant.backtester import XauBacktester
from xauusd_quant.data_loader import XauDataLoader
from xauusd_quant.features import FeatureEngineer
from xauusd_quant.ml_model import XauMLModel
from xauusd_quant.monte_carlo import MonteCarloEngine


def horizons(feats: pd.DataFrame, freq: str = "QS", threshold: float = 0.65, train_bars: int = 1500, step: int = 500, balance: float = 10000.0) -> pd.DataFrame:
    model = XauMLModel(prob_threshold=threshold)
    proba = model.walk_forward(feats, train_bars, step)
    te = feats.loc[proba.index].assign(Signal=model.signals_from_proba(proba))
    rows = []
    for start, d in te.groupby(pd.Grouper(freq=freq)):
        if len(d) < 50:
            continue
        trades, m = XauBacktester(initial_balance=balance, trailing=True).run_backtest(d)
        mc = MonteCarloEngine(balance).run_trade_bootstrapping(trades, 10000)
        rows.append({"Mulai": start.date(), "Lilin": len(d), "Trade": m["Total_Trades"], "Win_%": m["Win_Rate_%"], "PF": m["Profit_Factor"],
                     "Return_%": m["Total_Return_%"], "MaxDD_%": m["Max_Drawdown_%"], "Ruin_%": mc.get("Risk_of_Ruin_%", float("nan"))})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeframe", default="H1")
    ap.add_argument("--bars", type=int, default=10000)
    ap.add_argument("--freq", default="QS", help="MS = bulanan, QS = kuartalan, YS = tahunan")
    a = ap.parse_args()
    print(horizons(FeatureEngineer().add_features(XauDataLoader(timeframe=a.timeframe).fetch_data(count=a.bars)), a.freq).to_string(index=False))
