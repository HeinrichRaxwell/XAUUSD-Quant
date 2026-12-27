import os
import time
import json
import logging
from datetime import datetime, timedelta

import pandas as pd
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

# Import quant engine modules
from xauusd_quant.mt5_bridge import MT5Bridge
from xauusd_quant.data_loader import XauDataLoader
from xauusd_quant.features import FeatureEngineer
from xauusd_quant.ml_model import MODEL_VERSION, XauMLModel
from xauusd_quant.metrics import closed_trade_stats
from xauusd_quant.monte_carlo import MonteCarloEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("QuantServer")
PROB_THRESHOLD = 0.65   # satu ambang untuk semua endpoint, sama dengan run_all.py

app = FastAPI(
    title="XAUUSD Quant AI Trading Engine API",
    description="REST API backend bridging MT5, LightGBM ML Signal, Monte Carlo Price Simulation, and Web Dashboard",
    version="4.0.0"
)

# Enable CORS for React frontend (Vite default port 5173 / 3000 / localhost)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize MT5 Bridge
mt5 = MT5Bridge(symbol="XAUUSDm", magic_number=888111)

@app.get("/")
def read_root():
    return {
        "status": "online",
        "system": "XAUUSD All-In-One Quant Engine",
        "version": MODEL_VERSION,
        "mt5_connected": mt5.is_connected
    }

@app.get("/api/account")
def get_account_info():
    if not mt5.is_connected:
        mt5.connect()
    
    info = mt5.get_account_info()
    if not info:
        return JSONResponse(status_code=503, content={"error": "Failed to connect to MT5 Terminal"})
    
    positions = mt5.get_open_positions()
    floating_pnl = sum(p["profit"] for p in positions) if positions else 0.0
    
    balance = info.get("balance", info.get("Balance", 0.0))
    equity = info.get("equity", info.get("Equity", 0.0))
    margin = info.get("margin", info.get("Margin", 0.0))
    free_margin = info.get("margin_free", info.get("Margin_Free", 0.0))
    
    return {
        "account": info.get("Login"),
        "server": info.get("Server"),
        "currency": info.get("Currency", "USD"),
        "balance": round(float(balance), 2),
        "equity": round(float(equity), 2),
        "margin": round(float(margin), 2),
        "free_margin": round(float(free_margin), 2),
        "floating_pnl": round(float(floating_pnl), 2),
        "active_positions_count": len(positions) if positions else 0
    }

@app.get("/api/positions")
def get_positions():
    if not mt5.is_connected:
        mt5.connect()
    
    positions = mt5.get_open_positions()
    if positions is None:
        return []
    
    formatted = []
    for pos in positions:
        formatted.append({
            "ticket": pos["ticket"],
            "symbol": pos["symbol"],
            "type": "BUY" if pos["type"] == 0 else "SELL",
            "volume": pos["volume"],
            "open_price": round(pos["price_open"], 2),
            "current_price": round(pos["price_current"], 2),
            "sl": round(pos["sl"], 2) if pos["sl"] > 0 else None,
            "tp": round(pos["tp"], 2) if pos["tp"] > 0 else None,
            "profit": round(pos["profit"], 2),
            "swap": round(pos["swap"], 2),
            "magic": pos["magic"]
        })
    return formatted

