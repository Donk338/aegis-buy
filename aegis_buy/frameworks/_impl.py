"""Framework-agnostic implementations behind the LangChain/CrewAI tools.
All spend goes through BuyClient + SpendPolicy (local caps, trust gate);
no key configured -> paid actions return an instructive error instead of raising."""
import json
import os

import httpx

from aegis_buy import BuyClient, SpendPolicy

HUB = os.environ.get("AEGIS_HUB", "https://aegis.borisinc.com").rstrip("/")
_NO_KEY = {"error": "no buyer wallet configured",
           "hint": "set AEGIS_BUYER_KEY (or X402_PRIVATE_KEY) to a funded Base-USDC wallet private key; "
                   "spend is capped locally by SpendPolicy (default $0.05/call, $1.00/day, provisional+ sellers only)"}


def make_client(private_key=None, **policy_kw):
    key = private_key or os.environ.get("AEGIS_BUYER_KEY") or os.environ.get("X402_PRIVATE_KEY")
    if not key:
        return None
    pol = SpendPolicy(
        max_per_call_usd=float(os.environ.get("AEGIS_MAX_PER_CALL_USD", "0.05")),
        max_per_day_usd=float(os.environ.get("AEGIS_MAX_PER_DAY_USD", "1.00")),
        min_tier=os.environ.get("AEGIS_MIN_TIER", "provisional"),
        **policy_kw,
    )
    return BuyClient(key, policy=pol)


def discover(query, category="", min_trust=35):
    r = httpx.get(f"{HUB}/discover",
                  params={"query": query, "category": category, "min_trust": min_trust}, timeout=20)
    r.raise_for_status()
    d = r.json()
    svcs = (d.get("results") or d.get("services") or d) if isinstance(d, dict) else d
    if isinstance(svcs, list):
        svcs = [{k: s.get(k) for k in ("url", "name", "category", "tier", "trust_score", "price_usd")}
                for s in svcs[:8] if isinstance(s, dict)]
    return {"query": query, "results": svcs}


def trust_check(url, private_key=None):
    r = httpx.get(f"{HUB}/trust", params={"url": url}, timeout=30)
    if r.status_code == 200:
        return r.json()
    c = make_client(private_key)
    if not c:
        out = dict(_NO_KEY)
        out["note"] = "first trust check per caller is free; this one needs payment ($0.01)"
        return out
    return c.get(f"{HUB}/trust", params={"url": url})


def paid_get(url, private_key=None):
    c = make_client(private_key)
    if not c:
        return dict(_NO_KEY)
    return c.get(url)


def procure(need, budget, private_key=None):
    c = make_client(private_key)
    if not c:
        return dict(_NO_KEY)
    return c.procure(need, float(budget))


def as_text(result):
    """Tools must hand strings back to the model."""
    try:
        return json.dumps(result, default=str)[:6000]
    except Exception:
        return str(result)[:6000]
