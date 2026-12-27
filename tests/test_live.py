import sys

import numpy as np
import pandas as pd
import pytest

import fake_mt5 as fm


@pytest.fixture
def mt5(ohlc, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "MetaTrader5", fm)
    monkeypatch.chdir(tmp_path)
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    fm.reset(ohlc)
    return fm


@pytest.fixture
def bridge(mt5):
    from xauusd_quant.mt5_bridge import MT5Bridge
    return MT5Bridge(symbol="XAUUSDm")


def test_hanya_lilin_yang_sudah_tutup(mt5, bridge, ohlc):
    from xauusd_quant.data_loader import XauDataLoader
    for d in (bridge.get_latest_rates("H1", 50), XauDataLoader().fetch_data("XAUUSD", 50)):
        assert len(d) == 50 and d.index[-1] == ohlc.index[-1] and d["Close"].iloc[-1] == pytest.approx(ohlc["Close"].iloc[-1])
        assert "DXY_Close" not in d
    with pytest.raises(ValueError):
        bridge.get_latest_rates("H2", 5)


def test_simbol_lain_tidak_diganti_emas(mt5, monkeypatch):
    from xauusd_quant.data_loader import XauDataLoader
    monkeypatch.setitem(sys.modules, "yfinance", None)
    with pytest.raises(RuntimeError):
        XauDataLoader().fetch_data("EURUSDm", 50)


def test_posisi_manual_tidak_disentuh(mt5, bridge):
    fm.add_position(1, 0, fm.S.bid - 20, magic=0)
    fm.add_position(2, 0, fm.S.bid - 20)
    assert [p["ticket"] for p in bridge.get_bot_active_positions()] == [2] and len(bridge.get_open_positions()) == 2
    assert bridge.close_all_positions() == 1 and [p.ticket for p in fm.S.positions] == [1]


@pytest.mark.parametrize("lot", [0.01, 0.02, 0.5])
def test_tangga_sl_sama_di_semua_lot(mt5, bridge, lot):
    e = fm.S.bid - 6
    fm.add_position(5, 0, e, volume=lot, sl=e - 20)
    assert bridge.manage_trailing_stop(bridge.get_bot_active_positions()[0])
    assert fm.S.positions[0].sl == pytest.approx(e + 2.5, abs=1e-3)
    fm.S.positions[0].price_current = e + 3
    assert not bridge.manage_trailing_stop(bridge.get_bot_active_positions()[0])


def test_gagal_tutup_dilaporkan_gagal(mt5, bridge):
    fm.add_position(9, 0, fm.S.bid)
    fm.S.reject = True
    assert bridge.close_position(9) is False and len(fm.S.positions) == 1


def test_sl_tp_dari_harga_isi(mt5, bridge):
    r = bridge.execute_trade("BUY", 0.03, 15, 16)
    assert r["status"] == "SUCCESS" and r["sl"] == pytest.approx(fm.S.bid + .3 - 15, abs=1e-3) and r["tp"] == pytest.approx(fm.S.bid + .3 + 16, abs=1e-3)


def test_lot_akun_standard_dan_cent(mt5, bridge, ohlc):
    assert bridge.lot_for_risk(20) == 0.05                    # $10.000, 1% = $100, SL $20 -> 0,05 lot
    fm.S.account.balance = fm.S.account.equity = 75
    assert bridge.lot_for_risk(20) == 0
    fm.S.account.balance = fm.S.account.equity = 3000         # 3.000 cent: 1 lot cent = 1 oz, $1 = 100 cent
    assert bridge.lot_for_risk(20) == 0.01


def _pipeline(monkeypatch, sinyal):
    import run_all
    from xauusd_quant.ml_model import XauMLModel

    class M(XauMLModel):
        def __init__(self, *a, **k):
            super().__init__(model_dir="/tidak/ada")
        predict_signals = lambda self, d: pd.Series(sinyal, index=d.index)
    monkeypatch.setattr(run_all, "get_model", lambda *a, **k: M())
    arah = run_all.MonteCarloEngine().run_price_monte_carlo
    monkeypatch.setattr(run_all.MonteCarloEngine, "run_price_monte_carlo", lambda self, *a, **k: {**arah(*a, **k), "Drift_Direction": "BUY" if sinyal > 0 else "SELL"})
    return lambda: run_all.execute_pipeline(verbose_log=False)


def test_satu_keputusan_per_lilin(mt5, monkeypatch):
    go = _pipeline(monkeypatch, 1)
    go(); assert len(fm.S.positions) == 1 and fm.S.positions[0].volume > 0.01
    fm.S.positions.clear(); go()
    assert not fm.S.positions                                 # lilin yang sama tidak membuka posisi kedua


def test_balik_arah_batal_kalau_tutup_gagal(mt5, monkeypatch):
    fm.add_position(3, 0, fm.S.bid)
    go = _pipeline(monkeypatch, -1)
    fm.S.reject = True; go()
    assert len(fm.S.positions) == 1 and all("position" in o for o in fm.S.orders)


