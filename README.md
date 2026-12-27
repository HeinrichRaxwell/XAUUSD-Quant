<div align="center">

  # QuantOS Quantitative Execution System

  **LightGBM & Monte Carlo research framework for Gold (XAUUSD)**

  [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
  [![Python: 3.10+](https://img.shields.io/badge/Python-3.10+-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
  [![FastAPI](https://img.shields.io/badge/API-FastAPI-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
  [![React](https://img.shields.io/badge/Frontend-React_18-61DAFB.svg?logo=react&logoColor=black)](https://reactjs.org/)
  [![MetaTrader 5](https://img.shields.io/badge/Execution-MetaTrader_5-0052FF.svg)](https://www.metatrader5.com/)

</div>

---

## 🏛️ Executive Overview

**QuantOS** is a quantitative trading terminal and automated trade execution system engineered specifically for spot Gold (**XAUUSD**). The system integrates supervised machine learning classification, stochastic Monte Carlo drift modeling, automated harmonic pattern identification, and dynamic session-aware risk management into a unified execution framework.

---

## 📈 Backtest Results

Real Exness XAUUSDm ticks, 2016 to 24 Dec 2026, real spread, walk-forward (the model is always trained on the past and measured on later bars). Profit factor below 1 means a loss.

| Version | M15 | M30 | H1 | H4 |
| :--- | :---: | :---: | :---: | :---: |
| Old version (`main`), threshold 0.65 | 0.83 | 0.87 | 0.86 | 0.85 |
| Old version, zero spread | 0.97 | 0.98 | 0.95 | 0.93 |
| This version, threshold 0.65 (trades) | 1.45 (47) | 0.93 (40) | 1.10 (76) | 0.53 (10) |
| This version, threshold 0.60 (trades) | 1.08 (322) | 0.79 (213) | 1.49 (383) | 1.23 (73) |

**No version has a proven edge.** The best row (H1, 0.60) has a daily t-statistic of 1.05, lost money in 6 of 10 years, and earned all of its net profit in the 2025-2026 gold rally. None of 432 pre-registered variants passed the test. Do not trade this with real money.

> The table that used to be here (61.05% win rate, +117.43%, Sharpe 9.81, labelled "Out-of-Sample") was measured on the same H1 bars the model was trained on, so it said nothing about future performance. Details: [`docs/PERBAIKAN_RUMUS_2026-12-27.md`](docs/PERBAIKAN_RUMUS_2026-12-27.md).

---

## 📋 Sample of Winning Trades

This list contains only winning trades and is **not** a complete record: five orders from 27 July 2026 logged in `output/trading_history.csv` are missing from it. Do not read it as a win rate.

| Type | Volume | Entry Price | Realized PnL | Execution Tag | Session Timestamp |
| :---: | :---: | :---: | :---: | :--- | :---: |
| `SELL` | `0.01 lot` | `$4,122.28` | `+$15.00 USD` | `TP (Target Hit)` | `2026-07-22 13:10` |
| `SELL` | `0.01 lot` | `$4,124.37` | `+$15.00 USD` | `TP (Target Hit)` | `2026-07-22 13:11` |
| `BUY` | `0.01 lot` | `$4,142.26` | `+$15.00 USD` | `TP (Target Hit)` | `2026-07-22 17:36` |
| `BUY` | `0.01 lot` | `$4,138.71` | `+$15.00 USD` | `TP (Target Hit)` | `2026-07-22 17:40` |
| `SELL` | `0.01 lot` | `$4,132.59` | `+$15.00 USD` | `TP (Target Hit)` | `2026-07-22 23:56` |
| `SELL` | `0.01 lot` | `$4,135.52` | `+$15.13 USD` | `TP (Target Hit)` | `2026-07-23 01:00` |
| `SELL` | `0.01 lot` | `$4,137.44` | `+$14.74 USD` | `TP (Target Hit)` | `2026-07-23 01:00` |
| `BUY` | `0.01 lot` | `$4,125.00` | `+$7.76 USD` | `TP (Target Hit)` | `2026-07-23 01:37` |
| `SELL` | `0.01 lot` | `$4,132.31` | `+$15.00 USD` | `TP (Target Hit)` | `2026-07-23 03:22` |
| `SELL` | `0.01 lot` | `$4,057.80` | `+$7.76 USD` | `TP (Target Hit)` | `2026-07-24 19:40` |
| `BUY` | `0.01 lot` | `$4,096.71` | `+$2.94 USD` | `TP (Target Hit)` | `2026-07-27 02:42` |
| `SELL` | `0.01 lot` | `$4,097.90` | `+$8.45 USD` | `TP (Target Hit)` | `2026-07-27 09:06` |
| `BUY` | `0.01 lot` | `$4,088.62` | `+$11.69 USD` | `SL+ (Peak Lock)` | `2026-07-27 13:00` |
| `SELL` | `0.01 lot` | `$4,074.72` | `+$2.50 USD` | `SL+ (Profit Lock)` | `2026-07-27 13:56` |
| `BUY` | `0.01 lot` | `$4,067.55` | `+$5.82 USD` | `SL+ (Profit Lock)` | `2026-07-28 00:12` |
| `SELL` | `0.01 lot` | `$4,065.96` | `+$2.50 USD` | `SL+ (Profit Lock)` | `2026-07-28 00:28` |
| `SELL` | `0.01 lot` | `$4,062.77` | `+$2.50 USD` | `SL+ (Profit Lock)` | `2026-07-28 01:04` |
| `SELL` | `0.01 lot` | `$4,057.28` | `+$8.18 USD` | `SL+ (Peak Lock)` | `2026-07-28 01:36` |
| `SELL` | `0.01 lot` | `$4,046.15` | `+$16.00 USD` | `TP (Target Hit)` | `2026-07-28 02:09` |
| `BUY` | `0.02 lot` | `$4,044.46` | `+$5.00 USD` | `SL+ (Profit Lock)` | `2026-07-28 02:44` |

---

## ⚙️ Core Technical Modules

### 1. Machine Learning Signal Engine (LightGBM)
- **Classifier**: Multi-class LightGBM gradient boosting model configured for 3-class probability estimation (`BUY`, `SELL`, `NEUTRAL`).
- **Feature Space**: 47 causal features (trend, momentum, volatility, candle and swing patterns), scaled by ATR. No macro inputs: the old DXY/US10Y columns were derived from the gold price itself.
- **Confluence Thresholding**: Trades execute when the win probability passes the threshold (default 65%) and the SL/TP break-even probability, and the 100-bar drift points the same way.

### 2. Stochastic Monte Carlo Drift Engine
- **Model**: Geometric Brownian Motion (GBM) fitted to the last 100 log-returns, with exact lognormal quantiles.
- **Metrics**: Drift direction with its t-statistic, probability of a higher close, $P_{10}$/$P_{50}$/$P_{90}$, and block-bootstrap $VaR_{95}$, drawdown and ruin from the trade log.

### 3. Risk & Trailing Stop Engine
- **Position size**: risk % of balance divided by the stop distance, using the broker's tick value (works for Standard and Cent accounts). Rounded down; no trade if even the minimum lot risks more than `--max-risk`.
- **Ratchet**: price moves +$5 → stop locks +$2.50, +$10 → +$7, +$15 → +$12, whatever the lot size.

### 4. Geometric Harmonic Pattern Recognition
- **Engine**: Automated detection for 8 PineScript v5-standard harmonic structures (Gartley, Bat, Alt Bat, Butterfly, Crab, Deep Crab, Cypher, Shark).
- **Geometry Matching**: All leg ratios must fit the pattern within tolerance; otherwise no pattern is reported.

---

## 📐 System Architecture

```
                               ┌───────────────────────────────────┐
                               │  MetaTrader 5 Real-Time Market    │
                               │      Tick & OHLC Data Feed        │
                               └─────────────────┬─────────────────┘
                                                 │
                        ┌────────────────────────┴────────────────────────┐
                        ▼                                                 ▼
          ┌───────────────────────────┐                     ┌───────────────────────────┐
          │  LightGBM Feature Engine  │                     │ Stochastic Monte Carlo    │
          │  (Wilder Swings, RSI, FVG)│                     │ (100-bar GBM Drift)       │
          └─────────────┬─────────────┘                     └─────────────┬─────────────┘
                        │                                                 │
                        └────────────────────────┬────────────────────────┘
                                                 │
                                                 ▼
                                ┌───────────────────────────────────┐
                                │      Confluence Filter Gate       │
                                │   (Probability >= 65% & Drift Sync) │
                                └────────────────┬──────────────────┘
                                                 │
                        ┌────────────────────────┴────────────────────────┐
                        ▼                                                 ▼
          ┌───────────────────────────┐                     ┌───────────────────────────┐
          │    MT5 Auto-Execution     │                     │   Telegram Signal Daemon  │
          │  (Dynamic Trailing Stop)  │                     │   (/status & Chart Report)│
          └───────────────────────────┘                     └───────────────────────────┘
```

---

## 📁 Repository Structure

```
XAUUSD-Quant/
├── server.py                       # FastAPI Microservice Backend & REST API
├── run_all.py                      # Main Quant Execution & Monitoring Loop
├── mt5_live_runner.py              # MT5 Terminal Direct Interface
├── test_telegram.py                # Telemetry Verification Suite
├── requirements.txt                # Python Dependencies Specification
├── LICENSE                         # MIT License
├── .env.example                    # Environment Variables Blueprint
│
├── xauusd_quant/                   # Core Quantitative Library
│   ├── features.py                 # Feature Engineering Suite
│   ├── ml_model.py                 # LightGBM Model Architecture & Training
│   ├── risk.py                     # Lot Sizing & Stop Ratchet (shared live/backtest)
│   ├── metrics.py                  # Performance Statistics
│   ├── monte_carlo.py              # Stochastic Monte Carlo Engine
│   ├── mt5_bridge.py               # Order Management & Trailing Stop Engine
│   ├── harmonic_quant_engine.py    # Harmonic Geometry Classifier
│   ├── chart_generator.py          # High-Resolution Signal Chart Renderer
│   └── telegram_notifier.py        # Telegram Notification Daemon
│
└── dashboard_frontend/             # React Web Dashboard
    ├── src/components/             # UI Components & TradingView Widgets
    └── vite.config.js              # Vite Build Configuration
```

---

## 🛠️ Installation & Setup

### Prerequisites
- **Python**: 3.10 or higher
- **Node.js**: 18.0 or higher
- **Broker**: MetaTrader 5 Terminal connected to a valid broker account

### 1. Environment Configuration

```bash
# Clone repository
git clone https://github.com/HeinrichRaxwell/XAUUSD-Quant.git
cd XAUUSD-Quant

# Install Python requirements
pip install -r requirements.txt

# Create environment configuration
cp .env.example .env
```

### 2. Launch Backend REST API

```bash
python -m uvicorn server:app --host 0.0.0.0 --port 8000
```

### 3. Launch Frontend Web Dashboard

```bash
cd dashboard_frontend
npm install
npm run dev
```

Dashboard interface accessible at `http://localhost:5173`.

### 4. Execute Continuous Quant Loop

```bash
python run_all.py --retrain          # train on the latest closed H1 bars, one pass
python run_all.py --threshold 0.65 --risk 0.01 --loop
python main.py --timeframe M30       # walk-forward backtest (M15, M30, H1, H4, D1)
python -m pytest tests               # no MT5 needed
```

---

## 📱 Telegram Command Suite

- `/status` : Generates live Monte Carlo distribution, ML confidence score, and signal chart.
- `/balance`: Displays account balance, equity, margin utilization, and floating drawdown.
- `/positions`: Lists active orders with current PnL and Stop Loss thresholds.
- `/closeall`: Emergency order termination across all active positions.

---

## 📄 License & Disclaimer

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for complete terms.

> **Risk Disclaimer**: Trading financial instruments such as spot Gold (XAUUSD) involves substantial risk of capital loss. Empirical backtest performance and stochastic simulations do not guarantee future performance.
