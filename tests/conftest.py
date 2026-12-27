import os
import sys

os.environ.setdefault("OMP_NUM_THREADS", "1")  # LightGBM multi-thread melambat parah kalau CPU sedang sibuk

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="session")
def ohlc():
    """Harga acak ala emas H1: tidak punya keunggulan apa pun."""
    rng = np.random.default_rng(7)
    n = 3000
    c = 4000 * np.exp(np.cumsum(rng.normal(0, 0.0025, n)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + rng.exponential(3, n)
    l = np.minimum(o, c) - rng.exponential(3, n)
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": 100}, index=pd.date_range("2026-01-01", periods=n, freq="h", name="time"))


@pytest.fixture(scope="session")
def feats(ohlc):
    from xauusd_quant.features import FeatureEngineer
    return FeatureEngineer().add_features(ohlc)
