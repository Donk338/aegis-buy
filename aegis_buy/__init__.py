"""aegis-buy — trust-gated x402 buyer client.

Pay for machine-economy APIs safely: pre-payment trust gate (Aegis hub),
local spend policy, sqlite receipts ledger.
"""
__version__ = "0.1.0"

from .policy import SpendPolicy
from .ledger import Ledger
from .gate import TrustGate
from .client import BuyClient

__all__ = ["SpendPolicy", "Ledger", "TrustGate", "BuyClient", "__version__"]