@app.get("/api/signal")
def get_live_signal():
    try:
        # Load market data & compute features
        loader = XauDataLoader()
        df_raw = loader.fetch_data(symbol="XAUUSDm", count=1500)
        
        fe = FeatureEngineer()
        df_feat = fe.add_features(df_raw)
        
        # Load ML model & get prediction
        model = XauMLModel(prob_threshold=PROB_THRESHOLD)
        if not model.is_trained:
            raise RuntimeError("Model belum dilatih. Jalankan: python run_all.py --retrain")
        latest_probs = model.predict_proba(df_feat.tail(1)).iloc[-1].to_list()  # [P(SELL), P(NEUTRAL), P(BUY)]
        
        prob_sell = float(latest_probs[0])
        prob_neutral = float(latest_probs[1])
        prob_buy = float(latest_probs[2])
        
        # Determine signal state & true max confidence percentage
        if prob_buy >= PROB_THRESHOLD:
            sig_state = "BUY"
            max_conf = prob_buy
        elif prob_sell >= PROB_THRESHOLD:
            sig_state = "SELL"
            max_conf = prob_sell
        else:
            sig_state = "NEUTRAL"
            max_conf = max(prob_sell, prob_neutral, prob_buy)
        
        # Monte Carlo Price Target Simulation (10,000 runs)
        mc_engine = MonteCarloEngine()
        price_mc = mc_engine.run_price_monte_carlo(df_feat, forecast_bars=10, num_simulations=10000)
        
        latest_bar = df_feat.iloc[-1]
        curr_price = float(latest_bar["Close"])
        atr_val = float(latest_bar["ATR"])
        harmonic_score = float(latest_bar.get("Harmonic_Fib_Score", 0.0))
        macro_press = latest_bar.get("Macro_Pressure")
        
        return {
            "symbol": "XAUUSDm",
            "timeframe": "H1",
            "current_price": round(curr_price, 2),
            "atr_14": round(atr_val, 2),
            "ml_signal": sig_state,
            "confidence_pct": round(max_conf * 100, 1),
            "probabilities": {
                "sell": round(prob_sell * 100, 1),
                "neutral": round(prob_neutral * 100, 1),
                "buy": round(prob_buy * 100, 1)
            },
            "monte_carlo": {
                "direction": price_mc["Drift_Direction"],
                "prob_up_pct": price_mc["Prob_Up_%"],
                "drift_t_stat": price_mc["Drift_T_Stat"],
                "p10_target": round(price_mc["P10_Price"], 2),
                "p50_target": round(price_mc["P50_Price"], 2),
                "p90_target": round(price_mc["P90_Price"], 2)
            },
            "technical_indicators": {
                "rsi_wilder": round(float(latest_bar["RSI"]), 2),
                "adx_14": round(float(latest_bar["ADX14"]), 2),
                "ema20": round(float(latest_bar["EMA20"]), 2),
                "ema50": round(float(latest_bar["EMA50"]), 2),
                "harmonic_fib_score": round(harmonic_score, 4),
                "macro_pressure": round(float(macro_press), 4) if macro_press is not None else None
            },
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        }
    except Exception as e:
        logger.error(f"Error computing live signal: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/chart_data")
