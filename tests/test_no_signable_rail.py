"""Pin the pre-empt that kills the Phantom/Solana `exact` failure class.

A 402 that quotes ONLY rails we cannot sign must be refused by name, before the
trust gate and before spend policy — cheaper and more honest than letting a
foreign price through and dying at signing time.

Runs under pytest, or standalone: python tests/test_no_signable_rail.py
"""
import base64
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aegis_buy.ledger import Ledger
from aegis_buy.policy import SpendPolicy
from aegis_buy.gate import TrustGate
from aegis_buy import client as client_mod
from aegis_buy.client import BuyClient


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, headers=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.headers = headers or {}
        self.text = text if text else (json.dumps(json_data) if json_data is not None else "")

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


def _hdr(accepts):
    payload = {"x402Version": 2, "accepts": accepts}
    try:
        from x402.http import encode_payment_required_header
        from x402.schemas.payments import PaymentRequired
        return encode_payment_required_header(PaymentRequired.model_validate(payload))
    except Exception:
        return base64.b64encode(json.dumps(payload).encode()).decode()


def _accept(network, amount="10000"):
    return {"scheme": "exact", "network": network,
            "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "amount": amount, "payTo": "0x" + "11" * 20, "maxTimeoutSeconds": 300}


def _client(led, gate_calls):
    c = BuyClient(private_key="0x" + "22" * 32, dry_run=True, ledger=led,
                  policy=SpendPolicy(min_tier="provisional", ledger=led))

    def _gate_get(url, params=None):
        gate_calls.append(url)
        return FakeResponse(200, {"results": [
            {"url": "https://api.svc.example/", "tier": "trusted", "trust_score": 90}]})

    c.gate = TrustGate(mode=c.policy.trust_mode, http_get=_gate_get)
    return c


def test_solana_only_402_is_refused_by_name_before_the_gate():
    led = _tmp_ledger()
    gate_calls = []
    hdr = _hdr([_accept("solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp")])
    orig = client_mod._http_get
    client_mod._http_get = lambda url, timeout: FakeResponse(402, headers={"payment-required": hdr})
    try:
        c = _client(led, gate_calls)
        r = c.get("https://api.svc.example/data")
        assert r["blocked"], r
        assert "no signable rail" in r["reason"], r["reason"]
        assert "solana" in r["reason"].lower(), r["reason"]
        assert gate_calls == [], "trust gate must not be consulted for an unsignable 402"
        assert led.stats()["by_status"]["blocked"] == 1
    finally:
        client_mod._http_get = orig


def test_evm_rail_among_foreign_rails_still_prices_and_proceeds():
    led = _tmp_ledger()
    gate_calls = []
    hdr = _hdr([_accept("solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"),
                _accept("eip155:8453", amount="5000")])  # $0.005 on Base
    orig = client_mod._http_get
    client_mod._http_get = lambda url, timeout: FakeResponse(402, headers={"payment-required": hdr})
    try:
        c = _client(led, gate_calls)
        r = c.get("https://api.svc.example/data")
        assert not r["blocked"], r
        assert r["price_usd"] == 0.005
        assert r["trust"]["tier"] == "trusted"
    finally:
        client_mod._http_get = orig


def _tmp_ledger():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.unlink(path)
    return Ledger(path)


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception as e:
                failed += 1
                print("FAIL", name, "-", type(e).__name__, e)
    print(f"{failed} failed")
    sys.exit(1 if failed else 0)
