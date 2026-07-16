"""Run in YOUR environment to prove the live loop with a Bitrefill TEST product (no real money).
    BITREFILL_API_KEY=... python examples/live_test_buy.py
Uses payment_method=balance + a test product, so it does not spend. Swap to a real product_id
(from BitrefillAdapter.search) only when you intend to spend from a funded balance."""
import os, httpx
KEY=os.environ.get("BITREFILL_API_KEY") or open(os.path.expanduser("~/.bitrefill_key")).read().strip()
BASE="https://api.bitrefill.com/v2"; H={"Authorization":f"Bearer {KEY}","Content-Type":"application/json"}
with httpx.Client(timeout=40) as c:
    inv=c.post(f"{BASE}/invoices", headers=H,
               json={"products":[{"product_id":"test-gift-card-code","value":10,"quantity":1}],
                     "payment_method":"balance","auto_pay":True}).json().get("data",{})
    print("invoice:", inv.get("status"), inv.get("id"))
    oid=inv.get("orders",[{}])[0].get("id")
    if oid:
        od=c.get(f"{BASE}/orders/{oid}", headers=H).json().get("data",{})
        print("order:", od.get("status"), "| code:", (od.get("redemption_info") or {}).get("code"))
