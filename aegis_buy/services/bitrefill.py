"""Bitrefill MoR adapter (DRY-RUN catalog). Live mode would call Bitrefill's product +
invoice API and poll for the redemption code; that path is intentionally not wired here."""
import hashlib
from . import ServiceAdapter, Quote

_CATALOG = [
    ("giftcard-flowers-25", "1-800-Flowers gift card $25", 25.0, "digital"),
    ("giftcard-flowers-50", "1-800-Flowers gift card $50", 50.0, "digital"),
    ("giftcard-amazon-25", "Amazon gift card $25", 25.0, "digital"),
    ("giftcard-doordash-25", "DoorDash gift card $25", 25.0, "digital"),
    ("giftcard-uber-25", "Uber gift card $25", 25.0, "digital"),
    ("esim-global-1gb", "Global eSIM 1GB / 7d", 4.5, "digital"),
]
class BitrefillAdapter(ServiceAdapter):
    name = "bitrefill"
    def __init__(self, api_key=None, live=False):
        self.api_key = api_key; self.live = live
    def search(self, need, budget, constraints=None):
        need_l = (need or "").lower()
        words = [w for w in need_l.split() if len(w) > 2]
        hits = [Quote("bitrefill", s, t, p, "USDC", d, "USDC-native gift card, digital code delivery (MoR: Bitrefill)")
                for (s, t, p, d) in _CATALOG if (not words or any(w in (s + " " + t).lower() for w in words))]
        return hits or [Quote("bitrefill", s, t, p, "USDC", d, "") for (s, t, p, d) in _CATALOG]
    def verify(self, order):
        code = "DRYRUN-" + hashlib.sha256(order.id.encode()).hexdigest()[:12].upper()
        return {"delivered": True, "type": "redemption_code", "code": code, "note": "simulated delivery (dry-run)"}
