import numpy as np
import pandas as pd
import pytest

from xauusd_quant.backtester import XauBacktester
from xauusd_quant.metrics import closed_trade_stats, daily_sharpe, max_drawdown_pct
from xauusd_quant.monte_carlo import MonteCarloEngine
from xauusd_quant.risk import breakeven_probability, lot_for_risk, ratchet_stop


def bt(rows, sig, **kw):
    d = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=pd.date_range("2026-01-05", periods=len(rows), freq="h")).astype(float)
    d["ATR"], d["Signal"] = 10.0, sig + [0] * (len(rows) - len(sig))
    return XauBacktester(**{**dict(initial_balance=10000, spread_usd=0.3, slippage_std_usd=0), **kw}).run_backtest(d)


def test_buy_masuk_di_ask_lilin_berikutnya():
    t, _ = bt([(100, 101, 99, 100), (102, 103, 101, 102), (102, 120, 101, 119)], [1])
    assert t.Entry_Price[0] == pytest.approx(102.3) and t.Exit_Price[0] == pytest.approx(118.3) and t.Exit_Reason[0] == "TP"


def test_sell_keluar_di_ask():
    t, _ = bt([(100, 101, 99, 100), (100, 101, 99, 100), (100, 114.8, 99, 110)], [-1])
    assert t.Exit_Reason[0] == "SL" and t.R[0] == pytest.approx(-1)     # bid 114,8 + spread 0,3 >= SL 115
    t, _ = bt([(100, 101, 99, 100), (100, 101, 99, 100), (100, 101, 83.8, 90), (90, 91, 89, 90)], [-1])
    assert t.Exit_Reason[0] == "END"                                    # ask 84,1 belum menyentuh TP 84


def test_gap_lewat_sl_diisi_di_harga_buka():
    t, _ = bt([(100, 101, 99, 100), (100, 101, 99, 100), (70, 71, 69, 70)], [1])
    assert t.Exit_Reason[0] == "SL_GAP" and t.Exit_Price[0] == 70 and t.R[0] < -2


def test_hasil_bisa_diulang(feats):
    a, b = (XauBacktester(seed=1).run_backtest(feats)[1]["Total_Return_%"] for _ in range(2))
    assert a == b


def test_drawdown_memuat_posisi_mengambang():
    _, m = bt([(100, 101, 99, 100), (100, 101, 99, 100), (100, 100, 86, 86), (86, 117, 86, 116.5)], [1], risk_per_trade=0.02)
    assert m["Total_Trades"] == 1 and m["Total_Return_%"] > 0 and m["Max_Drawdown_%"] > 1


def test_saldo_kecil_tidak_dipaksa_lot_minimum():
    t, m = bt([(100, 101, 99, 100), (100, 101, 99, 100)], [1], initial_balance=70)
    assert t.empty and m["Skipped_Lot_Too_Risky"] == 1


@pytest.mark.parametrize("bal,risk,sl,val,harap", [
    (10000, .01, 10, 100, 0.10), (10000, .01, 11, 100, 0.09),       # dibulatkan ke bawah
    (75, .01, 25, 100, 0.0),                                         # $75 Standard: 0.01 lot = 33% saldo, jangan masuk
    (3000, .01, 25, 100, 0.01),                                      # 3.000 cent: 0.01 lot = 25 cent, 0,8%
    (0, .01, 10, 100, 0.0)])
def test_ukuran_lot(bal, risk, sl, val, harap):
    assert lot_for_risk(bal, risk, sl, val) == pytest.approx(harap)


def test_tangga_sl():
    f = lambda *a: ratchet_stop(*a)
    assert f(True, 4000, 4004.9, 3980) is None
    assert f(True, 4000, 4005, 3980) == 4002.5 and f(False, 4000, 3990, 4020) == 3993
    assert f(True, 4000, 4015, 3980) == 4012
    assert f(True, 4000, 4006, 4007) is None                         # tidak pernah mundur
    assert f(True, 4000, 4015, 3980, 5) == 4010                      # jarak minimum broker


def test_titik_impas():
    p = breakeven_probability(1.5, 1.6)
    assert p * 1.6 - (1 - p) * 1.5 == pytest.approx(0)


def test_sharpe_tidak_tergantung_timeframe():
    ix = pd.date_range("2026-01-01", periods=24 * 400, freq="h")
    e = pd.Series(10000 * np.exp(np.cumsum(np.random.default_rng(3).normal(2e-5, 1e-3, len(ix)))), index=ix)
    assert daily_sharpe(e) == pytest.approx(daily_sharpe(e.iloc[3::4]), abs=0.05)


def test_drawdown_memuat_saldo_awal():
    assert max_drawdown_pct([100, 90]) == pytest.approx(10)
    s = closed_trade_stats([-10.0, 5.0], [1.7e9, 1.7e9 + 9e4], 95.0)
    assert s["start_balance"] == 100 and list(s["equity"]) == [90, 95] and s["max_drawdown_pct"] == pytest.approx(10)


def test_bootstrap():
    mc = MonteCarloEngine(100)
    r = mc.run_trade_bootstrapping(pd.DataFrame({"PnL_Pct": [-10.0]}), 50)
    assert r["Max_Drawdown_P95_%"] == 10 and r["VaR_95_%"] == 10 and r["Prob_Loss_%"] == 100
    assert mc.run_trade_bootstrapping(pd.DataFrame({"PnL_Pct": [2.0, 3.0]}), 50)["VaR_95_%"] == 0
    assert mc.run_trade_bootstrapping(pd.DataFrame({"PnL_USD": [-40.0]}), 50)["Risk_of_Ruin_%"] == 100
    assert mc.run_trade_bootstrapping(pd.DataFrame()) == {}


def test_gbm_kuantil_dan_arah():
    c = 100 * np.exp(np.cumsum(np.r_[0, np.random.default_rng(0).normal(5e-4, .02, 100)]))
    d = pd.DataFrame({"Close": c}, index=pd.date_range("2026-01-01", periods=101, freq="h"))
    r = MonteCarloEngine().run_price_monte_carlo(d, 10, 200000)
    mu = np.log(c[-1] / c[0]) / 100
    assert r["P50_Price"] == pytest.approx(c[-1] * np.exp(10 * mu), abs=0.01) and r["Drift_Direction"] == ("BUY" if mu >= 0 else "SELL")
    for q in (10, 50, 90):
        assert np.percentile(r["Price_Paths"][:, -1], q) == pytest.approx(r[f"P{q}_Price"], rel=0.002)


def test_jump_diffusion_rata_rata_benar():
    p = MonteCarloEngine().generate_stochastic_price_paths(2000, 252, 60000, .06, .18, 120, .02)
    assert p[:, -1].mean() == pytest.approx(2000 * np.exp(.06), rel=0.01)
    assert np.log(p[:, -1] / 2000).std() == pytest.approx(np.sqrt(.18 ** 2 + 120 * .02 ** 2), rel=0.02)
