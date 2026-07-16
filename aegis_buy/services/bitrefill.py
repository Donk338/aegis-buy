"""Bitrefill MoR adapter. Dry-run catalog for demo; execute_live activates on the buyer's key."""
import hashlib
from . import ServiceAdapter, Quote
_CATALOG=[("giftcard-flowers-25","1-800-Flowers gift card $25",25.0,"digital"),
          ("giftcard-flowers-50","1-800-Flowers gift card $50",50.0,"digital"),
          ("giftcard-amazon-25","Amazon gift card $25",25.0,"digital"),
          ("giftcard-doordash-25","DoorDash gift card $25",25.0,"digital"),
          ("giftcard-uber-25","Uber gift card $25",25.0,"digital"),
          ("esim-global-1gb","Global eSIM 1GB / 7d",4.5,"digital")]
class BitrefillAdapter(ServiceAdapter):
    name="bitrefill"
    def __init__(self, api_key=None, live=False): self.api_key=api_key; self.live=live
    def search(self, need, budget, constraints=None):
        w=[x for x in (need or "").lower().split() if len(x)>2]
        hits=[Quote("bitrefill",s,t,p,"USDC",d,"USDC-native gift card, digital code (MoR: Bitrefill)")
              for (s,t,p,d) in _CATALOG if (not w or any(x in (s+" "+t).lower() for x in w))]
        return hits or [Quote("bitrefill",s,t,p,"USDC",d,"") for (s,t,p,d) in _CATALOG]
    def verify(self, order):
        return {"delivered":True,"type":"redemption_code",
                "code":"DRYRUN-"+hashlib.sha256(order.id.encode()).hexdigest()[:12].upper(),"note":"dry-run"}
    def execute_live(self, order):
        if not self.api_key:
            raise PermissionError("no Bitrefill API key set — real purchases need a Bitrefill account + BITREFILL_API_KEY "
                                  "(owner action). The loop is autonomy-ready; only the account/key is missing.")
        # Real flow to wire against Bitrefill's live API: create invoice -> buyer wallet pays USDC ->
        # poll invoice -> return redemption code. Left unbuilt until a real account exists to test against;
        # never ship an untested money path.
        raise NotImplementedError("live Bitrefill purchase flow pending a real account + integration test")
