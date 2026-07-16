"""DRY-RUN: autonomous agent buys flowers for a busy human, across providers, with take-rate to the operator."""
from aegis_buy.services import ServiceBuyClient
from aegis_buy.services.bitrefill import BitrefillAdapter
from aegis_buy.services.coinsbee import CoinsbeeAdapter

def buy(adapter_name, adapter):
    client=ServiceBuyClient(adapter, max_purchase_usd=60, require_approval=False, approver="buyer-agent", take_rate_pct=1.5)
    q=min(client.quote("flowers gift for partner", budget=50.0), key=lambda x:x.price_usd)
    o=client.execute(client.propose(q,"flowers"))
    s=o.settlement
    print(f"  [{adapter_name:<8}] bought {o.quote.title} -> {o.status} | code {o.delivery_proof['code']} "
          f"| take-rate ${s['fee_usd']} ({s['pct']}%) -> operator")

def run():
    print("AUTONOMOUS BUY across providers (no human gate; take-rate to operator on each buy):")
    buy("bitrefill", BitrefillAdapter(live=False))
    buy("coinsbee", CoinsbeeAdapter(live=False))
    print("Live real-money needs the buyer's provider key (owner sets Bitrefill/Coinsbee account).")

if __name__=="__main__": run()
