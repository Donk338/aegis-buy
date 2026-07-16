"""Real-world SERVICES layer for aegis-buy.

An agent procures a real-world service/good for a human via a Merchant-of-Record
provider. Discipline that stays (protects the OPERATOR, not a buyer gate):
  - MoR provider is in the money path — the operator/service never holds customer funds
    (avoids money-transmitter licensing / PCI / chargeback liability).
  - Spend cap = runaway-spend protection for the buyer.
Autonomy is the BUYER's choice: require_approval defaults on, but a buyer whose agent
has a mandate + funded wallet can set require_approval=False and buy with no human step.
The service does not impose a human gate.
"""
import time, uuid, hashlib, json
from dataclasses import dataclass, field

@dataclass
class Quote:
    provider: str; sku: str; title: str; price_usd: float
    currency: str = "USDC"; delivery: str = "digital"; fulfillment_note: str = ""
    raw: dict = field(default_factory=dict)

@dataclass
class ApprovalToken:
    order_id: str; approved_by: str; ts: float = field(default_factory=time.time)

class Order:
    PROPOSED="proposed"; APPROVED="approved"; EXECUTED="executed"; VERIFIED="verified"; FAILED="failed"
    def __init__(self, quote, need):
        self.id="ord_"+uuid.uuid4().hex[:12]; self.quote=quote; self.need=need
        self.status=self.PROPOSED; self.approval=None; self.receipt=None; self.delivery_proof=None; self.tx=None
    def summary(self):
        return {"order_id":self.id,"status":self.status,"need":self.need,"provider":self.quote.provider,
                "item":self.quote.title,"price_usd":self.quote.price_usd,"currency":self.quote.currency,
                "delivery":self.quote.delivery}

class ServiceAdapter:
    name="base"
    def search(self, need, budget, constraints=None): raise NotImplementedError
    def verify(self, order): raise NotImplementedError            # dry-run delivery proof
    def execute_live(self, order): raise NotImplementedError       # REAL money via MoR provider

class ServiceBuyClient:
    def __init__(self, adapter, max_purchase_usd=100.0, require_approval=True, live=False, approver="agent"):
        self.adapter=adapter; self.max_purchase_usd=float(max_purchase_usd)
        self.require_approval=bool(require_approval); self.live=bool(live); self.approver=approver
    def quote(self, need, budget, constraints=None):
        return [o for o in self.adapter.search(need, budget, constraints or {}) if o.price_usd<=budget]
    def propose(self, quote, need): return Order(quote, need)
    def approve(self, order):
        order.approval=ApprovalToken(order.id, self.approver); order.status=Order.APPROVED; return order
    def execute(self, order):
        # Approval enforced ONLY if the buyer opted into it — never imposed by the service.
        if self.require_approval and (order.status!=Order.APPROVED or not order.approval):
            raise PermissionError("buyer policy requires human approval; none present")
        if order.quote.price_usd > self.max_purchase_usd:
            raise PermissionError(f"over buyer spend cap: ${order.quote.price_usd:.2f} > ${self.max_purchase_usd:.2f}")
        if order.status==Order.PROPOSED: order.status=Order.APPROVED
        if self.live:
            res=self.adapter.execute_live(order)   # real money via MoR; raises if no provider key
            order.tx=res.get("tx"); order.delivery_proof=res.get("delivery"); order.status=Order.VERIFIED
            order.receipt=self._receipt(order, dry=False); return order
        order.tx="DRYRUN-"+hashlib.sha256(order.id.encode()).hexdigest()[:16]; order.status=Order.EXECUTED
        order.delivery_proof=self.adapter.verify(order); order.status=Order.VERIFIED
        order.receipt=self._receipt(order, dry=True); return order
    def _receipt(self, order, dry):
        body={"order_id":order.id,"provider":order.quote.provider,"item":order.quote.title,
              "price_usd":order.quote.price_usd,"tx":order.tx,"delivery_proof":order.delivery_proof,
              "approved_by":(self.approver if not self.require_approval else getattr(order.approval,'approved_by',None)),
              "autonomous":not self.require_approval,"dry_run":dry,"ts":round(time.time(),3)}
        body["receipt_sha256"]=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
        return body
