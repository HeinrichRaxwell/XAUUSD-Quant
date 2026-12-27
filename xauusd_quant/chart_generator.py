import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

from xauusd_quant.harmonic_quant_engine import find_harmonic_pattern


def generate_quant_chart(df: pd.DataFrame, mc_results: dict, output_path: str = "output/telegram_signal_chart.png") -> str:
    """
    Generates an authentic XAUUSD Quant TradingView-Style Candlestick Chart:
    - Real Candlestick OHLC bars (Green = Bullish, Red = Bearish)
    - Direction-aware TP/SL/PRZ/Entry levels (SELL: TP below, SL above; BUY: TP above, SL below)
    - XABCD overlay hanya kalau rasionya cocok (mesin yang sama dengan dashboard: harmonic_quant_engine)
    - Direction-aware Supply/Demand Zone shading
    - Monte Carlo P50 future projection curve
    - Right-side price badges for all key levels
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    # 1. Dark Theme Configuration
    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(10, 7))
    fig.patch.set_facecolor('#0d0e12')
    ax.set_facecolor('#131722')

    plot_df = df.tail(60).copy()
    plot_df["time"] = pd.to_datetime(plot_df["time"] if "time" in plot_df.columns else plot_df.index)
    plot_df = plot_df.reset_index(drop=True)
    n_bars = len(plot_df)

    opens  = plot_df["Open"].values
    highs  = plot_df["High"].values
    lows   = plot_df["Low"].values
    closes = plot_df["Close"].values

    # 2. Draw Candlesticks (OHLC)
    width  = 0.55
    for i in range(n_bars):
        c_open, c_high, c_low, c_close = opens[i], highs[i], lows[i], closes[i]
        color = '#26a69a' if c_close >= c_open else '#ef5350'
        ax.plot([i, i], [c_low, c_high], color=color, linewidth=1.2)
        rect_bottom = min(c_open, c_close)
        rect_height = max(abs(c_close - c_open), 0.05)
        rect = patches.Rectangle((i - width / 2, rect_bottom), width, rect_height,
                                  facecolor=color, edgecolor=color)
        ax.add_patch(rect)

    # 3. Direction-aware Key Price Levels
    curr_close = closes[-1]
    atr_val    = plot_df["ATR"].iloc[-1] if "ATR" in plot_df.columns else 4.50
    direction  = mc_results.get("Drift_Direction", "BUY")

    if direction == "SELL":
        tp_level    = curr_close - (1.6 * atr_val)   # TP below price for SELL
        sl_level    = curr_close + (1.5 * atr_val)   # SL above price for SELL
        prz_tp2     = curr_close - (2.5 * atr_val)
        entry_level = curr_close                      # order pasar, masuk di harga sekarang
        prz_tp3     = curr_close - (4.0 * atr_val)   # semua TP di sisi untung
        zone_label  = "SUPPLY ZONE"
        zone_bottom = max(highs) - (max(highs) - min(lows)) * 0.22
        zone_top    = max(highs)
        zone_color  = '#2d1b1b'
        zone_text_color = '#f87171'
    else:  # BUY
        tp_level    = curr_close + (1.6 * atr_val)
        sl_level    = curr_close - (1.5 * atr_val)
        prz_tp2     = curr_close + (2.5 * atr_val)
        entry_level = curr_close
        prz_tp3     = curr_close + (4.0 * atr_val)
        zone_label  = "DEMAND ZONE"
        zone_bottom = min(lows)
        zone_top    = min(lows) + (max(highs) - min(lows)) * 0.20
        zone_color  = '#1e293b'
        zone_text_color = '#94a3b8'

    # Monte Carlo P50 Target
    monte_target = float(mc_results["P50_Price"]) if "P50_Price" in mc_results else (
        curr_close - (1.8 * atr_val) if direction == "SELL" else curr_close + (1.8 * atr_val)
    )

    # 4. Draw Direction-aware Zone Box
    ax.axhspan(zone_bottom, zone_top, color=zone_color, alpha=0.6)
    ax.text(n_bars * 0.45, (zone_bottom + zone_top) / 2,
            f"{zone_label} (\\${zone_bottom:,.2f} - \\${zone_top:,.2f})",
            color=zone_text_color, fontsize=9, fontweight='bold', ha='center', va='center')

    # 5. Pola harmonik (digambar hanya kalau rasionya benar-benar cocok)
    pat = find_harmonic_pattern(plot_df)
    if pat:
        piv_t = {int(pd.Timestamp(t).timestamp()): k for k, t in enumerate(plot_df["time"])}
        xs, ps = [piv_t[p["time"]] for p in pat["points"]], [p["price"] for p in pat["points"]]
        ax.plot(xs, ps, color='#f59e0b', linewidth=2.2, marker='o', markersize=5, label="Harmonic XABCD")
        for lbl, xi, xp in zip("XABCD", xs, ps):
            ax.text(xi, xp, f" {lbl} ", color='#ffffff', fontsize=8.5, fontweight='bold', ha='center',
                    bbox=dict(boxstyle="circle,pad=0.2", facecolor="#f59e0b", edgecolor="none", alpha=0.85))
        r = pat["ratios"]
        for a_, b_, key in ((0, 2, "ab_xa"), (1, 3, "bc_ab"), (2, 4, "cd_bc"), (0, 4, "ad_xa")):
            ax.plot([xs[a_], xs[b_]], [ps[a_], ps[b_]], color='#38bdf8', linestyle=':', linewidth=1.2, alpha=0.85)
            ax.text((xs[a_] + xs[b_]) / 2, (ps[a_] + ps[b_]) / 2, f"{r[key]:.3f}", color='#38bdf8', fontsize=7.5, fontweight='bold', ha='center')
        ax.text((xs[3] + xs[4]) / 2, (ps[3] + ps[4]) / 2 + (atr_val * 0.2), f"{pat['pattern_name'].upper()} {pat['direction']}",
                color='#f59e0b', fontsize=8, fontweight='bold', ha='center',
                bbox=dict(boxstyle="round,pad=0.25", facecolor="#1e293b", edgecolor="#f59e0b", alpha=0.85))

    # 6. Monte Carlo Future Projection Curve
    future_x   = np.linspace(n_bars - 1, n_bars + 12, 20)
    future_y = np.linspace(curr_close, monte_target, 20)
    ax.plot(future_x, future_y, color='#38bdf8', linestyle='--', linewidth=2.5,
            label="Monte Carlo P50 Projection")

    # 6.5 Draw Risk/Reward Shaded Profit/Loss Boxes (Matching Target Screenshot 141036)
    if direction == "SELL":
        ax.axhspan(tp_level, entry_level, xmin=0.75, xmax=0.96, color='#065f46', alpha=0.30)
        ax.axhspan(entry_level, sl_level, xmin=0.75, xmax=0.96, color='#991b1b', alpha=0.30)
    else:
        ax.axhspan(entry_level, tp_level, xmin=0.75, xmax=0.96, color='#065f46', alpha=0.30)
        ax.axhspan(sl_level, entry_level, xmin=0.75, xmax=0.96, color='#991b1b', alpha=0.30)

    # 7. Horizontal Level Dashed Lines
    ax.axhline(tp_level,    color='#26a69a', linestyle='--', linewidth=1.2)
    ax.axhline(monte_target, color='#3b82f6', linestyle='--', linewidth=1.2)
    ax.axhline(entry_level, color='#eab308', linestyle='--', linewidth=1.2)
    ax.axhline(sl_level,    color='#ef5350', linestyle='--', linewidth=1.2)

    # 8. Right-Side Level Badges
    badge_x = n_bars + 0.5
    badges = [
        ("PRZ TP2", prz_tp2,     "#ef4444"),
        ("Monte",   monte_target, "#3b82f6"),
        ("TP",      tp_level,    "#26a69a"),
        ("Entry",   entry_level, "#eab308"),
        ("PRZ TP3", prz_tp3,     "#a855f7"),
        ("SL",      sl_level,    "#ef4444"),
    ]

    for label, val, bg_color in badges:
        ax.text(badge_x, val, f"{label:<7} {val:>8.2f}",
                color='#ffffff', fontsize=8, fontweight='bold', va='center',
                bbox=dict(boxstyle="round,pad=0.35", facecolor=bg_color, edgecolor="none", alpha=0.9))

    # 9. Formatting
    ax.set_xlim(-1, n_bars + 11)
    ax.set_ylim(min(lows) * 0.995, max(highs) * 1.008)
    dir_tag = "[SELL BIAS]" if direction == "SELL" else "[BUY BIAS]"
    ax.set_title(f"XAUUSD QUANT ANALYZER | {dir_tag}", fontsize=11,
                 fontweight='bold', color="#ffffff", pad=12)
    ax.set_ylabel("Gold Price USD ($)", fontsize=10, color="#94a3b8")
    ax.grid(True, alpha=0.12, color='#334155')

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, facecolor=fig.get_facecolor(), edgecolor='none')
    plt.close()
    return output_path

