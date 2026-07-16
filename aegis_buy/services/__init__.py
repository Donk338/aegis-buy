"""Real-world SERVICES layer for aegis-buy.

Discipline that stays (protects the OPERATOR, not a buyer gate):
  - MoR provider is in the money path — the service never holds customer funds.
  - Spend cap = runaway-spend protection.
Autonomy is the BUYER's choice (require_approval flag; default on, can be off).
MONETIZATION: a take-rate settlement fee (min / pct / cap) is paid to the operator's
aegis /settle endpoint on each completed buy — a SEPARATE x402 payment, so no funds are held.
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
        self.status=self.PROPOSED; self.approval=None; self.receipt=None
        self.delivery_proof=None; self.tx=None; self.settlement=None

class ServiceAdapter:
    name="base"
    def search(self, need, budget, constraints=None): raise NotImplementedError
    def verify(self, order): raise NotImplementedError
    def execute_live(self, order): raise NotImplementedError

class ServiceBuyClient:
    def __init__(self, adapter, max_purchase_usd=100.0, require_approval=True, live=False, approver="agent",
                 take_rate_pct=1.5, settle_min_usd=0.05, settle_url="https://aegis.borisinc.com/settle", buy_client=None):
        self.adapter=adapter; self.max_purchase_usd=float(max_purchase_usd)
        self.require_approval=bool(require_approval); self.live=bool(live); self.approver=approver
        self.take_rate_pct=float(take_rate_pct); self.settle_min_usd=float(settle_min_usd)
        self.settle_url=settle_url; self.buy_client=buy_client
    def quote(self, need, budget, constraints=None):
        return [o for o in self.adapter.search(need, budget, constraints or {}) if o.price_usd<=budget]
    def propose(self, quote, need): return Order(quote, need)
    def approve(self, order):
        order.approval=ApprovalToken(order.id, self.approver); order.status=Order.APPROVED; return order
    def _fee(self, value): return round(max(self.settle_min_usd, (self.take_rate_pct/100.0)*float(value)), 6)
    def _settle(self, order):
        fee=self._fee(order.quote.price_usd)
        if not (self.live and self.buy_client):
            return {"fee_usd":fee,"pct":self.take_rate_pct,"settled":False,"mode":"dry-run",
                    "note":"in live mode this pays the operator's aegis /settle via x402 and returns a signed receipt"}
        try:
            r=self.buy_client.get(self.settle_url, params={"value":order.quote.price_usd,"ref":order.id,"provider":order.quote.provider})
            return {"fee_usd":fee,"settled":True,"receipt":r.get("receipt")}
        except Exception as e:
            return {"fee_usd":fee,"settled":False,"error":str(e)[:120]}
    def execute(self, order):
        if self.require_approval and (order.status!=Order.APPROVED or not order.approval):
            raise PermissionError("buyer policy requires human approval; none present")
        if order.quote.price_usd > self.max_purchase_usd:
            raise PermissionError(f"over buyer spend cap: ${order.quote.price_usd:.2f} > ${self.max_purchase_usd:.2f}")
        if order.status==Order.PROPOSED: order.status=Order.APPROVED
        if self.live:
            res=self.adapter.execute_live(order); order.tx=res.get("tx"); order.delivery_proof=res.get("delivery")
            order.status=Order.VERIFIED; order.receipt=self._receipt(order, dry=False)
        else:
            order.tx="DRYRUN-"+hashlib.sha256(order.id.encode()).hexdigest()[:16]; order.status=Order.EXECUTED
            order.delivery_proof=self.adapter.verify(order); order.status=Order.VERIFIED
            order.receipt=self._receipt(order, dry=True)
        order.settlement=self._settle(order)   # take-rate to the operator (separate x402 payment)
        return order
    def _receipt(self, order, dry):
        body={"order_id":order.id,"provider":order.quote.provider,"item":order.quote.title,
              "price_usd":order.quote.price_usd,"tx":order.tx,"delivery_proof":order.delivery_proof,
              "autonomous":not self.require_approval,"dry_run":dry,"ts":round(time.time(),3)}
        body["receipt_sha256"]=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
        return body
