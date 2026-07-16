"""DRY-RUN: an agent buys flowers (via a florist gift card) for a busy human — human-in-the-loop, no real money."""
from aegis_buy.services import ServiceBuyClient, Order
from aegis_buy.services.bitrefill import BitrefillAdapter

def run():
    client = ServiceBuyClient(BitrefillAdapter(live=False), live=False, approver="dave@demo")
    need = "flowers gift for partner budget 50"
    quotes = client.quote(need, budget=50.0)
    print("1) AGENT SEARCHED (MoR provider, trust-gated):")
    for q in quotes[:5]: print(f"     {q.sku:<22} {q.title:<32} ${q.price_usd}")
    order = client.propose(quotes[0], need)
    print("\n2) AGENT PROPOSES (STOPS for human):\n    ", order.summary()["message"])
    print("\n3) HUMAN CONFIRMS -> execute (dry-run):")
    client.approve(order); order = client.execute(order)
    print("     status:", order.status)
    print("     delivery_proof:", order.delivery_proof)
    print("     receipt_sha256:", order.receipt["receipt_sha256"], "| dry_run:", order.receipt["dry_run"])
    print("\n4) GATE PROOF — execute WITHOUT human approval:")
    o2 = client.propose(quotes[0], need)
    try:
        client.execute(o2); print("     !! executed without approval (BUG)")
    except PermissionError as e:
        print("     refused ->", e)

if __name__ == "__main__":
    run()