def get_chart_data(tolerance: float = 0.05):
    """Returns 100% structured JSON for TradingView Lightweight Charts canvas via HarmonicQuantEngine."""
    try:
        from xauusd_quant.harmonic_quant_engine import (
            find_harmonic_pattern,
            calculate_prz,
            draw_monte_carlo_projection
        )
        
        loader = XauDataLoader()
        df_raw = loader.fetch_data(symbol="XAUUSDm", count=200)
        
        fe = FeatureEngineer()
        df_feat = fe.add_features(df_raw)
        
        # Deduplicate & sort strictly ascending by time
        if "time" in df_feat.columns:
            df_feat = df_feat.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
        
        # Prepare OHLC series formatted for Lightweight Charts (UNIX timestamp seconds)
        candles = []
        seen_ts = set()
        for idx, row in df_feat.iterrows():
            ts = int(pd.to_datetime(row["time"]).timestamp()) if "time" in row else int(idx.timestamp())
            if ts not in seen_ts:
                seen_ts.add(ts)
                candles.append({
                    "time": ts,
                    "open": round(float(row["Open"]), 2),
                    "high": round(float(row["High"]), 2),
                    "low": round(float(row["Low"]), 2),
                    "close": round(float(row["Close"]), 2),
                    "volume": round(float(row.get("Volume", row.get("tick_volume", 0))), 2)
                })

        # 1. Harmonic Pattern Detection & Fibonacci Validation
        pat_data = find_harmonic_pattern(df_feat, tolerance=tolerance)
        price_mc = MonteCarloEngine().run_price_monte_carlo(df_feat, forecast_bars=25)
        direction = pat_data["direction"] if pat_data else price_mc["Drift_Direction"]
        xabcd_points = pat_data["points"] if pat_data else []

        # 2. PRZ Level Calculation
        levels = calculate_prz(pat_data, df_feat, direction=direction)
        levels["monte_target"] = price_mc["P50_Price"]

        # 3. Monte Carlo Projection Curve (Extended 25 Future Bars)
        mc_line = draw_monte_carlo_projection(df_feat, forecast_bars=25)

        # Add future timestamps to candles array so lightweight-charts timeScale registers future bars
        last_close = candles[-1]["close"]
        future_candles = []
        for p in mc_line[1:]:
            future_candles.append({
                "time": p["time"],
                "open": last_close,
                "high": last_close,
                "low": last_close,
                "close": last_close
            })
        all_candles = candles + future_candles

        # 4. Diagonal Fibonacci Lines
        fib_lines = []
        if pat_data and len(pat_data["points"]) == 5:
            pts = {p["label"]: p for p in pat_data["points"]}
            r = pat_data["ratios"]
            fib_lines = [{"label": f"{r[k]:.3f}", "ratio": k, "color": c, "points": [pts[a], pts[b]]} for a, b, k, c in
                         (("X", "B", "ab_xa", "#38bdf8"), ("A", "C", "bc_ab", "#38bdf8"), ("B", "D", "cd_bc", "#38bdf8"), ("X", "D", "ad_xa", "#f59e0b"))]

        return {
            "candles": all_candles,
            "raw_candles_count": len(candles),
            "xabcd_points": xabcd_points,
            "monte_carlo_line": mc_line,
            "fib_lines": fib_lines,
            "direction": direction,
            "pattern_name": pat_data["pattern_name"] if pat_data else None,
            "levels": levels,
            "tolerance": tolerance,
        }
    except Exception as e:
        logger.error(f"Error in /api/chart_data: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/analyze")
