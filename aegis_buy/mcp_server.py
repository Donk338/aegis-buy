"""aegis-buy MCP server — give any MCP-capable agent a safe x402 wallet.

stdio transport. Config comes from env: AEGIS_BUY_KEY (wallet private key),
AEGIS_BUY_POLICY (policy json path), AEGIS_BUY_LEDGER (ledger db path),
AEGIS_HUB (hub base url), AEGIS_BUY_DRY_RUN=1 (never actually pay).
"""
import json
import os

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as e:  # pragma: no cover
    raise SystemExit(
        "The MCP extra is not installed. Run: pip install 'aegis-buy[mcp]'") from e

from .client import BuyClient

mcp = FastMCP("aegis-buy")
_client = None


def _get_client() -> BuyClient:
    global _client
    if _client is None:
        _client = BuyClient(dry_run=os.environ.get("AEGIS_BUY_DRY_RUN", "") in ("1", "true", "yes"))
    return _client


@mcp.tool()
def buy_get(url: str, params_json: str = "") -> dict:
    """Buy one x402 (HTTP 402 + USDC) resource safely: probes the price, checks the
    service against the Aegis trust registry, enforces the local spend policy, pays
    only if allowed, and records a receipt. Returns {ok, status, data, price_usd,
    tx, receipt, blocked, reason}. params_json: optional JSON object of query params."""
    params = None
    if params_json:
        try:
            params = json.loads(params_json)
        except json.JSONDecodeError as e:
            return {"ok": False, "blocked": True, "reason": f"params_json is not valid JSON: {e}"}
    return _get_client().get(url, params)


@mcp.tool()
def procure(need: str, budget: float) -> dict:
    """Procure a capability via the Aegis hub: describe what you need in plain words
    (e.g. 'live ETH price') and a USD budget; Aegis finds a trusted provider and
    delivers the data. Budget must be within the local spend policy's per-call cap."""
    return _get_client().procure(need, budget)


@mcp.tool()
def trust_gate(url: str) -> dict:
    """Check a service's Aegis trust tier and score WITHOUT paying it. Free in basic
    mode; in strict mode it performs a paid $0.002 hub trust check (policy-capped)."""
    return _get_client().gate.check(url)


@mcp.tool()
def spend_stats() -> dict:
    """Local spend summary from the receipts ledger: today's spend, total spend,
    purchase counts by status, and the five most recent purchases."""
    return _get_client().stats()


def main():
    mcp.run()  # stdio


if __name__ == "__main__":
    main()