def test_balik_arah(mt5, monkeypatch):
    fm.add_position(3, 0, fm.S.bid)
    _pipeline(monkeypatch, -1)()
    assert [p.type for p in fm.S.positions] == [1]


def test_telegram_hanya_pemilik_dan_status_tanpa_sinyal(mt5, bridge, monkeypatch):
    import io, json
    from xauusd_quant import telegram_notifier as T
    kirim, isi = [], {}
    monkeypatch.setattr(T.TelegramNotifier, "send_message", lambda self, t, **k: kirim.append(t) or True)
    monkeypatch.setattr(T.TelegramNotifier, "send_photo", lambda self, p, **k: True)
    monkeypatch.setattr(T, "generate_quant_chart", lambda *a, **k: "x.png")

    class R(io.BytesIO):
        status = 200
    monkeypatch.setattr(T.urllib.request, "urlopen", lambda *a, **k: R(json.dumps({"result": isi["u"]}).encode()))
    n = T.TelegramNotifier("token", "42")
    pesan = lambda i, chat, t: {"update_id": i, "message": {"chat": {"id": chat}, "text": t}}
    fm.add_position(1, 0, fm.S.bid)
    isi["u"] = [pesan(1, 99, "/closeall")]; n.process_incoming_commands(bridge)
    assert len(fm.S.positions) == 1 and not kirim             # orang asing diabaikan
    isi["u"] = [pesan(2, 42, "/status")]; n.process_incoming_commands(bridge)
    assert len(kirim) == 1 and "NEUTRAL" in kirim[0]          # dulu gagal di sini: price_mc dipakai sebelum dihitung
    isi["u"] = [pesan(3, 42, "/closeall")]; n.process_incoming_commands(bridge)
    assert not fm.S.positions


def test_server_portofolio_dan_korelasi(mt5, ohlc):
    pytest.importorskip("fastapi")
    sys.modules.pop("server", None)
    import server
    D = dict(swap=0.0, commission=0.0, fee=0.0, symbol="XAUUSDm")
    fm.S.deals = [dict(D, ticket=1, type=2, entry=0, time=1.79e9, profit=100.0, position_id=0),     # setoran
                  dict(D, ticket=2, type=0, entry=0, time=1.79e9 + 1, profit=0.0, position_id=7, commission=-1.0),
                  dict(D, ticket=3, type=1, entry=1, time=1.79e9 + 9e4, profit=-9.0, position_id=7),
                  dict(D, ticket=4, type=1, entry=1, time=1.79e9 + 2e5, profit=20.0, position_id=8)]
    fm.S.account.balance = 110.0
    r = server.get_portfolio_analytics()
    assert r["is_connected"] and r["total_closed_trades"] == 2 and r["net_pnl"] == 10 and r["profit_factor"] == 2
    assert [e["equity"] for e in r["equity_curve"]] == [90, 110] and r["max_drawdown_pct"] == 10 and r["free_margin"] == 10000
    c = server.get_correlation_matrix()["matrix"]
    assert c["XAU"]["XAU"] == 1 and c["XAU"]["SPX"] is None and c["US10Y"]["DXY"] is None
    assert server.get_account_info()["currency"] == "USD" and server.get_market_intelligence()["news"] == []
    g = server.get_chart_data()
    assert g["levels"]["monte_target"] and len(g["candles"]) >= 100


def test_server_sinyal_dan_grafik(mt5, ohlc, feats, tmp_path):
    pytest.importorskip("fastapi")
    from xauusd_quant.ml_model import XauMLModel
    m = XauMLModel(model_dir="models", n_jobs=1); m.train(*m.prepare_data(feats))
    sys.modules.pop("server", None)
    import server
    s, a = server.get_live_signal(), server.trigger_analysis()
    assert abs(sum(s["probabilities"].values()) - 100) < 0.3
    lv, naik = a["levels"], a["final_recommendation"]["direction"] == "BULL" or (a["final_recommendation"]["direction"] == "NEUTRAL" and a["monte_carlo_stats"]["direction"] == "BUY")
    assert (lv["sl"] < lv["entry"] < lv["tp"]) if naik else (lv["sl"] > lv["entry"] > lv["tp"])
    assert all((lv[k] > lv["entry"]) == naik for k in ("tp", "prz_tp1", "prz_tp2", "prz_tp3"))
    assert (tmp_path / "output/telegram_signal_chart.png").exists()


def test_skrip_backtest(mt5, feats):
    from evaluate_oos import evaluate
    from run_multi_horizon_backtest import horizons
    r = evaluate(feats, 1500, 700, 0.5)
    assert r["B: ML"]["Total_Trades"] > 0 and len(r["B: ML"]["Equity_Curve"]) == len(feats) - 1500 + 1
    assert np.isfinite(horizons(feats, "MS", 0.5, 1500, 700)["PF"].astype(float)).any()
