"""Loop utama: lilin H1 yang sudah tutup -> fitur -> model -> filter arah Monte Carlo -> order dengan lot sesuai risiko."""
import argparse
import logging
import os
import time

from xauusd_quant.backtester import MonteCarloEngine, XauBacktester
from xauusd_quant.chart_generator import generate_quant_chart
from xauusd_quant.data_loader import XauDataLoader
from xauusd_quant.features import FeatureEngineer
from xauusd_quant.ml_model import XauMLModel
from xauusd_quant.mt5_bridge import MT5Bridge
from xauusd_quant.telegram_notifier import TelegramNotifier

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("MasterPipeline")

MAGIC_NUMBER = 888111
SL_ATR, TP_ATR = 1.5, 1.6       # dipakai bersama oleh label model, backtest, dan order live
TRAIN_BARS = 6000
LAST_BAR_FILE = "state/last_signal_bar.txt"


def last_handled_bar() -> str:
    if not os.path.exists(LAST_BAR_FILE):
        return ""
    with open(LAST_BAR_FILE) as f:
        return f.read().strip()


def mark_handled(bar: str):
    os.makedirs("state", exist_ok=True)
    with open(LAST_BAR_FILE, "w") as f:
        f.write(bar)


def get_model(threshold: float, retrain: bool = False) -> XauMLModel:
    """Model tersimpan, atau latih baru dari data yang ada."""
    model = XauMLModel(prob_threshold=threshold, sl_mult=SL_ATR, tp_mult=TP_ATR)
    if retrain or not model.is_trained:
        feats = FeatureEngineer().add_features(XauDataLoader().fetch_data(count=TRAIN_BARS))
        model.train(*model.prepare_data(feats))
    return model


def report(model: XauMLModel, feats, balance: float):
    """Backtest HANYA di lilin sesudah masa latihan. Lilin latihan tidak pernah dihitung sebagai hasil."""
    unseen = model.unseen(feats)
    print("\n" + "=" * 60 + "\n  BACKTEST DI LILIN YANG BELUM PERNAH DILIHAT MODEL\n" + "=" * 60)
    if len(unseen) < 50:
        print(f"  Baru {len(unseen)} lilin sejak model dilatih. Belum cukup untuk diukur.\n")
        return {}
    unseen = unseen.assign(Signal=model.predict_signals(unseen))
    trades, m = XauBacktester(initial_balance=balance, atr_multiplier_sl=SL_ATR, atr_multiplier_tp=TP_ATR, trailing=True).run_backtest(unseen)
    mc = MonteCarloEngine(initial_balance=balance).run_trade_bootstrapping(trades)
    for k, v in {**{k: v for k, v in m.items() if k != "Equity_Curve"}, **mc.get("Metrics", {})}.items():
        print(f"  {k:<25}: {v}")
    if m["Total_Trades"] < 100:
        print("  Catatan: kurang dari 100 trade, angka di atas masih mudah kebetulan.")
    print()
    return mc


def execute_pipeline(prob_threshold: float = 0.65, risk_pct: float = 0.01, max_risk_pct: float = 0.03, verbose_log: bool = True):
    bridge, tele = MT5Bridge(symbol="XAUUSDm", magic_number=MAGIC_NUMBER), TelegramNotifier()
    if bridge.is_connected:
        tele.process_incoming_commands(bridge)
        for pos in bridge.get_bot_active_positions():       # tangga SL dicek tiap putaran, tidak menunggu lilin baru
            bridge.manage_trailing_stop(pos)

    feats = FeatureEngineer().add_features(XauDataLoader().fetch_data(count=1500))
    bar = str(feats.index[-1])
    if bridge.is_connected and bar == last_handled_bar():   # satu keputusan per lilin yang sudah tutup
        return
    model = get_model(prob_threshold)
    mc_engine = MonteCarloEngine()
    price_mc = mc_engine.run_price_monte_carlo(feats, forecast_bars=10)
    signal = int(model.predict_signals(feats.tail(1)).iloc[-1])
    direction = {1: "BUY", -1: "SELL"}.get(signal, "NEUTRAL")
    logger.info("Lilin %s | ML: %s | arah 100 lilin: %s (t=%.2f)", bar, direction, price_mc["Drift_Direction"], price_mc["Drift_T_Stat"])
    if verbose_log:
        report(model, feats, bridge.get_account_info()["Balance"])
        generate_quant_chart(feats, price_mc, output_path="output/telegram_signal_chart.png")
    if not bridge.is_connected:
        logger.info("MT5 tidak tersambung: tidak ada order.")
        return

    mark_handled(bar)
    if signal == 0 or direction != price_mc["Drift_Direction"]:
        logger.info("Tidak masuk: peluang di bawah ambang atau arahnya tidak sejalan.")
        return
    held = bridge.get_bot_active_positions()
    if any((p["type"] == 0) == (signal == 1) for p in held):
        return                                               # sudah punya posisi searah
    for p in held:                                           # posisi berlawanan: tutup dulu, dan pastikan benar-benar tertutup
        if not bridge.close_position(p["ticket"]):
            logger.error("Posisi #%s gagal ditutup, jadi posisi baru dibatalkan.", p["ticket"])
            return
        tele.send_message(f"Posisi #{p['ticket']} ditutup karena sinyal berbalik (PnL {p['profit']:+.2f}).")

    a = float(feats["ATR"].iloc[-1])
    lot = bridge.lot_for_risk(SL_ATR * a, risk_pct, max_risk_pct)
    if lot <= 0:
        logger.warning("Tidak masuk: dengan SL $%.2f, lot minimum pun mempertaruhkan lebih dari %.0f%% saldo.", SL_ATR * a, 100 * max_risk_pct)
        return
    logger.info("Order %s %.2f lot, SL $%.2f, TP $%.2f: %s", direction, lot, SL_ATR * a, TP_ATR * a,
                bridge.execute_trade(direction, lot, SL_ATR * a, TP_ATR * a))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="XAUUSD Quant Master Pipeline")
    ap.add_argument("--threshold", type=float, default=0.65, help="Ambang peluang ML (0.65 atau 65)")
    ap.add_argument("--risk", type=float, default=0.01, help="Risiko per trade, 0.01 = 1%% saldo")
    ap.add_argument("--max-risk", type=float, default=0.03, help="Batas risiko kalau terpaksa pakai lot minimum")
    ap.add_argument("--retrain", action="store_true", help="Latih ulang model dari data terbaru dulu")
    ap.add_argument("--loop", action="store_true", help="Jalan terus")
    args = ap.parse_args()
    th = args.threshold / 100.0 if args.threshold > 1.0 else args.threshold
    if args.retrain:
        get_model(th, retrain=True)
    last_log = 0.0
    while True:
        try:
            verbose = time.time() - last_log >= 3600
            last_log = time.time() if verbose else last_log
            execute_pipeline(th, args.risk, args.max_risk, verbose_log=verbose or not args.loop)
        except KeyboardInterrupt:
            break
        except Exception:
            logger.exception("Kesalahan di loop")
        if not args.loop:
            break
        time.sleep(2.0)
