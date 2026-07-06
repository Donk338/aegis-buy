"""aegis-buy core tests — pure python, zero network, zero real payments.

Runs under pytest if available, or standalone: python tests/test_core.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aegis_buy.ledger import Ledger
from aegis_buy.policy import SpendPolicy
from aegis_buy.gate import TrustGate
from aegis_buy import client as client_mod
from aegis_buy.client import BuyClient, parse_price_usd, decode_payment_required


def _tmp_ledger():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.unlink(path)
    return Ledger(path)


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


# ---------- policy ----------

def test_policy_per_call_cap():
    p = SpendPolicy(max_per_call_usd=0.05)
    ok, _ = p.check("https://api.example.com/x", 0.05, "trusted")
    assert ok
    ok, reason = p.check("https://api.example.com/x", 0.06, "trusted")
    assert not ok and "max_per_call" in reason


def test_policy_day_cap_from_ledger():
    led = _tmp_ledger()
    led.record("https://a.example/x", 0.90, "paid", tx="0xabc")
    led.record("https://a.example/x", 0.50, "blocked")   # blocked must NOT count
    led.record("https://a.example/x", 0.50, "dry_run")   # dry runs must NOT count
    p = SpendPolicy(max_per_call_usd=0.20, max_per_day_usd=1.00, ledger=led)
    ok, _ = p.check("https://a.example/x", 0.05, "trusted")
    assert ok
    ok, reason = p.check("https://a.example/x", 0.15, "trusted")
    assert not ok and "max_per_day" in reason


def test_policy_total_cap():
    led = _tmp_ledger()
    led.record("https://a.example/x", 0.04, "paid")
    p = SpendPolicy(max_per_day_usd=100, max_total_usd=0.05, ledger=led)
    ok, reason = p.check("https://a.example/x", 0.02, "trusted")
    assert not ok and "max_total" in reason


def test_policy_tiers():
    p = SpendPolicy(min_tier="provisional")
    assert p.check("https://a.example/x", 0.01, "trusted")[0]
    assert p.check("https://a.example/x", 0.01, "provisional")[0]
    ok, reason = p.check("https://a.example/x", 0.01, "unverified")
    assert not ok and "tier" in reason
    ok, reason = p.check("https://a.example/x", 0.01, "flagged")
    assert not ok and "FLAGGED" in reason
    # flagged blocks even with trust_mode off
    p_off = SpendPolicy(trust_mode="off")
    assert not p_off.check("https://a.example/x", 0.01, "flagged")[0]
    # off mode ignores low tiers
    assert p_off.check("https://a.example/x", 0.01, "unverified")[0]


def test_policy_domains():
    p = SpendPolicy(deny_domains=["evil.example"], min_tier="unverified")
    ok, reason = p.check("https://api.evil.example/x", 0.01, "trusted")
    assert not ok and "deny" in reason
    p2 = SpendPolicy(allow_domains=["good.example"], min_tier="unverified")
    assert p2.check("https://good.example/x", 0.01, "trusted")[0]
    assert not p2.check("https://other.example/x", 0.01, "trusted")[0]


def test_policy_unknown_price_blocked():
    p = SpendPolicy()
    ok, reason = p.check("https://a.example/x", None, "trusted")
    assert not ok and "price unknown" in reason


def test_policy_load_json():
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump({"max_per_call_usd": 0.01, "min_tier": "trusted",
                   "trust_mode": "strict", "deny_domains": ["x.example"]}, f)
    p = SpendPolicy.load(path)
    assert p.max_per_call_usd == 0.01 and p.min_tier == "trusted" and p.trust_mode == "strict"
    p2 = SpendPolicy.load("/nonexistent/policy.json")  # defaults
    assert p2.max_per_call_usd == 0.05 and p2.max_per_day_usd == 1.00


# ---------- ledger ----------

def test_ledger_record_and_spend():
    led = _tmp_ledger()
    rid = led.record("https://a.example/x", 0.02, "paid", tx="0x1",
                     receipt={"route": "r1"})
    assert rid == 1
    led.record("https://b.example/y", 0.03, "paid")
    led.record("https://c.example/z", 0.99, "failed")
    assert abs(led.day_spend() - 0.05) < 1e-9
    assert abs(led.total_spend() - 0.05) < 1e-9
    st = led.stats()
    assert st["purchases"] == 3 and st["by_status"]["paid"] == 2
    assert st["recent"][0]["url"] == "https://c.example/z"


# ---------- gate ----------

def test_gate_basic_discover_match():
    calls = []
    def fake_get(url, params=None):
        calls.append(url)
        return FakeResponse(200, {"results": [
            {"url": "https://api.svc.example/data", "tier": "trusted",
             "trust_score": 91.5, "name": "svc"}]})
    g = TrustGate(mode="basic", http_get=fake_get)
    info = g.check("https://api.svc.example/data?x=1")
    assert info["tier"] == "trusted" and info["trust_score"] == 91.5
    assert info["source"] == "aegis-free-signals"
    # cached: second check makes no new calls
    n = len(calls)
    assert g.check("https://api.svc.example/other")["tier"] == "trusted"
    assert len(calls) == n


def test_gate_basic_registry_fallback_and_unknown():
    def fake_get(url, params=None):
        if "/discover" in url:
            return FakeResponse(200, {"results": []})
        return FakeResponse(200, {"services": [
            {"url": "https://reg.example/api", "tier": "provisional", "trust_score": 40}]})
    g = TrustGate(mode="basic", http_get=fake_get)
    assert g.check("https://reg.example/api")["tier"] == "provisional"
    assert g.check("https://nobody.example/api")["tier"] == "unverified"


def test_gate_strict_uses_paid_flow():
    paid_urls = []
    def fake_pay_get(url, params):
        paid_urls.append((url, params))
        return {"ok": True, "data": {"tier": "trusted", "trust_score": 88,
                                     "recommendation": "safe to transact"}}
    g = TrustGate(mode="strict", pay_get=fake_pay_get)
    info = g.check("https://api.svc.example/data")
    assert info["tier"] == "trusted" and info["source"] == "aegis-paid-trust-check"
    assert paid_urls and paid_urls[0][0].endswith("/trust")


def test_gate_off():
    g = TrustGate(mode="off", http_get=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no calls in off mode")))
    assert g.check("https://x.example/")["source"] == "off"


# ---------- 402 parsing ----------

def _fabricate_402_header(amount="10000", network="eip155:8453"):
    """Real x402 SDK encoding if available, else hand-rolled base64 json."""
    payload = {"x402Version": 2, "accepts": [{
        "scheme": "exact", "network": network,
        "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "amount": amount, "payTo": "0x" + "11" * 20, "maxTimeoutSeconds": 300}]}
    try:
        from x402.http import encode_payment_required_header, decode_payment_required_header
        from x402.schemas.payments import PaymentRequired
        return encode_payment_required_header(PaymentRequired.model_validate(payload))
    except Exception:
        import base64
        return base64.b64encode(json.dumps(payload).encode()).decode()


def test_decode_and_price_parse():
    hdr = _fabricate_402_header(amount="2000")  # $0.002
    pr = decode_payment_required(hdr)
    assert parse_price_usd(pr, "eip155:8453") == 0.002
    # prefers matching network
    pr2 = {"accepts": [
        {"network": "eip155:1", "amount": "999000"},
        {"network": "eip155:8453", "amount": "5000"}]}
    assert parse_price_usd(pr2, "eip155:8453") == 0.005
    assert parse_price_usd({"accepts": []}, "eip155:8453") is None
    # v1 field name
    assert parse_price_usd({"accepts": [{"network": "eip155:8453",
                                         "maxAmountRequired": "10000"}]},
                           "eip155:8453") == 0.01


# ---------- client dry-run flow ----------

def _dry_client(led, policy=None, probe=None, gate_get=None):
    c = BuyClient(private_key="0x" + "22" * 32, dry_run=True, ledger=led,
                  policy=policy or SpendPolicy(min_tier="provisional", ledger=led))
    c.gate = TrustGate(mode=c.policy.trust_mode, http_get=gate_get or (
        lambda url, params=None: FakeResponse(200, {"results": [
            {"url": "https://api.svc.example/", "tier": "trusted", "trust_score": 90}]})))
    return c


def test_client_dry_run_allows_and_ledgers(monkeypatch=None):
    led = _tmp_ledger()
    hdr = _fabricate_402_header(amount="10000")  # $0.01
    orig = client_mod._http_get
    client_mod._http_get = lambda url, timeout: FakeResponse(
        402, {"error": "payment required"}, headers={"payment-required": hdr})
    try:
        c = _dry_client(led)
        r = c.get("https://api.svc.example/data", params={"q": "eth"})
        assert r["ok"] and r["reason"] == "dry_run"
        assert r["price_usd"] == 0.01 and r["would_pay"] == 0.01
        assert not r["blocked"] and r["tx"] is None
        assert r["trust"]["tier"] == "trusted"
        st = led.stats()
        assert st["by_status"]["dry_run"] == 1
        assert led.day_spend() == 0.0  # dry runs never count as spend
    finally:
        client_mod._http_get = orig


def test_client_blocks_over_cap_and_low_tier():
    led = _tmp_ledger()
    hdr = _fabricate_402_header(amount="90000")  # $0.09 > default 5c cap
    orig = client_mod._http_get
    client_mod._http_get = lambda url, timeout: FakeResponse(
        402, headers={"payment-required": hdr})
    try:
        c = _dry_client(led)
        r = c.get("https://api.svc.example/data")
        assert r["blocked"] and "max_per_call" in r["reason"]
        # low tier block
        hdr2 = _fabricate_402_header(amount="1000")
        client_mod._http_get = lambda url, timeout: FakeResponse(
            402, headers={"payment-required": hdr2})
        c2 = _dry_client(led, gate_get=lambda url, params=None: FakeResponse(
            200, {"results": []}))  # unknown -> unverified
        r2 = c2.get("https://unknown.example/data")
        assert r2["blocked"] and "tier" in r2["reason"]
        assert led.stats()["by_status"]["blocked"] == 2
    finally:
        client_mod._http_get = orig


def test_client_free_and_unexpected_status():
    led = _tmp_ledger()
    orig = client_mod._http_get
    try:
        client_mod._http_get = lambda url, timeout: FakeResponse(200, {"hello": "free"})
        c = _dry_client(led)
        r = c.get("https://api.svc.example/free")
        assert r["ok"] and r["price_usd"] == 0.0 and r["data"] == {"hello": "free"}
        client_mod._http_get = lambda url, timeout: FakeResponse(500)
        r2 = c.get("https://api.svc.example/broken")
        assert not r2["ok"] and "expected 402" in r2["reason"]
    finally:
        client_mod._http_get = orig


def test_client_unparseable_price_refused():
    led = _tmp_ledger()
    orig = client_mod._http_get
    client_mod._http_get = lambda url, timeout: FakeResponse(
        402, headers={"payment-required": "!!!not-base64!!!"})
    try:
        c = _dry_client(led)
        r = c.get("https://api.svc.example/data")
        assert r["blocked"] and "price unknown" in r["reason"]
    finally:
        client_mod._http_get = orig


def test_client_procure_budget_gate():
    led = _tmp_ledger()
    c = _dry_client(led)
    r = c.procure("live eth price", budget=9.99)
    assert r["blocked"] and "max_per_call" in r["reason"]
    # in-budget procure goes through the normal (mocked) flow
    hdr = _fabricate_402_header(amount="2000")
    orig = client_mod._http_get
    client_mod._http_get = lambda url, timeout: FakeResponse(
        402, headers={"payment-required": hdr})
    try:
        c2 = _dry_client(led, gate_get=lambda url, params=None: FakeResponse(
            200, {"results": [{"url": "https://aegis.borisinc.com/",
                               "tier": "trusted", "trust_score": 99}]}))
        r2 = c2.procure("live eth price", budget=0.01)
        assert r2["ok"] and r2["reason"] == "dry_run" and r2["would_pay"] == 0.002
    finally:
        client_mod._http_get = orig


if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in fns:
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as e:
            failed += 1
            import traceback
            print(f"FAIL  {name}: {e}")
            traceback.print_exc()
    print(f"\n{len(fns) - failed}/{len(fns)} passed")
    sys.exit(1 if failed else 0)
