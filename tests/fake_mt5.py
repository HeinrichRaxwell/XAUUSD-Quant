"""Terminal MetaTrader5 tiruan di memori: harga, akun, posisi, order. Tidak menyentuh jaringan."""
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd

TIMEFRAME_M1, TIMEFRAME_M5, TIMEFRAME_M15, TIMEFRAME_M30, TIMEFRAME_H1, TIMEFRAME_H4, TIMEFRAME_D1 = 1, 5, 15, 30, 60, 240, 1440
TRADE_ACTION_DEAL, TRADE_ACTION_SLTP, TRADE_RETCODE_DONE = 1, 6, 10009
ORDER_TYPE_BUY, ORDER_TYPE_SELL, POSITION_TYPE_BUY, POSITION_TYPE_SELL = 0, 1, 0, 1
ORDER_TIME_GTC, ORDER_FILLING_IOC = 0, 1


class Pos(NS):
    def _asdict(self):
        return dict(self.__dict__)


class State:
    def __init__(self):
        self.frames, self.account = {}, NS(login=1, server="Tes", balance=10000.0, equity=10000.0, margin=0.0, margin_free=10000.0, margin_level=0.0, leverage=500, currency="USD")
        self.symbols, self.positions, self.orders, self.deals = {}, [], [], []
        self.reject, self.bid, self.spread = False, 4000.0, 0.3


S = State()


def reset(ohlc, symbol="XAUUSDm", tick_value=0.1, **kw):
    """ohlc: lilin tutup; ditambah satu lilin berjalan yang nilainya aneh supaya ketahuan kalau terpakai."""
    S.__init__()
    S.frames[symbol] = ohlc
    S.symbols[symbol] = NS(visible=True, digits=3, point=0.001, spread=300, trade_stops_level=0, trade_tick_value=tick_value, trade_tick_size=0.001,
                           volume_min=0.01, volume_step=0.01, volume_max=200.0)
    S.bid = float(ohlc["Close"].iloc[-1])
    for k, v in kw.items():
        setattr(S, k, v)


initialize = lambda *a, **k: True
last_error = lambda: (1, "ok")
account_info = lambda: S.account
symbol_info = lambda s: S.symbols.get(s)
symbol_select = lambda *a: True
symbol_info_tick = lambda s: NS(bid=S.bid, ask=S.bid + S.spread) if s in S.symbols else None
history_deals_get = lambda a, b: [Pos(**d) for d in S.deals]


def copy_rates_from_pos(sym, tf, start, count):
    d = S.frames.get(sym)
    if d is None:
        return None
    run = pd.DataFrame({k: 1.0 for k in ("Open", "High", "Low", "Close", "Volume")}, index=[d.index[-1] + pd.Timedelta(minutes=tf)])
    x = pd.concat([d, run])
    x = x.iloc[max(len(x) - start - count, 0):len(x) - start]
    out = np.zeros(len(x), dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"), ("close", "f8"), ("tick_volume", "i8")])
    out["time"] = x.index.as_unit("s").asi8
    for a, b in (("open", "Open"), ("high", "High"), ("low", "Low"), ("close", "Close"), ("tick_volume", "Volume")):
        out[a] = x[b].to_numpy()
    return out


def positions_get(symbol=None, ticket=None):
    return tuple(p for p in S.positions if (symbol is None or p.symbol == symbol) and (ticket is None or p.ticket == ticket))


def add_position(ticket, side, entry, volume=0.01, magic=888111, sl=0.0, tp=0.0):
    s = 1 if side == 0 else -1
    px = S.bid if side == 0 else S.bid + S.spread
    S.positions.append(Pos(ticket=ticket, symbol=next(iter(S.symbols)), type=side, volume=volume, price_open=entry, price_current=px, sl=sl, tp=tp,
                           profit=s * (px - entry) * volume * 100, swap=0.0, magic=magic))


def order_send(r):
    S.orders.append(r)
    if S.reject:
        return NS(retcode=10018, comment="Market closed", order=0, price=0.0)
    if r["action"] == TRADE_ACTION_SLTP:
        for p in S.positions:
            if p.ticket == r["position"]:
                p.sl, p.tp = r["sl"], r["tp"]
    elif "position" in r:
        S.positions = [p for p in S.positions if p.ticket != r["position"]]
    else:
        add_position(1000 + len(S.orders), r["type"], r["price"], r["volume"], r["magic"], r["sl"], r["tp"])
    return NS(retcode=TRADE_RETCODE_DONE, comment="ok", order=1000 + len(S.orders), price=r.get("price", 0.0))
