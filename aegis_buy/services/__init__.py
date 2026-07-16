"""Real-world SERVICES layer for aegis-buy.

Discipline that stays (protects the OPERATOR, not a buyer gate): MoR provider is in the
money path (service holds no funds); spend cap = runaway-spend protection.
Autonomy is the BUYER's choice (require_approval flag).
Pay path: 'balance' (funded Bitrefill balance) or a crypto method like 'usdc_base'
(agent-native — buyer's wallet pays the invoice via pay_fn; no pre-funding).
Monetization: a take-rate is paid to the operator's aegis /settle on each completed buy.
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
    PROPOSED="proposed"; APPROVED="approved"; EXECUTED="executed"; VERIFIED="verified"
    AWAITING_PAYMENT="awaiting_payment"; FAILED="failed"
    def __init__(self, quote, need):
        self.id="ord_"+uuid.uuid4().hex[:12]; self.quote=quote; self.need=need
        self.status=self.PROPOSED; self.approval=None; self.receipt=None
        self.delivery_proof=None; self.tx=None; self.settlement=None

class ServiceAdapter:
    name="base"
    def search(self, need, budget, constraints=None): raise NotImplementedError
    def verify(self, order): raise NotImplementedError
    def execute_live(self, order, pay_method="usdc_base", refund_address=None): raise NotImplementedError
    def collect(self, invoice_id): raise NotImplementedError

class ServiceBuyClient:
    def __init__(self, adapter, max_purchase_usd=100.0, require_approval=True, live=False, approver="agent",
                 take_rate_pct=1.5, settle_min_usd=0.05, settle_url="https://aegis.borisinc.com/settle", buy_client=None,
                 pay_method="usdc_base", refund_address=None, pay_fn=None):
        self.adapter=adapter; self.max_purchase_usd=float(max_purchase_usd)
        self.require_approval=bool(require_approval); self.live=bool(live); self.approver=approver
        self.take_rate_pct=float(take_rate_pct); self.settle_min_usd=float(settle_min_usd)
        self.settle_url=settle_url; self.buy_client=buy_client
        self.pay_method=pay_method; self.refund_address=refund_address
        self.pay_fn=pay_fn   # buyer's wallet: pay_fn(address, amount, currency) -> sends on-chain; None => returns invoice for external payment
    def quote(self, need, budget, constraints=None):
        return [o for o in self.adapter.search(need, budget, constraints or {}) if o.price_usd<=budget]
    def propose(self, quote, need): return Order(quote, need)
    def approve(self, order):
        order.approval=ApprovalToken(order.id, self.approver); order.status=Order.APPROVED; return order
    def _fee(self, value): return round(max(self.settle_min_usd, (self.take_rate_pct/100.0)*float(value)), 6)
    def _settle(self, order):
        fee=self._fee(order.quote.price_usd)
        if not (self.live and self.buy_client):
            return {"fee_usd":fee,"pct":self.take_rate_pct,"settled":False,"mode":"dry-run"}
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
            res=self.adapter.execute_live(order, pay_method=self.pay_method, refund_address=self.refund_address)
            if res.get("pending"):
                if self.pay_fn:  # buyer's wallet pays the invoice on-chain, then we collect the code
                    p=res["delivery"]["payment"]
                    self.pay_fn(p.get("address"), p.get("amount"), p.get("currency"))
                    res=self.adapter.collect(res.get("invoice_id"))
                else:            # no wallet hook: hand back the invoice for external payment
                    order.status=Order.AWAITING_PAYMENT; order.delivery_proof=res.get("delivery")
                    order.receipt=self._receipt(order, dry=False); return order
            order.tx=res.get("tx"); order.delivery_proof=res.get("delivery")
            order.status=Order.VERIFIED if res.get("delivery",{}).get("delivered") else Order.FAILED
            order.receipt=self._receipt(order, dry=False)
        else:
            order.tx="DRYRUN-"+hashlib.sha256(order.id.encode()).hexdigest()[:16]; order.status=Order.EXECUTED
            order.delivery_proof=self.adapter.verify(order); order.status=Order.VERIFIED
            order.receipt=self._receipt(order, dry=True)
        if order.status==Order.VERIFIED:
            order.settlement=self._settle(order)   # take-rate to operator
        return order
    def _receipt(self, order, dry):
        body={"order_id":order.id,"provider":order.quote.provider,"item":order.quote.title,
              "price_usd":order.quote.price_usd,"tx":order.tx,"delivery_proof":order.delivery_proof,
              "autonomous":not self.require_approval,"pay_method":self.pay_method,"dry_run":dry,"ts":round(time.time(),3)}
        body["receipt_sha256"]=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
        return body
