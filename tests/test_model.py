import numpy as np
import pandas as pd
import pytest

from xauusd_quant.ml_model import XauMLModel, triple_barrier_labels


def _d(rows):
    return pd.DataFrame(rows, columns=["High", "Low", "Close"], index=pd.date_range("2026-01-01", periods=len(rows), freq="h")).assign(ATR=10.0)


def test_label_sama_dengan_simulasi_manual(feats):
    y, sp, H = triple_barrier_labels(feats, 1.5, 1.6, 24, 0.3), 0.3, 24
    h, l, c, a = (feats[k].to_numpy() for k in ("High", "Low", "Close", "ATR"))
    for i in range(0, len(feats) - H, 37):
        def menang(s):
            e = c[i] + sp if s > 0 else c[i]
            for j in range(i + 1, i + 1 + H):
                rugi = l[j] <= e - 1.5 * a[i] if s > 0 else h[j] + sp >= e + 1.5 * a[i]
                untung = h[j] >= e + 1.6 * a[i] if s > 0 else l[j] + sp <= e - 1.6 * a[i]
                if rugi or untung:
                    return untung and not rugi
            return False
        assert y.iloc[i] == (2 if menang(1) else 0 if menang(-1) else 1), i


def test_lilin_terakhir_tidak_diberi_label(feats):
    y = triple_barrier_labels(feats)
    assert y.iloc[-24:].isna().all() and y.iloc[:-24].notna().all()


def test_label_memuat_spread():
    d = _d([(100, 100, 100)] + [(116.1, 99, 100)] * 30)
    assert triple_barrier_labels(d, spread_usd=0.0).iloc[0] == 2
    assert triple_barrier_labels(d, spread_usd=0.3).iloc[0] == 1     # TP dari ask belum tersentuh


def test_walk_forward_tidak_melihat_masa_depan(feats):
    m = XauMLModel(model_dir="/tidak/ada", n_jobs=1)
    d = feats.iloc[:1100]
    a = m.walk_forward(d, 800, 100)
    rusak = d.copy()
    rusak.iloc[900:] = rusak.iloc[900:].sample(frac=1, random_state=0).to_numpy()
    b = m.walk_forward(rusak, 800, 100)
    pd.testing.assert_frame_equal(a.iloc[:100], b.iloc[:100])


def test_tidak_ada_keunggulan_di_harga_acak(feats, tmp_path):
    """Di harga acak, model yang jujur tidak boleh terlihat mengalahkan tebakan dasar secara berarti."""
    s = XauMLModel(model_dir=str(tmp_path), n_jobs=1).train(*XauMLModel(model_dir=str(tmp_path)).prepare_data(feats))
    assert s["Test_LogLoss"] > s["Baseline_LogLoss"] - 0.01


def test_simpan_muat_dan_lilin_belum_dilihat(feats, tmp_path):
    m = XauMLModel(model_dir=str(tmp_path), n_jobs=1)
    m.train(*m.prepare_data(feats.iloc[:1500]))
    n = XauMLModel(model_dir=str(tmp_path))
    assert n.is_trained and np.allclose(m.predict_proba(feats.tail(5)), n.predict_proba(feats.tail(5)))
    assert n.unseen(feats).index[0] >= feats.index[1500]
    assert not XauMLModel(model_dir=str(tmp_path), tp_mult=3.0).is_trained     # label lain = model lain


def test_ambang_minimal_titik_impas(tmp_path):
    m = XauMLModel(prob_threshold=0.10, model_dir=str(tmp_path))
    p = pd.DataFrame({"SELL": [0.3, 0.2], "NEUTRAL": [0.3, 0.3], "BUY": [0.4, 0.5]})
    assert m.signals_from_proba(p).tolist() == [0, 1]          # impas SL1,5/TP1,6 = 48,4%