def trigger_analysis():
    """Triggers real-time Quant Analysis, generates signal chart, and returns complete analysis payload."""
    try:
        from xauusd_quant.chart_generator import generate_quant_chart
        
        loader = XauDataLoader()
        df_raw = loader.fetch_data(symbol="XAUUSDm", count=1500)
        
        fe = FeatureEngineer()
        df_feat = fe.add_features(df_raw)
        
        model = XauMLModel(prob_threshold=PROB_THRESHOLD)
        if not model.is_trained:
            raise RuntimeError("Model belum dilatih. Jalankan: python run_all.py --retrain")
        latest_probs = model.predict_proba(df_feat.tail(1)).iloc[-1].to_list()
        
        prob_sell = float(latest_probs[0])
        prob_neutral = float(latest_probs[1])
        prob_buy = float(latest_probs[2])
        
        mc_engine = MonteCarloEngine()
        price_mc = mc_engine.run_price_monte_carlo(df_feat, forecast_bars=10, num_simulations=10000)
        
        # Generate chart
        chart_file = generate_quant_chart(df_feat, price_mc, output_path="output/telegram_signal_chart.png")
        
        latest_bar = df_feat.iloc[-1]
        curr_price = float(latest_bar["Close"])
        atr_val = float(latest_bar["ATR"])
        direction = price_mc["Drift_Direction"]   # diganti arah ML di bawah kalau ada sinyal
        
        if prob_buy >= PROB_THRESHOLD:
            rec_action = "BUY NOW"
            rec_dir = "BULL"
            conf_val = round(prob_buy * 100, 1)
        elif prob_sell >= PROB_THRESHOLD:
            rec_action = "SELL NOW"
            rec_dir = "BEAR"
            conf_val = round(prob_sell * 100, 1)
        else:
            rec_action = "HOLD / WATCH"
            rec_dir = "NEUTRAL"
            conf_val = round(max(prob_sell, prob_neutral, prob_buy) * 100, 1)
            
        direction = {"BULL": "BUY", "BEAR": "SELL"}.get(rec_dir, direction)   # level mengikuti arah rekomendasi
        side = 1 if direction == "BUY" else -1
        level = lambda k: curr_price + side * k * atr_val
        prz_tp1, prz_tp2, prz_tp3 = level(1.5), level(2.5), level(4.0)    # semua TP di sisi untung
        entry_lvl, tp_lvl, sl_lvl = curr_price, level(model.tp_mult), level(-model.sl_mult)

        return {
            "status": "success",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "final_recommendation": {
                "direction": rec_dir,
                "action": rec_action,
                "timeframe": "H1",
                "confidence_pct": conf_val,
                "current_price": round(curr_price, 2)
            },
            "levels": {
                "prz_tp1": round(prz_tp1, 2),
                "prz_tp2": round(prz_tp2, 2),
                "prz_tp3": round(prz_tp3, 2),
                "monte_target": round(price_mc["P50_Price"], 2),
                "tp": round(tp_lvl, 2),
                "entry": round(entry_lvl, 2),
                "sl": round(sl_lvl, 2)
            },
            "technical_breakdown": {
                "score_pct": conf_val,
                "bias": rec_dir,
                "rsi_wilder": round(float(latest_bar["RSI"]), 2),
                "adx_14": round(float(latest_bar["ADX14"]), 2),
                "harmonic_score": round(float(latest_bar.get("Harmonic_Fib_Score", 0.0)), 4)
            },
            "monte_carlo_stats": {
                "direction": price_mc["Drift_Direction"],
                "p10": round(price_mc["P10_Price"], 2),
                "p50": round(price_mc["P50_Price"], 2),
                "p90": round(price_mc["P90_Price"], 2),
                "prob_up_pct": price_mc["Prob_Up_%"]
            },
            "chart_url": "/api/chart"
        }
    except Exception as e:
        logger.error(f"Error in /api/analyze: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/chart")
