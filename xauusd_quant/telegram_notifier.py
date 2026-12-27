import os
import json
import logging
import urllib.request
import urllib.parse
import pandas as pd
from xauusd_quant.features import FeatureEngineer
from xauusd_quant.harmonic_quant_engine import find_harmonic_pattern
from xauusd_quant.ml_model import XauMLModel
from xauusd_quant.monte_carlo import MonteCarloEngine
from xauusd_quant.chart_generator import generate_quant_chart

logger = logging.getLogger("TelegramNotifier")

OFFSET_FILE = "output/telegram_offset.json"
_GLOBAL_LAST_UPDATE_ID = 0

def load_last_update_id() -> int:
    global _GLOBAL_LAST_UPDATE_ID
    if os.path.exists(OFFSET_FILE):
        try:
            with open(OFFSET_FILE, "r") as f:
                data = json.load(f)
                _GLOBAL_LAST_UPDATE_ID = data.get("last_update_id", 0)
        except Exception:
            pass
    return _GLOBAL_LAST_UPDATE_ID

def save_last_update_id(update_id: int):
    global _GLOBAL_LAST_UPDATE_ID
    _GLOBAL_LAST_UPDATE_ID = update_id
    os.makedirs(os.path.dirname(OFFSET_FILE), exist_ok=True)
    try:
        with open(OFFSET_FILE, "w") as f:
            json.dump({"last_update_id": update_id}, f)
    except Exception:
        pass

