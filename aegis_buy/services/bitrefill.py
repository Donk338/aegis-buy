"""Bitrefill MoR adapter — live against api.bitrefill.com/v2 (Bearer). Falls back to a
dry-run catalog when no key. execute_live runs the real invoice->pay->code flow; it is
executed by the BUYER's agent in the buyer's environment (funded Bitrefill account)."""
import hashlib, httpx
from . import ServiceAdapter, Quote
_BASE="https://api.bitrefill.com/v2"
_FALLBACK=[("giftcard-flowers-25","1-800-Flowers gift card $25",25.0,"digital"),
           ("giftcard-flowers-50","1-800-Flowers gift card $50",50.0,"digital"),
           ("giftcard-amazon-25","Amazon gift card $25",25.0,"digital"),
           ("giftcard-doordash-25","DoorDash gift card $25",25.0,"digital"),
           ("esim-global-1gb","Global eSIM 1GB / 7d",4.5,"digital")]
class BitrefillAdapter(ServiceAdapter):
    name="bitrefill"
    def __init__(self, api_key=None, live=False, base=_BASE):
        self.api_key=api_key; self.live=live; self.base=base
    def _h(self): return {"Authorization":f"Bearer {self.api_key}","Content-Type":"application/json"}
    def search(self, need, budget, constraints=None):
        if self.api_key:
            try:
                q=((need or "").split() or ["gift"])[0]
                r=httpx.get(f"{self.base}/products/search", headers=self._h(), params={"q":q}, timeout=15)
                data=(r.json() or {}).get("data") or []
                country=(constraints or {}).get("country","US").upper()
                data=sorted(data, key=lambda p:(0 if p.get("currency")=="USD" else 1,
                                                0 if p.get("country_code")==country else 1,
                                                0 if p.get("in_stock") else 1))
                out=[]
                for p in data[:14]:
                    if not p.get("in_stock"): continue
                    pid=p.get("id"); name=p.get("name") or pid
                    best=None
                    for pk in (p.get("packages") or []):
                        try: amt=float(pk.get("amount"))
                        except Exception: continue
                        if amt<=budget and (best is None or amt>best[0]): best=(amt, pk.get("id"))
                    if best:
                        out.append(Quote("bitrefill", best[1], f"{name} {best[0]:g} {p.get('currency','')}".strip(),
                                         best[0], "USDC", "digital", "Bitrefill (Merchant of Record)",
                                         {"product_id":pid,"package_id":best[1]}))
                    if len(out)>=6: break
                if out: return out
            except Exception: pass
        return [Quote("bitrefill",s,t,p,"USDC",d,"dry-run catalog (no key)") for (s,t,p,d) in _FALLBACK]
    def verify(self, order):
        return {"delivered":True,"type":"redemption_code",
                "code":"DRYRUN-"+hashlib.sha256(order.id.encode()).hexdigest()[:12].upper(),"note":"dry-run"}
    def execute_live(self, order):
        if not self.api_key:
            raise PermissionError("no Bitrefill API key — set one from bitrefill.com/account/developers")
        raw=order.quote.raw or {}; item={"product_id":raw.get("product_id"),"quantity":1}
        if raw.get("package_id"): item["package_id"]=raw["package_id"]
        elif raw.get("value") is not None: item["value"]=raw["value"]
        with httpx.Client(timeout=45) as c:
            inv=c.post(f"{self.base}/invoices", headers=self._h(),
                       json={"products":[item],"payment_method":"balance","auto_pay":True})
            data=(inv.json() or {}).get("data",{})
            if data.get("status")!="complete":
                return {"tx":data.get("id"),"delivery":{"delivered":False,"status":data.get("status"),"detail":inv.text[:180]}}
            oid=data["orders"][0]["id"]
            od=(c.get(f"{self.base}/orders/{oid}", headers=self._h()).json() or {}).get("data",{})
            red=od.get("redemption_info") or {}
            return {"tx":data.get("id"),"delivery":{"delivered":True,"type":"redemption_code",
                    "code":red.get("code"),"instructions":red.get("instructions")}}
