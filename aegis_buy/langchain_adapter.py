"""LangChain adapter: expose aegis-buy as LangChain tools.
Usage:  from aegis_buy.langchain_adapter import get_tools
        tools = get_tools()   # needs AEGIS_BUY_KEY env (or pass BuyClient)
langchain is NOT a dependency of aegis-buy; install it yourself."""
import json

def get_tools(client=None):
    try:
        from langchain_core.tools import StructuredTool
    except ImportError as e:
        raise ImportError("pip install langchain-core to use the adapter") from e
    from .client import BuyClient
    c = client or BuyClient()
    def buy_get(url: str) -> str:
        """Buy a paid x402 API resource safely (trust gate + spend policy + receipt)."""
        return json.dumps(c.get(url), default=str)
    def procure(need: str, budget: float) -> str:
        """Describe what you need + max USD spend; Aegis buys the best verified service. Not charged unless delivered."""
        return json.dumps(c.procure(need, budget), default=str)
    def trust_gate(url: str) -> str:
        """Check a seller's Aegis trust tier before paying."""
        return json.dumps(c.gate.check(url))
    def spend_stats() -> str:
        """Your agent's spending: totals, today, recent purchases."""
        return json.dumps(c.ledger.stats(), default=str)
    return [StructuredTool.from_function(f) for f in (buy_get, procure, trust_gate, spend_stats)]
