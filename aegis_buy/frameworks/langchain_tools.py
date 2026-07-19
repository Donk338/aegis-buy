"""LangChain tools for the Aegis machine economy.  pip install aegis-buy[langchain]"""
try:
    from langchain_core.tools import BaseTool
    from pydantic import BaseModel, Field
except ImportError as e:  # pragma: no cover
    raise ImportError("LangChain extra not installed — pip install aegis-buy[langchain]") from e

from typing import Optional, Type

from . import _impl
from ._schemas import DiscoverInput, PaidGetInput, ProcureInput, TrustCheckInput


class _AegisBase(BaseTool):
    private_key: Optional[str] = None

    def _arun(self, *a, **kw):  # pragma: no cover
        raise NotImplementedError("use sync _run")


class AegisDiscoverTool(_AegisBase):
    name: str = "aegis_discover"
    description: str = ("Search the Aegis registry of pay-per-call (x402) machine-economy APIs by capability. "
                        "Free, no wallet needed. Returns top services with trust tier and price. "
                        "Use this to find data/services an agent can buy with USDC micropayments.")
    args_schema: Type[BaseModel] = DiscoverInput

    def _run(self, query: str, category: str = "", min_trust: int = 35) -> str:
        try:
            return _impl.as_text(_impl.discover(query, category, min_trust))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


class AegisTrustCheckTool(_AegisBase):
    name: str = "aegis_trust_check"
    description: str = ("Check a verification-backed trust score (0-100 + tier + recommendation) for an x402 service URL "
                        "BEFORE paying it. First check per caller is free; afterwards $0.01 paid from your capped wallet. "
                        "Always run this before paying an unfamiliar API.")
    args_schema: Type[BaseModel] = TrustCheckInput

    def _run(self, url: str) -> str:
        try:
            return _impl.as_text(_impl.trust_check(url, self.private_key))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


class AegisPaidGetTool(_AegisBase):
    name: str = "aegis_paid_get"
    description: str = ("Fetch a paid x402 API URL, automatically paying USDC on Base within strict local spend caps "
                        "(default $0.05/call, $1.00/day) and a trust gate that refuses low-trust sellers. "
                        "Input the full URL including query parameters; returns the API's JSON response.")
    args_schema: Type[BaseModel] = PaidGetInput

    def _run(self, url: str) -> str:
        try:
            return _impl.as_text(_impl.paid_get(url, self.private_key))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


class AegisProcureTool(_AegisBase):
    name: str = "aegis_procure"
    description: str = ("Task-plus-budget procurement: describe what you need and a max USD budget; Aegis selects the "
                        "best verified service, executes with failover, pays only on delivery, and returns the data "
                        "plus a signed receipt. Never exceeds your budget or local spend caps.")
    args_schema: Type[BaseModel] = ProcureInput

    def _run(self, need: str, budget: float) -> str:
        try:
            return _impl.as_text(_impl.procure(need, budget, self.private_key))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


def get_aegis_tools(private_key: Optional[str] = None):
    """All four Aegis tools, ready for an agent. Key optional (free tools work without)."""
    return [AegisDiscoverTool(private_key=private_key),
            AegisTrustCheckTool(private_key=private_key),
            AegisPaidGetTool(private_key=private_key),
            AegisProcureTool(private_key=private_key)]
