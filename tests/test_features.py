import numpy as np
import pandas as pd
import pytest

from xauusd_quant.features import MODEL_FEATURES, FeatureEngineer, atr, confirmed_swings, rsi


def test_tidak_mengintip_masa_depan(ohlc, feats):
    """Nilai di lilin t harus sama, baik data berhenti di t maupun berlanjut."""
    fe = FeatureEngineer()
    for i in (200, 555, 901, 1500, 2222):
        potong = fe.add_features(ohlc.iloc[:i + 1]).iloc[-1]
        penuh = feats.loc[ohlc.index[i]]
        pd.testing.assert_series_equal(potong, penuh, check_names=False, rtol=1e-9)


def test_rsi_batas():
    s = lambda x: pd.Series(np.asarray(x, float))
    assert rsi(s([5] * 50)).iloc[-1] == 50
    assert rsi(s(range(50))).iloc[-1] == pytest.approx(100)
    assert rsi(s(range(50, 0, -1))).iloc[-1] == pytest.approx(0)


def test_rsi_wilder_manual():
    c = np.random.default_rng(0).normal(0, 1, 300).cumsum() + 100
    up = dn = 0.0
    for d in np.diff(c):
        up, dn = up + (max(d, 0) - up) / 14, dn + (max(-d, 0) - dn) / 14
    assert rsi(pd.Series(c)).iloc[-1] == pytest.approx(100 * up / (up + dn))


def test_bollinger_simpangan_populasi(ohlc, feats):
    w = ohlc["Close"].iloc[-20:].to_numpy()
    assert feats["BB_Upper"].iloc[-1] == pytest.approx(w.mean() + 2 * np.sqrt(((w - w.mean()) ** 2).mean()))


def test_atr_sama_dengan_mt5(ohlc):
    x = ohlc.iloc[-15:]
    tr = [max(h - l, abs(h - p), abs(l - p)) for h, l, p in zip(x.High[1:], x.Low[1:], x.Close[:-1])]
    assert atr(ohlc).iloc[-1] == pytest.approx(np.mean(tr))


def test_swing_sah_setelah_tiga_lilin(feats, ohlc):
    sh, _ = confirmed_swings(ohlc.High.to_numpy(), ohlc.Low.to_numpy())
    tanda = set(np.flatnonzero(feats["Swing_High"].reindex(ohlc.index).fillna(0)))
    assert {j + 3 for j, _ in sh if 60 < j < 2990} <= tanda


def _lilin(rows):
    pad = [(100, 101, 99, 100)] * 60
    d = pd.DataFrame(pad + rows, columns=["Open", "High", "Low", "Close"], index=pd.date_range("2026-01-01", periods=60 + len(rows), freq="h"))
    return FeatureEngineer().add_features(d.astype(float)).iloc[-1]


def test_engulfing_butuh_lilin_lawan():
    assert _lilin([(101, 101.5, 98.5, 99), (98.8, 102, 98.5, 101.5)])["Engulf_Bull"] == 1
    assert _lilin([(99, 101.5, 98.5, 101), (98.8, 103, 98.5, 102)])["Engulf_Bull"] == 0   # lilin sebelumnya bullish


def test_retracement_dihitung_dari_kaki_terakhir():
    """Kaki turun 110 -> 100 lalu naik ke 106,18 = retracement 0,618, skornya harus 1."""
    c = np.r_[np.linspace(104, 104, 60), np.linspace(104, 110, 6), np.linspace(109, 100, 10), np.linspace(100.6, 106.18, 9)]
    d = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c}, index=pd.date_range("2026-01-01", periods=len(c), freq="h"))
    assert FeatureEngineer().add_features(d)["Harmonic_Fib_Score"].iloc[-1] == pytest.approx(1.0, abs=0.01)


def test_fitur_model_tidak_tergantung_harga_absolut(ohlc, feats):
    """Emas $1.300 dan $4.000 dengan bentuk yang sama harus memberi fitur yang sama."""
    k = FeatureEngineer().add_features(ohlc.assign(**{c: ohlc[c] / 3 for c in ("Open", "High", "Low", "Close")}))
    pd.testing.assert_frame_equal(k[MODEL_FEATURES], feats[MODEL_FEATURES], rtol=1e-6)


def test_makro_hanya_dari_data_asli(ohlc, feats):
    assert "Macro_Pressure" not in feats and not {"DXY_Mom5", "US10Y_Mom5"} & set(MODEL_FEATURES)
    dxy = 100 + np.arange(len(ohlc)) * 0.01 + np.random.default_rng(1).normal(0, 0.001, len(ohlc))
    assert (FeatureEngineer().add_features(ohlc.assign(DXY_Close=dxy))["Macro_Pressure"].dropna() < 0).all()   # dolar naik = tekanan ke emas
