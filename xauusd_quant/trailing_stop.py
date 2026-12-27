import logging

logger = logging.getLogger(__name__)


class TrailingStopManager:
    """Menjalankan MT5Bridge.manage_trailing_stop untuk semua posisi bot. Rumusnya satu: risk.ratchet_stop."""

    def __init__(self, bridge):
        self.bridge = bridge

    def manage_positions(self, current_atr: float = 0.0) -> list:
        return [p["ticket"] for p in self.bridge.get_bot_active_positions() if self.bridge.manage_trailing_stop(p)]
