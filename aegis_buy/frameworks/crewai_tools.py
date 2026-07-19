"""CrewAI tools for the Aegis machine economy.  pip install aegis-buy[crewai]"""
try:
    from crewai.tools import BaseTool
except ImportError:  # older layout
    try:
        from crewai_tools import BaseTool  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise ImportError("CrewAI extra not installed — pip install aegis-buy[crewai]") from e

from typing import Optional, Type

from pydantic import BaseModel

from . import _impl
from ._schemas import DiscoverInput, PaidGetInput, ProcureInput, TrustCheckInput


class AegisDiscoverTool(BaseTool):
    name: str = "aegis_discover"
    description: str = ("Search the Aegis registry of pay-per-call (x402) machine-economy APIs by capability. "
                        "Free. Returns top services with trust tier and price.")
    args_schema: Type[BaseModel] = DiscoverInput
    private_key: Optional[str] = None

    def _run(self, query: str, category: str = "", min_trust: int = 35) -> str:
        try:
            return _impl.as_text(_impl.discover(query, category, min_trust))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


class AegisTrustCheckTool(BaseTool):
    name: str = "aegis_trust_check"
    description: str = ("Verification-backed trust score for an x402 service URL before paying it. "
                        "First check free, then $0.01 from your capped wallet.")
    args_schema: Type[BaseModel] = TrustCheckInput
    private_key: Optional[str] = None

    def _run(self, url: str) -> str:
        try:
            return _impl.as_text(_impl.trust_check(url, self.private_key))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


class AegisPaidGetTool(BaseTool):
    name: str = "aegis_paid_get"
    description: str = ("Fetch a paid x402 API URL, auto-paying USDC on Base within local spend caps and a trust gate.")
    args_schema: Type[BaseModel] = PaidGetInput
    private_key: Optional[str] = None

    def _run(self, url: str) -> str:
        try:
            return _impl.as_text(_impl.paid_get(url, self.private_key))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


class AegisProcureTool(BaseTool):
    name: str = "aegis_procure"
    description: str = ("Describe a need + max USD budget; Aegis buys from the best verified service, "
                        "pays on delivery, returns data + signed receipt.")
    args_schema: Type[BaseModel] = ProcureInput
    private_key: Optional[str] = None

    def _run(self, need: str, budget: float) -> str:
        try:
            return _impl.as_text(_impl.procure(need, budget, self.private_key))
        except Exception as e:
            return _impl.as_text({"error": str(e)[:200]})


def get_aegis_tools(private_key: Optional[str] = None):
    return [AegisDiscoverTool(private_key=private_key),
            AegisTrustCheckTool(private_key=private_key),
            AegisPaidGetTool(private_key=private_key),
            AegisProcureTool(private_key=private_key)]
