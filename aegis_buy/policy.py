"""Local spend policy — hard caps the wallet's downside before any payment."""
import json
import os
from urllib.parse import urlparse

DEFAULT_PATH = "~/.aegis-buy/policy.json"
# Aegis's real tier ladder, from aegis/verify.py:159-163 —
#   trusted >=80 (and delivery_rate >=0.8) > verified >=60 > provisional >=35
#   > flagged >=1 > unverified 0
# "verified" and "flagged" were MISSING here, so TIER_RANK.get(tier, 0)
# scored every verified service as 0 and the default min_tier="provisional"
# blocked them. That was 1,909 of 2,500 registry services — 76% — refused by
# the client whose whole job is to buy from them. Found 2026-07-28.
TIER_RANK = {"unverified": 0, "flagged": 1, "provisional": 2, "verified": 3, "trusted": 4}
TRUST_MODES = ("basic", "strict", "off")


def _host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def _domain_match(host: str, domain: str) -> bool:
    d = domain.lower().lstrip(".")
    return host == d or host.endswith("." + d)


class SpendPolicy:
    """Spend policy loaded from JSON. All checks are local and free."""

    def __init__(self, max_per_call_usd: float = 0.05, max_per_day_usd: float = 1.00,
                 max_total_usd: float | None = None, min_tier: str = "provisional",
                 allow_domains: list | None = None, deny_domains: list | None = None,
                 trust_mode: str = "basic", ledger=None):
        self.max_per_call_usd = float(max_per_call_usd)
        self.max_per_day_usd = float(max_per_day_usd)
        self.max_total_usd = None if max_total_usd is None else float(max_total_usd)
        if min_tier not in TIER_RANK:
            raise ValueError(f"min_tier must be one of {sorted(TIER_RANK)}")
        self.min_tier = min_tier
        self.allow_domains = list(allow_domains or [])
        self.deny_domains = list(deny_domains or [])
        if trust_mode not in TRUST_MODES:
            raise ValueError(f"trust_mode must be one of {TRUST_MODES}")
        self.trust_mode = trust_mode
        self.ledger = ledger  # wired by BuyClient; used for day/total spend

    @classmethod
    def load(cls, path: str | None = None, ledger=None) -> "SpendPolicy":
        """Load from JSON file. Missing file -> safe defaults.

        Path resolution: explicit arg > env AEGIS_BUY_POLICY > ~/.aegis-buy/policy.json
        """
        p = path or os.environ.get("AEGIS_BUY_POLICY") or DEFAULT_PATH
        p = os.path.expanduser(p)
        cfg = {}
        if os.path.exists(p):
            with open(p) as f:
                cfg = json.load(f)
        known = {"max_per_call_usd", "max_per_day_usd", "max_total_usd", "min_tier",
                 "allow_domains", "deny_domains", "trust_mode"}
        return cls(**{k: v for k, v in cfg.items() if k in known}, ledger=ledger)

    def check(self, url: str, price_usd: float, tier: str | None = None) -> tuple[bool, str]:
        """Return (allowed, reason). Never raises on bad input — blocks instead."""
        host = _host_of(url)
        if not host:
            return False, f"cannot parse host from url: {url!r}"

        for d in self.deny_domains:
            if _domain_match(host, d):
                return False, f"domain '{host}' is on deny list ({d})"
        if self.allow_domains and not any(_domain_match(host, d) for d in self.allow_domains):
            return False, f"domain '{host}' not on allow list"

        if price_usd is None:
            return False, "price unknown — refusing to pay blind"
        try:
            price = float(price_usd)
        except (TypeError, ValueError):
            return False, f"unparseable price: {price_usd!r}"
        if price < 0:
            return False, f"negative price: {price}"
        if price > self.max_per_call_usd + 1e-9:
            return False, f"price ${price:.6f} exceeds max_per_call_usd ${self.max_per_call_usd:.6f}"

        if self.ledger is not None:
            day = self.ledger.day_spend()
            if day + price > self.max_per_day_usd + 1e-9:
                return False, (f"would exceed max_per_day_usd ${self.max_per_day_usd:.6f} "
                               f"(spent ${day:.6f} today + ${price:.6f})")
            if self.max_total_usd is not None:
                total = self.ledger.total_spend()
                if total + price > self.max_total_usd + 1e-9:
                    return False, (f"would exceed max_total_usd ${self.max_total_usd:.6f} "
                                   f"(spent ${total:.6f} total + ${price:.6f})")

        if tier == "flagged":
            return False, "service is FLAGGED by the trust gate — always blocked"
        if self.trust_mode != "off" and tier is not None:
            if TIER_RANK.get(tier, 0) < TIER_RANK[self.min_tier]:
                return False, f"trust tier '{tier}' below min_tier '{self.min_tier}'"

        return True, "ok"
