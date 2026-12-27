"""Backtest walk-forward: model selalu dilatih di masa lalu dan diukur di lilin sesudahnya."""
import argparse
import os

from xauusd_quant.backtester import XauBacktester
from xauusd_quant.data_loader import XauDataLoader
from xauusd_quant.features import FeatureEngineer
from xauusd_quant.ml_model import XauMLModel
from xauusd_quant.monte_carlo import MonteCarloEngine
from xauusd_quant.reporter import QuantReporter


def main():
    ap = argparse.ArgumentParser(description="XAUUSD Quant Strategy & Monte Carlo Simulator")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--timeframe", default="H1", choices=["M15", "M30", "H1", "H4", "D1"])
    ap.add_argument("--bars", type=int, default=10000)
    ap.add_argument("--train-bars", type=int, default=1500)
    ap.add_argument("--step", type=int, default=500)
    ap.add_argument("--strategy", choices=["rule", "ml"], default="ml")
    ap.add_argument("--threshold", type=float, default=0.65)
    ap.add_argument("--balance", type=float, default=10000.0)
    ap.add_argument("--simulations", type=int, default=10000)
    ap.add_argument("--ruin-threshold", type=float, default=30.0)
    a = ap.parse_args()

    feats = FeatureEngineer().add_features(XauDataLoader(timeframe=a.timeframe).fetch_data(a.symbol, a.bars))
    print(f"[+] {len(feats)} lilin {a.timeframe}: {feats.index[0]} -> {feats.index[-1]}")
    if a.strategy == "ml":
        model = XauMLModel(prob_threshold=a.threshold)
        proba = model.walk_forward(feats, a.train_bars, a.step)
        if proba.empty:
            raise SystemExit(f"Butuh lebih dari {a.train_bars} lilin, yang ada {len(feats)}.")
        feats = feats.loc[proba.index].assign(Signal=model.signals_from_proba(proba))
        print(f"[+] Bagian out-of-sample: {feats.index[0]} -> {feats.index[-1]}")
    trades, metrics = XauBacktester(initial_balance=a.balance, trailing=a.strategy == "ml").run_backtest(feats)
    mc = MonteCarloEngine(a.balance, a.ruin_threshold).run_trade_bootstrapping(trades, a.simulations)
    rep = QuantReporter(output_dir="output")
    rep.print_summary({k: v for k, v in metrics.items() if k != "Equity_Curve"}, mc.get("Metrics", {}))
    path = rep.plot_monte_carlo_results(mc)
    if path:
        print(f"[OK] Grafik: {os.path.abspath(path)}")


if __name__ == "__main__":
    main()
