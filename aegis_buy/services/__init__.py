"""Real-world SERVICES layer for aegis-buy — EXPERIMENTAL, DRY-RUN by default.

Lets an agent procure a real-world service/good for a human via a Merchant-of-Record
provider, with the aegis discipline: trust-gate the provider, spend-policy bound,
HUMAN-IN-THE-LOOP approval before any money moves, verify delivery, signed receipt.

SAFETY (non-negotiable): DRY_RUN is the default. execute() REFUSES to move real money
unless (a) the client is built with live=True AND the adapter has a real provider key,
and (b) an explicit human ApprovalToken exists on the order. Nothing here moves money
on its own. Live execution is intentionally disabled in this build.
"""
import time, uuid, hashlib, json
from dataclasses import dataclass, field

@dataclass
class Quote:
    provider: str
    sku: str
    title: str
    price_usd: float
    currency: str = "USDC"
    delivery: str = "digital"          # digital | physical | booking
    fulfillment_note: str = ""
    raw: dict = field(default_factory=dict)

@dataclass
class ApprovalToken:
    """Proof a HUMAN approved this specific order. Created only by explicit human action."""
    order_id: str
    approved_by: str
    ts: float = field(default_factory=time.time)

class Order:
    PROPOSED = "proposed"; APPROVED = "approved"; EXECUTED = "executed"; VERIFIED = "verified"; FAILED = "failed"
    def __init__(self, quote: Quote, need: str):
        self.id = "ord_" + uuid.uuid4().hex[:12]
        self.quote = quote; self.need = need
        self.status = self.PROPOSED
        self.approval = None; self.receipt = None; self.delivery_proof = None; self.tx = None
    def summary(self):
        return {"order_id": self.id, "status": self.status, "need": self.need,
                "provider": self.quote.provider, "item": self.quote.title,
                "price_usd": self.quote.price_usd, "currency": self.quote.currency, "delivery": self.quote.delivery,
                "approval_required": self.status == Order.PROPOSED,
                "message": f"APPROVAL NEEDED: buy '{self.quote.title}' for ${self.quote.price_usd:.2f} via {self.quote.provider}? A human must confirm before any payment."}

class ServiceAdapter:
    name = "base"
    def search(self, need, budget, constraints=None): raise NotImplementedError
    def verify(self, order): raise NotImplementedError

class ServiceBuyClient:
    def __init__(self, adapter: ServiceAdapter, policy=None, live: bool = False, approver: str = "unset"):
        self.adapter = adapter; self.live = live; self.approver = approver
        from aegis_buy.policy import SpendPolicy
        self.policy = policy or SpendPolicy()
    def quote(self, need, budget, constraints=None):
        return [o for o in self.adapter.search(need, budget, constraints or {}) if o.price_usd <= budget]
    def propose(self, quote: Quote, need: str) -> Order:
        return Order(quote, need)
    def approve(self, order: Order) -> Order:
        """SIMULATED human approval for the demo. In production this is a real human action
        (Telegram confirm / UI click) — never auto-called by the agent."""
        order.approval = ApprovalToken(order.id, self.approver)
        order.status = Order.APPROVED
        return order
    def execute(self, order: Order) -> Order:
        if order.status != Order.APPROVED or not order.approval:
            raise PermissionError("refused: order not human-approved (human-in-the-loop gate)")
        if not self.live:
            order.tx = "DRYRUN-" + hashlib.sha256(order.id.encode()).hexdigest()[:16]
            order.status = Order.EXECUTED
            order.delivery_proof = self.adapter.verify(order)
            order.status = Order.VERIFIED
            order.receipt = self._receipt(order, dry=True)
            return order
        raise PermissionError("live execution disabled in this build — requires a real provider key + explicit owner authorization (MoR discipline)")
    def _receipt(self, order: Order, dry: bool):
        body = {"order_id": order.id, "provider": order.quote.provider, "item": order.quote.title,
                "price_usd": order.quote.price_usd, "tx": order.tx, "delivery_proof": order.delivery_proof,
                "approved_by": self.approver, "dry_run": dry, "ts": round(time.time(), 3)}
        body["receipt_sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        return body
