"""Pre-payment trust gate — ask the Aegis hub about a service BEFORE paying it.

basic  : free signals — GET /discover?query=<host>, fallback /registry.json preview.
strict : paid GET /trust?url= ($0.002) through the client's OWN payment flow,
         so the check itself is policy-capped and ledgered.
off    : skip (policy price caps still apply).
"""
import os
import time
from urllib.parse import urlparse

import httpx

DEFAULT_HUB = "https://aegis.borisinc.com"
CACHE_TTL = 600  # 10 minutes


def _host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


class TrustGate:
    def __init__(self, hub: str | None = None, mode: str = "basic",
                 pay_get=None, http_get=None, timeout: float = 15.0):
        """pay_get(url, params) -> client-result dict; used only in strict mode.
        http_get is injectable for tests; defaults to httpx.get."""
        self.hub = (hub or os.environ.get("AEGIS_HUB") or DEFAULT_HUB).rstrip("/")
        self.mode = mode
        self.pay_get = pay_get
        self.http_get = http_get or (lambda url, params=None: httpx.get(
            url, params=params, timeout=timeout, follow_redirects=True))
        self._cache: dict[str, tuple[float, dict]] = {}

    def _match(self, services: list, host: str) -> dict | None:
        for s in services or []:
            if _host_of(s.get("url") or "") == host:
                return {"tier": s.get("tier") or "unverified",
                        "trust_score": s.get("trust_score"),
                        "name": s.get("name"), "url": s.get("url")}
        return None

    def check(self, url: str) -> dict:
        """Return {tier, trust_score, source, ...}. Never raises."""
        if self.mode == "off":
            return {"tier": None, "trust_score": None, "source": "off"}
        host = _host_of(url)
        if not host:
            return {"tier": "unverified", "trust_score": None, "source": "bad-url"}

        hit = self._cache.get(host)
        if hit and time.time() - hit[0] < CACHE_TTL:
            return hit[1]

        info = self._strict(url) if self.mode == "strict" else self._basic(host)
        self._cache[host] = (time.time(), info)
        return info

    def _basic(self, host: str) -> dict:
        info = None
        try:
            r = self.http_get(f"{self.hub}/discover", params={"query": host})
            if r.status_code == 200:
                info = self._match(r.json().get("results"), host)
        except Exception:
            pass
        if info is None:
            try:
                r = self.http_get(f"{self.hub}/registry.json", params=None)
                if r.status_code == 200:
                    info = self._match(r.json().get("services"), host)
            except Exception:
                pass
        if info is None:
            info = {"tier": "unverified", "trust_score": None, "source": "unknown-to-aegis"}
        else:
            info["source"] = "aegis-free-signals"
        return info

    def _strict(self, url: str) -> dict:
        if self.pay_get is None:
            return {"tier": "unverified", "trust_score": None,
                    "source": "strict-unavailable (no payment client)"}
        try:
            res = self.pay_get(f"{self.hub}/trust", {"url": url})
            data = res.get("data") if isinstance(res, dict) else None
            if isinstance(data, dict) and ("tier" in data or "trust_score" in data):
                return {"tier": data.get("tier") or "unverified",
                        "trust_score": data.get("trust_score"),
                        "recommendation": data.get("recommendation"),
                        "source": "aegis-paid-trust-check"}
            reason = (res or {}).get("reason") or (res or {}).get("status")
            return {"tier": "unverified", "trust_score": None,
                    "source": f"strict-check-failed ({reason})"}
        except Exception as e:
            return {"tier": "unverified", "trust_score": None,
                    "source": f"strict-check-error ({str(e)[:80]})"}
