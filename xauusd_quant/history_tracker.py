import csv
import json
import logging
import os
from datetime import datetime

logger = logging.getLogger(__name__)

# Kolom tetap. Dulu tiap kejadian menulis urutan kolomnya sendiri, jadi angka masuk ke kolom yang salah.
COLUMNS = ["Timestamp", "Event", "Ticket", "Symbol", "Type", "Volume", "Price_Open", "Price_Current", "SL", "TP", "Profit_USD", "Status"]
ALIASES = {"ticket": "Ticket", "symbol": "Symbol", "type": "Type", "volume": "Volume", "price": "Price_Open", "price_open": "Price_Open",
           "price_current": "Price_Current", "sl": "SL", "tp": "TP", "profit": "Profit_USD", "status": "Status"}


class HistoryTracker:
    """Mencatat kejadian trading ke CSV dan ringkasan akun ke JSON."""

    def __init__(self, output_dir: str = "output"):
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)
        self.csv_path = os.path.join(self.output_dir, "trade_events.csv")
        self.json_path = os.path.join(self.output_dir, "account_summary.json")

    def log_trade_event(self, event_type: str, details: dict):
        row = {ALIASES.get(k, k): v for k, v in details.items()}
        row.update(Timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), Event=event_type)
        extra = set(row) - set(COLUMNS)
        if extra:
            logger.debug("[History Tracker] Kolom diabaikan: %s", extra)
        new = not os.path.exists(self.csv_path)
        with open(self.csv_path, "a", newline="") as f:
            w = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow(row)

    def update_account_summary(self, summary: dict):
        with open(self.json_path, "w") as f:
            json.dump({**summary, "Updated_At": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, f, indent=4)
