import logging
import math
import pandas as pd
from datetime import datetime

from xauusd_quant.data_loader import SYMBOL_ALIASES, TIMEFRAME_MINUTES, XauDataLoader, base_symbol, rates_to_frame
from xauusd_quant.risk import lot_for_risk, ratchet_stop

logger = logging.getLogger(__name__)

class MT5Bridge:
    """
    MetaTrader 5 API Bridge for XAUUSD Auto-Trading on Demo / Live accounts.
    Includes Sandbox Simulation Fallback when MT5 terminal is not active.
    """
    def __init__(self, symbol: str = "XAUUSD", magic_number: int = 888111):
        self.symbol = symbol
        self.magic_number = magic_number
        self.is_connected = False
        self.mt5 = None
        self.simulation_mode = False

        self._initialize()

    def _initialize(self):
        """Attempts to initialize MetaTrader 5 Python module."""
        try:
            import MetaTrader5 as mt5
            self.mt5 = mt5
            if mt5.initialize():
                account_info = mt5.account_info()
                if account_info is not None:
                    self.is_connected = True
                    logger.info(f"[MT5 Bridge] Connected to MT5 Account #{account_info.login} (Server: {account_info.server}, Currency: {account_info.currency})")
                    return
                else:
                    logger.warning("[MT5 Bridge] MT5 terminal running but no logged in account detected.")
            else:
                logger.warning(f"[MT5 Bridge] MT5 initialize() failed: {mt5.last_error()}")
        except Exception as e:
            logger.warning(f"[MT5 Bridge] MetaTrader5 package error ({e}).")

        self.simulation_mode = True
        logger.info("[MT5 Bridge] Initialized in SIMULATION SANDBOX MODE (Offline / Test environment).")

    def get_account_summary(self) -> dict:
        """Returns account balance, equity, and free margin."""
        if self.is_connected and self.mt5:
            info = self.mt5.account_info()
            if info:
                return {
                    "Login": info.login,
                    "Server": info.server,
                    "Balance": info.balance,
                    "Equity": info.equity,
                    "Margin": info.margin,
                    "Margin_Free": info.margin_free,
                    "Margin_Level": info.margin_level if hasattr(info, 'margin_level') else 0.0,
                    "Leverage": info.leverage,
                    "Currency": info.currency,
                    "Mode": "REAL_MT5"
                }
        return {
            "Login": 9999999,
            "Server": "Simulation",
            "Balance": 10000.0,
            "Equity": 10000.0,
            "Margin": 0.0,
            "Margin_Free": 10000.0,
            "Margin_Level": 0.0,
            "Leverage": 100,
            "Currency": "USD",
            "Mode": "SIMULATION"
        }

    def get_account_info(self) -> dict:
        return self.get_account_summary()

    def connect(self) -> bool:
        """Coba sambung ulang ke terminal MT5."""
        if not self.is_connected:
            self.simulation_mode = False
            self._initialize()
        return self.is_connected

    # ---------------------------------------------------------------- posisi
    def get_open_positions(self) -> list:
        """Semua posisi emas di akun, termasuk manual (untuk tampilan dan /closeall)."""
        if not (self.is_connected and self.mt5):
            return []
        rows = [p._asdict() for p in (self.mt5.positions_get() or [])]
        return [p for p in rows if "XAU" in str(p["symbol"]).upper() or "GOLD" in str(p["symbol"]).upper()]

    def get_bot_active_positions(self) -> list:
        """Hanya posisi milik bot ini (magic number sama). Posisi manual tidak ikut digeser atau dibalik."""
        return [p for p in self.get_open_positions() if p.get("magic") == self.magic_number]

    def history_deals_get(self, from_date: datetime, to_date: datetime) -> list:
        """Deal akun sebagai list dict."""
        if not (self.is_connected and self.mt5):
            return []
        return [d._asdict() for d in (self.mt5.history_deals_get(from_date, to_date) or [])]

    def _min_stop_dist(self, info) -> float:
        return max(getattr(info, "trade_stops_level", 0) * info.point, info.spread * info.point, 10 * info.point)

    def manage_trailing_stop(self, pos: dict, current_atr: float = 0.0) -> bool:
        """Geser SL menurut GERAK HARGA dari entry ($5 -> kunci $2.50, $10 -> $7, $15 -> $12), berapa pun lotnya."""
        if not (self.is_connected and self.mt5):
            return False
        info = self.mt5.symbol_info(pos["symbol"])
        if info is None:
            return False
        is_buy = pos["type"] in (0, "BUY")
        new_sl = ratchet_stop(is_buy, float(pos["price_open"]), float(pos["price_current"]), float(pos.get("sl") or 0.0), self._min_stop_dist(info))
        if new_sl is None:
            return False
        new_sl = round(new_sl, info.digits)
        if new_sl == round(float(pos.get("sl") or 0.0), info.digits):
            return False
        res = self.mt5.order_send({"action": self.mt5.TRADE_ACTION_SLTP, "position": int(pos["ticket"]), "symbol": pos["symbol"],
                                   "sl": float(new_sl), "tp": float(pos.get("tp") or 0.0)})
        if res is not None and res.retcode == self.mt5.TRADE_RETCODE_DONE:
            logger.info("[Trailing Stop] #%s SL %s -> %s", pos["ticket"], pos.get("sl"), new_sl)
            return True
        logger.warning("[Trailing Stop] Broker menolak geser SL #%s: %s", pos["ticket"], getattr(res, "comment", self.mt5.last_error()))
        return False

    # ---------------------------------------------------------------- data
    def get_latest_rates(self, timeframe_str: str = "H1", count: int = 500) -> pd.DataFrame:
        """Lilin yang SUDAH TUTUP. Timeframe tak dikenal = error, bukan diam-diam jadi H1."""
        if timeframe_str not in TIMEFRAME_MINUTES:
            raise ValueError(f"Timeframe tidak dikenal: {timeframe_str}")
        if self.is_connected and self.mt5:
            rates = self.mt5.copy_rates_from_pos(self._resolve_symbol(), getattr(self.mt5, f"TIMEFRAME_{timeframe_str}"), 1, count)
            if rates is not None and len(rates) > 0:
                return rates_to_frame(rates, timeframe_str)
        return XauDataLoader(timeframe=timeframe_str).fetch_data(symbol=self.symbol, count=count)

    def _resolve_symbol(self) -> str:
        """Nama emas di broker ini (XAUUSD, XAUUSDm, XAUUSDc, GOLD, ...)."""
        if not (self.is_connected and self.mt5):
            return self.symbol
        for sym in dict.fromkeys([self.symbol, *SYMBOL_ALIASES.get(base_symbol(self.symbol), [])]):
            info = self.mt5.symbol_info(sym)
            if info is not None:
                if not info.visible:
                    self.mt5.symbol_select(sym, True)
                return sym
        return self.symbol

    def lot_for_risk(self, sl_dist: float, risk_pct: float = 0.01, max_risk_pct: float = 0.03) -> float:
        """Lot dari saldo dan jarak SL. Nilai per $1 diambil dari broker, jadi akun Cent dan Standard sama-sama benar."""
        if not (self.is_connected and self.mt5):
            return lot_for_risk(self.get_account_summary()["Balance"], risk_pct, sl_dist, max_risk_pct=max_risk_pct)
        info, acc = self.mt5.symbol_info(self._resolve_symbol()), self.mt5.account_info()
        if info is None or acc is None or not info.trade_tick_size:
            return 0.0
        return lot_for_risk(min(acc.balance, acc.equity), risk_pct, sl_dist, info.trade_tick_value / info.trade_tick_size,
                            info.volume_min, info.volume_step, info.volume_max, max_risk_pct)

    def _normalize_volume(self, volume: float, info) -> float:
        """Bulatkan ke BAWAH ke kelipatan volume_step; 0 kalau di bawah minimum."""
        v = math.floor(volume / info.volume_step + 1e-9) * info.volume_step
        return 0.0 if v < info.volume_min - 1e-12 else round(min(v, info.volume_max), 8)

    def execute_market_order(self, order_type: str, volume: float, sl_price: float = 0.0, tp_price: float = 0.0) -> dict:
        """
        Sends BUY or SELL market order to MT5 terminal.
        """
        if self.is_connected and self.mt5:
            target_symbol = self._resolve_symbol()
            symbol_info = self.mt5.symbol_info(target_symbol)
            if not symbol_info:
                logger.error(f"[MT5 Bridge] Symbol {target_symbol} not found on MT5 broker.")
                return {"status": "FAILED", "reason": "SYMBOL_NOT_FOUND"}
            volume = self._normalize_volume(volume, symbol_info)
            tick = self.mt5.symbol_info_tick(target_symbol)
            if volume <= 0 or tick is None:
                return {"status": "FAILED", "reason": "VOLUME_BELOW_MINIMUM" if tick else "NO_TICK"}

            price = tick.ask if order_type == "BUY" else tick.bid
            digits = symbol_info.digits
            min_stop_dist = self._min_stop_dist(symbol_info)

            mt5_order_type = self.mt5.ORDER_TYPE_BUY if order_type == "BUY" else self.mt5.ORDER_TYPE_SELL

            # Adjust SL/TP to respect broker minimum stop distance
            if sl_price > 0:
                if order_type == "BUY":
                    sl_price = min(sl_price, price - min_stop_dist)
                else:
                    sl_price = max(sl_price, price + min_stop_dist)

            if tp_price > 0:
                if order_type == "BUY":
                    tp_price = max(tp_price, price + min_stop_dist)
                else:
                    tp_price = min(tp_price, price - min_stop_dist)

            sl_price = round(sl_price, digits)
            tp_price = round(tp_price, digits)

            request = {
                "action": self.mt5.TRADE_ACTION_DEAL,
                "symbol": target_symbol,
                "volume": volume,
                "type": mt5_order_type,
                "price": price,
                "sl": sl_price if sl_price > 0 else 0.0,
                "tp": tp_price if tp_price > 0 else 0.0,
                "deviation": 20,
                "magic": self.magic_number,
                "comment": "XauQuant ML Signal",
                "type_time": self.mt5.ORDER_TIME_GTC,
                "type_filling": self.mt5.ORDER_FILLING_IOC,
            }

            result = self.mt5.order_send(request)
            if result is None:
                return {"status": "FAILED", "reason": str(self.mt5.last_error())}
            if result.retcode != self.mt5.TRADE_RETCODE_DONE:
                logger.error(f"[MT5 Bridge] Order failed! Code: {result.retcode}, Comment: {result.comment}")
                return {"status": "FAILED", "retcode": result.retcode, "reason": result.comment}

            logger.info(f"[MT5 Bridge] ORDER EXECUTED! Ticket #{result.order}, Symbol: {target_symbol}, Type: {order_type}, Volume: {volume}, Price: {price}")
            return {
                "status": "SUCCESS",
                "ticket": result.order,
                "symbol": target_symbol,
                "type": order_type,
                "volume": volume,
                "price": result.price or price,
                "sl": sl_price,
                "tp": tp_price
            }



        # Simulation Mode Execution Log
        sim_price = None  # tidak ada harga pasar di mode simulasi
        logger.info(f"[MT5 Bridge SIMULATION] Executed {order_type} order | Vol: {volume} lots | Price: {sim_price} | SL: {sl_price} | TP: {tp_price}")
        return {
            "status": "SUCCESS_SIMULATED",
            "ticket": 12345678,
            "type": order_type,
            "volume": volume,
            "price": sim_price,
            "sl": sl_price,
            "tp": tp_price
        }

    def execute_trade(self, signal_type: str, lot_size: float, sl_dist: float, tp_dist: float) -> dict:
        """Order pasar dengan jarak SL/TP dalam $ per oz, dihitung dari harga ISI (ask untuk BUY, bid untuk SELL)."""
        side, price = (1.0 if signal_type == "BUY" else -1.0), None
        if self.is_connected and self.mt5:
            tick = self.mt5.symbol_info_tick(self._resolve_symbol())
            if tick is None:
                return {"status": "FAILED", "reason": "NO_TICK"}
            price = tick.ask if side > 0 else tick.bid
        else:
            price = float(self.get_latest_rates("H1", 5)["Close"].iloc[-1])
        return self.execute_market_order(signal_type, lot_size, price - side * sl_dist, price + side * tp_dist)

    def close_position(self, ticket: int) -> bool:
        """Tutup satu posisi. True HANYA kalau broker mengonfirmasi (atau di mode simulasi)."""
        if not (self.is_connected and self.mt5):
            logger.info("[MT5 Bridge SIMULATION] Closed position Ticket #%s", ticket)
            return True
        positions = self.mt5.positions_get(ticket=ticket)
        if not positions:
            logger.warning("[MT5 Bridge] Posisi #%s tidak ditemukan.", ticket)
            return False
        pos = positions[0]
        tick = self.mt5.symbol_info_tick(pos.symbol)
        if tick is None:
            return False
        is_buy = pos.type == self.mt5.POSITION_TYPE_BUY
        res = self.mt5.order_send({
            "action": self.mt5.TRADE_ACTION_DEAL, "symbol": pos.symbol, "volume": pos.volume, "position": pos.ticket,
            "type": self.mt5.ORDER_TYPE_SELL if is_buy else self.mt5.ORDER_TYPE_BUY, "price": tick.bid if is_buy else tick.ask,
            "deviation": 20, "magic": self.magic_number, "comment": "Close Position",
            "type_time": self.mt5.ORDER_TIME_GTC, "type_filling": self.mt5.ORDER_FILLING_IOC})
        if res is not None and res.retcode == self.mt5.TRADE_RETCODE_DONE:
            logger.info("[MT5 Bridge] Position Ticket #%s closed.", ticket)
            return True
        logger.error("[MT5 Bridge] GAGAL menutup #%s: %s", ticket, getattr(res, "comment", self.mt5.last_error()))
        return False

    def close_all_positions(self) -> int:
        """Tutup semua posisi milik bot (magic number sama)."""
        closed = sum(self.close_position(p["ticket"]) for p in self.get_bot_active_positions())
        logger.info("[MT5 Bridge] Closed %s active positions.", closed)
        return closed