def get_chart_image():
    chart_path = os.path.abspath("output/telegram_signal_chart.png")
    if os.path.exists(chart_path):
        return FileResponse(chart_path, media_type="image/png", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
    else:
        raise HTTPException(status_code=404, detail="Signal chart PNG not found")

@app.post("/api/close_position/{ticket}")
def close_single_position(ticket: int):
    if not mt5.is_connected:
        mt5.connect()
    
    success = mt5.close_position(ticket)
    if success:
        return {"status": "success", "message": f"Closed position #{ticket}"}
    else:
        raise HTTPException(status_code=400, detail=f"Failed to close position #{ticket}")

@app.post("/api/close_all")
def close_all_positions():
    if not mt5.is_connected:
        mt5.connect()
    
    positions = mt5.get_open_positions()
    if not positions:
        return {"status": "info", "message": "No active positions to close"}
    
    closed = 0
    for pos in positions:
        if mt5.close_position(pos["ticket"]):
            closed += 1
            
    return {"status": "success", "closed_count": closed, "total": len(positions)}

@app.get("/api/correlation")
def get_correlation_matrix():
    """Korelasi Pearson return H1 dari harga asli. Instrumen yang tidak ada di broker dikirim sebagai null."""
    try:
        loader, assets, closes = XauDataLoader(), ["XAU", "DXY", "US10Y", "SPX", "EUR", "JPY"], {}
        for name, sym in {"XAU": "XAUUSDm", "DXY": "DXYm", "SPX": "US500m", "EUR": "EURUSDm", "JPY": "USDJPYm"}.items():
            try:
                closes[name] = loader.fetch_data(symbol=sym, count=500)["Close"]
            except RuntimeError:
                logger.warning("Korelasi: %s tidak tersedia", sym)
        if "XAU" not in closes:
            return {}
        ret = pd.DataFrame(closes).dropna().pct_change().dropna()
        if "JPY" in ret:
            ret["JPY"] = -ret["JPY"]    # kekuatan yen, bukan USDJPY
        corr = ret.corr()
        val = lambda a, b: round(float(corr.loc[a, b]), 2) if a in corr and b in corr else None
        return {"matrix": {a: {b: val(a, b) for b in assets} for a in assets}, "assets": assets, "bars": len(ret),
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")}
    except Exception as e:
        logger.error(f"Error computing correlation matrix: {e}")
        return {"error": str(e)}

@app.get("/api/portfolio_analytics")
def get_portfolio_analytics():
    """Computes 100% real portfolio analytics & 1Y Walk-Forward Equity Curve from MT5 account & trade deal history."""
    try:
        if not mt5.is_connected:
            return {
                "is_connected": False,
                "data_source": "MT5 REAL ACCOUNT HISTORY",
                "equity_curve": [],
                "error": "MT5 Terminal Offline or Disconnected"
            }

        info = mt5.get_account_info()
        if not info:
            return {
                "is_connected": False,
                "data_source": "MT5 REAL ACCOUNT HISTORY",
                "equity_curve": [],
                "error": "Failed to fetch MT5 account info"
            }

        balance, equity, free_margin = (float(info[k]) for k in ("Balance", "Equity", "Margin_Free"))

        # Fetch 1-Year closed deal history from MT5
        from_date = datetime.now() - timedelta(days=365)
        to_date = datetime.now()

        # Deal BUY/SELL saja (type 0/1); setoran dan penarikan bukan hasil trading. entry 1/2/3 = penutupan posisi.
        deals = sorted((d for d in mt5.history_deals_get(from_date, to_date) if d.get("type") in (0, 1)), key=lambda d: d["time"])
        fees = lambda d: float(d.get("profit", 0)) + float(d.get("swap", 0)) + float(d.get("commission", 0)) + float(d.get("fee", 0))
        by_position, closed = {}, []
        for d in deals:                      # komisi deal masuk ikut dihitung di hasil posisinya
            pid = d.get("position_id", d.get("ticket"))
            by_position[pid] = by_position.get(pid, 0.0) + fees(d)
            if d.get("entry", 0) in (1, 2, 3):
                closed.append((int(d["time"]), by_position.pop(pid)))
        k = closed_trade_stats([p for _, p in closed], [t for t, _ in closed], balance)
        equity_curve = [{"time": t, "date": time.strftime("%Y-%m-%d %H:%M", time.gmtime(t)), "equity": round(float(e), 2), "pnl": round(p, 2)}
                        for (t, p), e in zip(closed, k["equity"])]
        pf = k["profit_factor"]

        return {
            "is_connected": True,
            "data_source": "MT5 REAL ACCOUNT & TRADE DEALS",
            "account_number": info.get("Login"),
            "server": info.get("Server"),
            "currency": info.get("Currency", "USD"),
            "balance": round(balance, 2),
            "equity": round(equity, 2),
            "free_margin": round(free_margin, 2),
            "net_pnl": round(k["net_pnl"], 2),
            "win_rate_pct": round(k["win_rate_pct"], 1),
            "profit_factor": round(pf, 2) if pf != float("inf") else None,
            "sharpe_ratio": round(k["sharpe_ratio"], 2),
            "max_drawdown_pct": round(k["max_drawdown_pct"], 2),
            "total_closed_trades": len(closed),
            "equity_curve": equity_curve
        }
    except Exception as e:
        logger.error(f"Error computing portfolio analytics: {e}")
        return {
            "is_connected": False,
            "equity_curve": [],
            "error": f"Backend Error: {str(e)}"
        }

@app.get("/api/market_intelligence")
def get_market_intelligence():
    """Belum ada sumber berita. Dulu endpoint ini mengirim judul berita karangan yang ditulis di kode."""
    return {"news": [], "calendar": [], "source": None}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
