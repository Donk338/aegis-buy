"""Coinsbee MoR adapter (5000+ brands, 185 countries, USDC). Dry-run catalog for demo;
execute_live activates once Coinsbee API access + key exist (API is contact-gated: help@coinsbee.com)."""
import hashlib
from . import ServiceAdapter, Quote
_CATALOG=[("cb-flowers-25","FTD / ProFlowers gift card $25",25.0,"digital"),
          ("cb-flowers-50","FTD / ProFlowers gift card $50",50.0,"digital"),
          ("cb-amazon-25","Amazon gift card $25",25.0,"digital"),
          ("cb-airbnb-100","Airbnb gift card $100",100.0,"digital"),
          ("cb-spa-50","Spa Week gift card $50",50.0,"digital"),
          ("cb-topup-10","Mobile top-up $10",10.0,"digital")]
class CoinsbeeAdapter(ServiceAdapter):
    name="coinsbee"
    def __init__(self, api_key=None, live=False): self.api_key=api_key; self.live=live
    def search(self, need, budget, constraints=None):
        w=[x for x in (need or "").lower().split() if len(x)>2]
        hits=[Quote("coinsbee",s,t,p,"USDC",d,"USDC gift card via Coinsbee (MoR); 5000+ brands, 185 countries")
              for (s,t,p,d) in _CATALOG if (not w or any(x in (s+" "+t).lower() for x in w))]
        return hits or [Quote("coinsbee",s,t,p,"USDC",d,"") for (s,t,p,d) in _CATALOG]
    def verify(self, order):
        return {"delivered":True,"type":"redemption_code","code":"CB-DRYRUN-"+hashlib.sha256(order.id.encode()).hexdigest()[:10].upper(),"note":"dry-run"}
    def execute_live(self, order):
        if not self.api_key:
            raise PermissionError("no Coinsbee API key — request API access (help@coinsbee.com) + set COINSBEE_API_KEY (owner action).")
        raise NotImplementedError("live Coinsbee flow pending API access + integration test")