class TelegramNotifier:
    """
    Handles Telegram Bot Notifications & Command Processing (/status, /balance, /positions, /closeall, /help):
    - Persistent Update Offset File (output/telegram_offset.json) to eliminate duplicate command polling spam.
    - 100% REALTIME Broker Data directly from MT5 API (No hardcoded/dummy values).
    """
    def __init__(self, bot_token: str = None, chat_id: str = None):
        self.bot_token = bot_token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID", "")
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"
        self.last_update_id = load_last_update_id()

    def send_message(self, text: str, parse_mode: str = "Markdown") -> bool:
        if not self.bot_token or not self.chat_id:
            logger.warning("[Telegram Bot] Credentials missing. Outputting notification to console only.")
            logger.info(f"[Telegram Notification Output]\n{text}")
            return False
        
        url = f"{self.base_url}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode
        }
        
        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    logger.info("[Telegram Bot] Notification sent cleanly.")
                    return True
        except Exception as e:
            logger.warning(f"[Telegram Bot] Error sending message ({e}).")
            logger.info(f"[Telegram Notification Output]\n{text}")
        return False

    def send_photo(self, photo_path: str, caption: str = None) -> bool:
        if not os.path.exists(photo_path):
            logger.error(f"[Telegram Bot] Photo file not found: {photo_path}")
            return False

        url = f"{self.base_url}/sendPhoto"
        boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
        
        body = []
        body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{self.chat_id}\r\n".encode('utf-8'))
        
        if caption:
            body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n".encode('utf-8'))

        filename = os.path.basename(photo_path)
        body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{filename}\"\r\nContent-Type: image/png\r\n\r\n".encode('utf-8'))
        
        with open(photo_path, "rb") as f:
            photo_bytes = f.read()
        
        body.append(photo_bytes)
        body.append(f"\r\n--{boundary}--\r\n".encode('utf-8'))
        
        payload = b"".join(body)
        
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status == 200:
                    logger.info(f"[Telegram Bot] Photo sent cleanly: {photo_path}")
                    return True
        except Exception as e:
            logger.warning(f"[Telegram Bot] Error sending photo ({e}).")
        return False

    def process_incoming_commands(self, mt5_bridge) -> int:
        """
        Polls incoming Telegram user messages with persistent update_id offset tracking.
        Prevents duplicate polling spam and handles /status, /balance, /positions, /closeall, /help.
        Fetches 100% REALTIME market data from MT5 on every call.
        """
        if not self.bot_token:
            return 0

        self.last_update_id = load_last_update_id()
        url = f"{self.base_url}/getUpdates"
        if self.last_update_id > 0:
            url += f"?offset={self.last_update_id + 1}"

        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status != 200:
                    return 0
                res_data = json.loads(resp.read().decode("utf-8"))
                updates = res_data.get("result", [])

                if not updates:
                    return 0

                processed_count = 0
                for up in updates:
                    up_id = up.get("update_id", 0)

                    msg = up.get("message", {})
                    text = msg.get("text", "").strip()

                    # Hanya pemilik chat yang boleh memerintah bot. Tanpa ini siapa pun bisa mengirim /closeall.
                    if str(msg.get("chat", {}).get("id", "")) != str(self.chat_id):
                        text = ""
                    
                    if not text.startswith("/"):
                        if up_id > self.last_update_id:
                            self.last_update_id = up_id
                            save_last_update_id(up_id)
                        continue

                    cmd = text.split()[0].lower()
                    logger.info(f"[Telegram Bot] Processing command: '{cmd}' (Update ID: {up_id})")

                    if cmd in ["/status", "/signal"]:
                        raw_df = mt5_bridge.get_latest_rates(count=1500)
                        acc = mt5_bridge.get_account_info()
                        if raw_df is not None and len(raw_df) > 0:
                            df_feat = FeatureEngineer().add_features(raw_df)
                            latest = df_feat.iloc[-1]
                            curr_close = latest["Close"]
                            current_atr = latest["ATR"]

                            price_mc = MonteCarloEngine().run_price_monte_carlo(df_feat, forecast_bars=10)
                            ml_model = XauMLModel(prob_threshold=0.65)
                            if ml_model.is_trained:
                                last_bar = df_feat.tail(1)
                                p = ml_model.predict_proba(last_bar).iloc[-1]
                                sig = int(ml_model.predict_signals(last_bar).iloc[-1])
                                signal_str = {1: "BUY", -1: "SELL"}.get(sig, "NEUTRAL")
                                prob_tp = round(100 * float(p[signal_str] if sig else p.max()), 1)
                            else:
                                signal_str, prob_tp = "NEUTRAL", 0.0     # model belum dilatih, jangan mengarang angka

                            chart_file = generate_quant_chart(df_feat, price_mc, output_path="output/telegram_signal_chart.png")
                            self.send_photo(chart_file)

                            p10_val = price_mc["P10_Price"]
                            p50_val = price_mc["P50_Price"]
                            p90_val = price_mc["P90_Price"]

                            p10_pct = ((p10_val - curr_close) / curr_close) * 100.0
                            p50_pct = ((p50_val - curr_close) / curr_close) * 100.0
                            p90_pct = ((p90_val - curr_close) / curr_close) * 100.0

                            candle_status = f"Lilin H1 {df_feat.index[-1]:%d %b %H:%M} (sudah tutup)"

                            # Sama dengan SL/TP yang dipakai order live. Tanpa sinyal, level mengikuti arah Monte Carlo.
                            lvl_dir = signal_str if signal_str != "NEUTRAL" else price_mc["Drift_Direction"]
                            side = 1 if lvl_dir == "BUY" else -1
                            sl_price = curr_close - side * ml_model.sl_mult * current_atr
                            tp_price = curr_close + side * ml_model.tp_mult * current_atr

                            # Detect Active Candlestick Patterns 100% dynamically
                            cand_pats = []
                            if latest.get("Pinbar_Bull") == 1: cand_pats.append("Pinbar Bullish")
                            if latest.get("Pinbar_Bear") == 1: cand_pats.append("Pinbar Bearish")
                            if latest.get("Engulf_Bull") == 1: cand_pats.append("Engulfing Bullish")
                            if latest.get("Engulf_Bear") == 1: cand_pats.append("Engulfing Bearish")
                            if latest.get("Doji") == 1: cand_pats.append("Doji Indecision")
                            if latest.get("Inside_Bar") == 1: cand_pats.append("Inside Bar Compression")
                            if latest.get("Morning_Star") == 1: cand_pats.append("Morning Star Bullish")
                            if latest.get("Evening_Star") == 1: cand_pats.append("Evening Star Bearish")
                            if latest.get("Three_White_Soldiers") == 1: cand_pats.append("Three White Soldiers")
                            if latest.get("Three_Black_Crows") == 1: cand_pats.append("Three Black Crows")
                            if latest.get("Hammer") == 1: cand_pats.append("Hammer Reversal")
                            if latest.get("Shooting_Star") == 1: cand_pats.append("Shooting Star Reversal")

                            # Detect Active Chart Patterns 100% dynamically
                            chart_pats = []
                            if latest.get("Double_Top") == 1: chart_pats.append("Double Top Bearish")
                            if latest.get("Double_Bottom") == 1: chart_pats.append("Double Bottom Bullish")
                            if latest.get("Head_Shoulders_Bear") == 1: chart_pats.append("Head & Shoulders Bearish")
                            if latest.get("Head_Shoulders_Bull") == 1: chart_pats.append("Inverse Head & Shoulders")
                            if latest.get("Triangle_Asc") == 1: chart_pats.append("Ascending Triangle")
                            if latest.get("Triangle_Desc") == 1: chart_pats.append("Descending Triangle")
                            if latest.get("Flag_Bull") == 1: chart_pats.append("Bullish Flag")
                            if latest.get("Flag_Bear") == 1: chart_pats.append("Bearish Flag")

                            all_pats = cand_pats + chart_pats
                            pat_str = ", ".join(all_pats) if all_pats else "Tidak Ada Pola Khusus Terdeteksi"

                            # Calculate REAL Dynamic Demand / Supply Zones from actual price swings
                            demand_min = df_feat["Low"].tail(20).min()
                            demand_max = demand_min + (current_atr * 0.5)
                            supply_max = df_feat["High"].tail(20).max()
                            supply_min = supply_max - (current_atr * 0.5)

                            zone_str = f"Demand Zone (${demand_min:,.2f} - ${demand_max:,.2f})" if lvl_dir == "BUY" else f"Supply Zone (${supply_min:,.2f} - ${supply_max:,.2f})"

                            pat = find_harmonic_pattern(df_feat.tail(150))
                            harmonic_str = (f"{pat['pattern_name']} {pat['direction']} (D ${pat['points'][-1]['price']:,.2f}, meleset {pat['fit_error_pct']}%)"
                                            if pat else "Tidak ada pola yang rasionya cocok")

                            trend_str = "EMA20 > EMA50 (Bullish)" if latest["EMA20"] > latest["EMA50"] else "EMA20 < EMA50 (Bearish)"

                            reply = (
                                f"🏆 *XAUUSD QUANT AI ENGINE (100% REALTIME)* 🏆\n"
                                f"--------------------------------------------------\n"
                                f"🎯 *Empirical Signal*: `{signal_str}` | *Confidence*: `{prob_tp}%`\n"
                                f"💵 *Harga Realtime Broker*: `${curr_close:,.2f} USD`\n\n"
                                f"📈 *Sebaran harga 10 lilin ke depan (GBM)*: peluang naik `{price_mc['Prob_Up_%']}%`\n"
                                f"  • *Pesimis (P10)* : `${p10_val:,.2f} USD` (`{p10_pct:+.1f}%`)\n"
                                f"  • *Median (P50)*  : `${p50_val:,.2f} USD` (`{p50_pct:+.1f}%`)\n"
                                f"  • *Optimis (P90)* : `${p90_val:,.2f} USD` (`{p90_pct:+.1f}%`)\n\n"
                                f"📋 *Market & Pattern Suite Analysis (100% Dynamic)*:\n"
                                f"  • *[Candle Status]* `{candle_status}`\n"
                                f"  • *[Active Patterns]* `{pat_str}`\n"
                                f"  • *[Smart Money S/D]* `{zone_str}`\n"
                                f"  • *[Trend]* `{trend_str} (EMA20: ${latest['EMA20']:,.2f})`\n"
                                f"  • *[RSI14]* `{latest['RSI']:.1f}` | *[ADX14]* `{latest['ADX14']:.1f}`\n\n"
                                f"🔮 *Harmonic Geometry*: `{harmonic_str}`\n\n"
                                f"🎯 *Trading Levels*:\n"
                                f"  • *Entry Range* : `${curr_close:,.2f}`\n"
                                f"  • *Stop Loss*   : `${sl_price:,.2f}`\n"
                                f"  • *Take Profit* : `${tp_price:,.2f}`\n\n"
                                f"💰 *Account Balance*: `{acc['Balance']:,.2f} {acc.get('Currency', 'USD')}` | *Equity*: `{acc['Equity']:,.2f} {acc.get('Currency', 'USD')}`"
                            )
                            self.send_message(reply)
                            processed_count += 1

                    elif cmd in ["/positions", "/position"]:
                        positions = mt5_bridge.get_open_positions()
                        if not positions:
                            self.send_message("ℹ️ *Informasi Posisi Aktif*: Tidak ada posisi trading terbuka di MT5 saat ini.")
                        else:
                            msg_lines = ["📋 *POSISI TRADING AKTIF MT5 (100% REALTIME)* 📋\n"]
                            for pos in positions:
                                ptype = "BUY" if pos.get("type") in [0, "BUY"] else "SELL"
                                pnl = pos.get("profit", 0.0)
                                pnl_sign = "+" if pnl >= 0 else ""
                                msg_lines.append(
                                    f"🔹 *Ticket*: `#{pos.get('ticket')}` ({ptype} {pos.get('volume', 0.01)} lot)\n"
                                    f"   • *Entry*: `${pos.get('price_open', 0.0):,.2f}` | *Running*: `${pos.get('price_current', 0.0):,.2f}`\n"
                                    f"   • *Floating PnL*: `{pnl_sign}${pnl:,.2f} USD`\n"
                                    f"   • *Stop Loss*: `${pos.get('sl', 0.0):,.2f}` | *Take Profit*: `${pos.get('tp', 0.0):,.2f}`\n"
                                )
                            self.send_message("\n".join(msg_lines))
                        processed_count += 1

                    elif cmd == "/balance":
                        acc = mt5_bridge.get_account_info()
                        reply = (
                            f"💳 *EXNESS MT5 ACCOUNT STATUS (100% REALTIME)* 💳\n"
                            f"-----------------------------------------\n"
                            f"👤 *Account ID*: `#{acc['Login']}` ({acc['Server']})\n"
                            f"💵 *Balance*: `${acc['Balance']:,.2f} USD`\n"
                            f"📊 *Equity*: `${acc['Equity']:,.2f} USD`\n"
                            f"🛡️ *Margin*: `${acc['Margin']:,.2f} USD`\n"
                            f"🟢 *Free Margin*: `${acc['Margin_Free']:,.2f} USD`\n"
                            f"📈 *Margin Level*: `{acc['Margin_Level']:.1f}%`"
                        )
                        self.send_message(reply)
                        processed_count += 1

                    elif cmd == "/closeall":
                        positions = mt5_bridge.get_open_positions()
                        if not positions:
                            self.send_message("ℹ️ Tidak ada posisi aktif untuk ditutup.")
                        else:
                            closed_cnt = 0
                            for pos in positions:
                                ticket = pos.get("ticket") or pos.get("Ticket")
                                if ticket and mt5_bridge.close_position(ticket):
                                    closed_cnt += 1
                            self.send_message(f"🚨 *CLOSE ALL EXECUTED*: Berhasil menutup `{closed_cnt}/{len(positions)}` posisi aktif di MT5!")
                        processed_count += 1

                    elif cmd == "/help":
                        reply = (
                            f"🤖 *XAUQUANT BOT COMMANDS (REALTIME)* 🤖\n\n"
                            f"• `/status` - Menampilkan analisis Monte Carlo 10,000 simulasi & chart sinyal QuantOS realtime\n"
                            f"• `/positions` - Menampilkan daftar posisi trading aktif MT5 & floating PnL realtime\n"
                            f"• `/balance` - Menampilkan status saldo & equity akun Exness MT5 realtime\n"
                            f"• `/closeall` - Darurat: Menutup seluruh transaksi aktif di MT5\n"
                            f"• `/help` - Menampilkan menu bantuan"
                        )
                        self.send_message(reply)
                        processed_count += 1

                    # Save update_id offset after processing command
                    if up_id > self.last_update_id:
                        self.last_update_id = up_id
                        save_last_update_id(up_id)

                return processed_count

        except Exception as e:
            # Lewati perintah yang gagal, supaya tidak diulang tiap 2 detik selamanya
            if "up_id" in locals() and up_id > self.last_update_id:
                self.last_update_id = up_id
                save_last_update_id(up_id)
            logger.warning(f"[Telegram Bot] Command polling error: {e}")
            return 0
