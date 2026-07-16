"""DRY-RUN: an AUTONOMOUS buyer's agent buys flowers (florist gift card) for a busy human.
No human gate (buyer's choice); spend cap still protects against runaway spend; MoR = Bitrefill."""
from aegis_buy.services import ServiceBuyClient
from aegis_buy.services.bitrefill import BitrefillAdapter

def run():
    # Buyer's human gave the agent a mandate + $40 cap + funded wallet -> fully autonomous:
    client=ServiceBuyClient(BitrefillAdapter(live=False), max_purchase_usd=40, require_approval=False, approver="buyer-agent")
    quotes=client.quote("flowers gift for partner", budget=50.0)
    cheap=min(quotes,key=lambda q:q.price_usd); pricey=max(quotes,key=lambda q:q.price_usd)
    print("AUTONOMOUS BUY (no human step — buyer configured it):")
    o=client.execute(client.propose(cheap,"flowers"))
    print("  bought:",o.quote.title,"->",o.status,"| code:",o.delivery_proof["code"],
          "| autonomous:",o.receipt["autonomous"],"| receipt:",o.receipt["receipt_sha256"][:16])
    print("SPEND-CAP guard (runaway protection, not a 'may they buy' gate):")
    try: client.execute(client.propose(pricey,"flowers"))
    except PermissionError as e: print("  stopped:",e)
    print("LIVE (real money) needs the buyer's provider key:")
    live=ServiceBuyClient(BitrefillAdapter(live=True), require_approval=False, live=True)
    try: live.execute(live.propose(cheap,"flowers"))
    except PermissionError as e: print("  ",e)

if __name__=="__main__": run()
