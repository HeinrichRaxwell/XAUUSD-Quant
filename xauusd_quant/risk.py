"""Rumus risiko yang dipakai BERSAMA oleh bot live dan backtester, supaya hasilnya setara."""
import math


def lot_for_risk(balance: float, risk_pct: float, sl_dist: float, value_per_dollar: float = 100.0,
                 vol_min: float = 0.01, vol_step: float = 0.01, vol_max: float = 100.0,
                 max_risk_pct: float = 0.03) -> float:
    """Ukuran lot untuk risiko tertentu.

    value_per_dollar = untung/rugi 1 lot (dalam mata uang akun) kalau emas bergerak $1.
      Standard: 100. Di MT5 ambil dari trade_tick_value / trade_tick_size, jadi akun Cent ikut benar.
    Lot dibulatkan KE BAWAH. Kalau lot minimum saja melewati max_risk_pct, hasilnya 0 = jangan masuk.
    """
    if balance <= 0 or sl_dist <= 0 or value_per_dollar <= 0:
        return 0.0
    loss_per_lot = sl_dist * value_per_dollar
    lot = math.floor(balance * risk_pct / loss_per_lot / vol_step + 1e-9) * vol_step
    if lot < vol_min:
        if vol_min * loss_per_lot > balance * max_risk_pct:
            return 0.0
        lot = vol_min
    return round(min(lot, vol_max), 8)


# (gerak harga minimal, kunci) dalam $ per oz. Dulu dibandingkan dengan PROFIT uang, jadi salah begitu lot bukan 0.01.
RATCHET_TIERS = ((15.0, 12.0), (10.0, 7.0), (5.0, 2.5))


def ratchet_stop(is_buy: bool, entry: float, price: float, current_sl: float, min_dist: float = 0.5,
                 tiers=RATCHET_TIERS):
    """SL baru menurut tangga pengunci untung, atau None kalau tidak perlu digeser.

    price = harga yang dipakai menutup posisi (bid untuk BUY, ask untuk SELL). SL hanya maju, tidak pernah mundur.
    """
    side = 1.0 if is_buy else -1.0
    move = side * (price - entry)
    lock = next((l for need, l in tiers if move >= need - 1e-9), None)
    if lock is None:
        return None
    target = entry + side * lock
    limit = price - side * min_dist
    target = min(target, limit) if is_buy else max(target, limit)
    if current_sl and side * (target - current_sl) <= 1e-9:
        return None
    return target


def breakeven_probability(sl_mult: float, tp_mult: float, cost_mult: float = 0.0) -> float:
    """Peluang menang minimum supaya nilai harapan >= 0. Semua dalam kelipatan ATR.

    p*(TP - biaya) - (1-p)*(SL + biaya) = 0  ->  p = (SL + biaya) / (SL + TP)
    """
    return (sl_mult + cost_mult) / (sl_mult + tp_mult)
