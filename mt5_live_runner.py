"""Satu putaran keputusan di MT5, memakai jalur yang sama dengan run_all.py."""
import argparse

from run_all import execute_pipeline, get_model

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="MT5 XAUUSD ML Auto Trader (satu putaran)")
    ap.add_argument("--threshold", type=float, default=0.65)
    ap.add_argument("--risk", type=float, default=0.01)
    ap.add_argument("--retrain", action="store_true")
    a = ap.parse_args()
    model = get_model(a.threshold, retrain=a.retrain)
    print(model.get_feature_importances().head(10).to_string(index=False))
    execute_pipeline(a.threshold, a.risk)
