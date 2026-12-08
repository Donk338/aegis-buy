"""BuyClient — the safe x402 buyer.

Flow per purchase:  probe (free GET, expect 402) -> parse price from the
payment-required header -> trust gate (Aegis) -> local spend policy ->
pay via the x402 SDK round-tripper -> record receipt in the ledger.

The payment plumbing (x402ClientSync / ExactEvmScheme / EthAccountSigner /
PaymentRoundTripper / handle_response retry) mirrors Aegis hub routing.
"""
import base64
import json
import os
import uuid
from urllib.parse import urlencode, urlparse, parse_qsl, urlunparse

import httpx

from .gate import TrustGate, DEFAULT_HUB
from .ledger import Ledger
from .policy import SpendPolicy

USDC_DECIMALS = 6
PAYMENT_REQUIRED_HEADER = "payment-required"
PAYMENT_RESPONSE_HEADER = "payment-response"


# ---- rail identity -------------------------------------------------------
# A 402 may quote many networks; this buyer can only ever sign EVM, on the one
# network it registered a scheme for. Quote aliases also differ between x402 v1
# ("base") and v2 ("eip155:8453"), so both spellings must resolve to one
# identity: otherwise a v1 quote looks foreign, and — worse — a rail we cannot
# sign at all (solana:*, algorand:*, a testnet) gets priced as if it were ours.
# Pricing a rail we cannot sign is how a buyer believes it can afford something
# and then fails at signing time with the money already committed upstream.
NETWORK_ALIASES = {
    "base": "eip155:8453",
    "eip155:8453": "eip155:8453",
    "base-sepolia": "eip155:84532",
    "eip155:84532": "eip155:84532",
}


def canonical_network(network: str | None) -> str | None:
    """Map a quoted network id onto the single identity we register."""
    n = (network or "").strip().lower()
    if not n:
        return None
    return NETWORK_ALIASES.get(n, n)


def offered_networks(pr: dict | None) -> list[str]:
    """Every distinct network a 402 quotes, for an honest refusal message."""
    accepts = (pr or {}).get("accepts") or []
    return sorted({str(a.get("network")) for a in accepts if a.get("network")})


def make_buyer(private_key: str, network: str):
    """x402 client that pays upstreams from the buyer wallet (routing.py pattern)."""
    from eth_account import Account
    from x402 import x402ClientSync
    from x402.http import x402HTTPClientSync, PaymentRoundTripper
    from x402.mechanisms.evm import EthAccountSigner
    from x402.mechanisms.evm.exact import ExactEvmScheme

    signer = EthAccountSigner(Account.from_key(private_key))
    canon = canonical_network(network)
    # Register every spelling of that one chain ("base" and "eip155:8453" are the
    # same chain, and servers quote both) — never a second chain.
    names = sorted({network, canon} | {k for k, v in NETWORK_ALIASES.items() if v == canon})
    c = x402ClientSync()
    for name in [n for n in names if n]:
        c.register(name, ExactEvmScheme(signer))
    return PaymentRoundTripper(x402HTTPClientSync(c))


def _append_params(url: str, params: dict | None) -> str:
    if not params:
        return url
    u = urlparse(url)
    q = dict(parse_qsl(u.query))
    q.update({k: str(v) for k, v in params.items() if v is not None})
    return urlunparse(u._replace(query=urlencode(q)))


def _http_get(url: str, timeout: float):
    """Plain unauthenticated GET (probe / free endpoints). Injectable in tests."""
    return httpx.get(url, timeout=timeout, follow_redirects=True)


def decode_payment_required(header_value: str) -> dict:
    """Decode the base64 payment-required header. SDK first, manual fallback."""
    try:
        from x402.http import decode_payment_required_header
        pr = decode_payment_required_header(header_value)
        return pr.model_dump(by_alias=True)
    except Exception:
        pad = header_value + "=" * (-len(header_value) % 4)
        return json.loads(base64.b64decode(pad))


def parse_price_usd(pr: dict, network: str) -> float | None:
    """Cheapest accept ON OUR NETWORK, USDC 6dp -> USD. None if we can't sign any.

    Returns None when the 402 quotes only rails we cannot sign (solana:*,
    algorand:*, another EVM chain). That is deliberate: an unpriced resource is
    blocked by SpendPolicy ("price unknown — refusing to pay blind"), whereas a
    price borrowed from a foreign rail lets the buy through policy and then dies
    at signing time, or pays a chain the signer never agreed to.
    """
    ours_id = canonical_network(network)
    amounts = []
    for a in (pr or {}).get("accepts") or []:
        if canonical_network(a.get("network")) != ours_id:
            continue
        amt = a.get("amount") or a.get("maxAmountRequired") or a.get("max_amount_required")
        if amt is None:
            continue
        try:
            amounts.append(int(str(amt)) / (10 ** USDC_DECIMALS))
        except (TypeError, ValueError):
            continue
    return min(amounts) if amounts else None


class BuyClient:
    def __init__(self, private_key: str | None = None, policy: SpendPolicy | None = None,
                 network: str = "eip155:8453", dry_run: bool = False,
                 ledger: Ledger | None = None, hub: str | None = None,
                 timeout: float = 60.0, verify_receipts: bool = False):
        self.network = network
        self.dry_run = dry_run
        self.timeout = timeout
        self.verify_receipts = verify_receipts
        self.hub = (hub or os.environ.get("AEGIS_HUB") or DEFAULT_HUB).rstrip("/")
        self._key = private_key or os.environ.get("AEGIS_BUY_KEY")
        self.ledger = ledger or Ledger()
        self.policy = policy or SpendPolicy.load(ledger=self.ledger)
        if self.policy.ledger is None:
            self.policy.ledger = self.ledger
        self.gate = TrustGate(hub=self.hub, mode=self.policy.trust_mode,
                              pay_get=lambda url, params: self.get(url, params, _skip_gate=True))
        self._rt = None
        self._receipt_pubkey = None

    # ---- payment plumbing (routing.py pattern) ----
    def _buyer(self):
        if self._rt is None:
            if not self._key:
                raise RuntimeError("no private key: pass private_key= or set AEGIS_BUY_KEY")
            self._rt = make_buyer(self._key, self.network)
        return self._rt

    def _pay(self, url: str) -> dict:
        """Purchase an x402 resource. Returns {ok, status, body, tx, error}."""
        rt = self._buyer()
        out = {"ok": False, "status": None, "body": None, "tx": None, "error": None}
        try:
            with httpx.Client(timeout=self.timeout) as s:
                r = s.get(url)
                fin = rt.handle_response(str(uuid.uuid4()), r.status_code, dict(r.headers),
                                         r.content, lambda h: s.get(url, headers=h))
                status = getattr(fin, "status_code", r.status_code)
                body = getattr(fin, "text", None)
                if body is None and hasattr(fin, "content"):
                    body = fin.content.decode(errors="replace")
                out["status"] = status
                out["body"] = body
                pr = getattr(fin, "headers", {}).get(PAYMENT_RESPONSE_HEADER) if hasattr(fin, "headers") else None
                out["tx"] = pr
                out["ok"] = (status == 200)
        except Exception as e:
            out["error"] = str(e)[:200]
        return out

    # ---- receipt verification (optional; Aegis signs delivery receipts) ----
    def _verify_receipt(self, receipt: dict) -> bool | None:
        """True/False = verified/forged; None = could not verify (no pubkey endpoint etc.)."""
        try:
            sig_b64 = receipt.get("sig") or receipt.get("signature")
            if not sig_b64:
                return None
            if self._receipt_pubkey is None:
                r = _http_get(f"{self.hub}/receipts/pubkey", self.timeout)
                if r.status_code != 200:
                    return None
                txt = r.text.strip()
                if txt.startswith("{"):
                    txt = (json.loads(txt).get("pubkey") or "").strip()
                from cryptography.hazmat.primitives.serialization import load_pem_public_key
                self._receipt_pubkey = load_pem_public_key(txt.encode())
            payload = {k: v for k, v in receipt.items() if k not in ("sig", "signature")}
            msg = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            self._receipt_pubkey.verify(base64.b64decode(sig_b64), msg)
            return True
        except Exception as e:
            from cryptography.exceptions import InvalidSignature
            if isinstance(e, InvalidSignature):
                return False
            return None

    # ---- public API ----
    def get(self, url: str, params: dict | None = None, _skip_gate: bool = False) -> dict:
        """Buy (or fetch, if free) one x402 resource. Never pays without passing
        the trust gate + spend policy. Returns
        {ok, status, data, price_usd, tx, receipt, blocked, reason}."""
        url = _append_params(url, params)
        res = {"ok": False, "status": None, "data": None, "price_usd": None,
               "tx": None, "receipt": None, "blocked": False, "reason": None}

        # 1. probe: plain GET, expect 402 (or free 200)
        try:
            probe = _http_get(url, self.timeout)
        except Exception as e:
            res["reason"] = f"probe failed: {str(e)[:150]}"
            return res
        res["status"] = probe.status_code
        if probe.status_code == 200:
            res.update(ok=True, price_usd=0.0, data=self._body(probe), reason="free")
            self.ledger.record(url, 0.0, "free")
            return res
        if probe.status_code != 402:
            res["reason"] = f"expected 402, got {probe.status_code}"
            return res

        # 2. parse price — only rails this buyer can sign
        hdr = probe.headers.get(PAYMENT_REQUIRED_HEADER)
        pr = None
        if hdr:
            try:
                pr = decode_payment_required(hdr)
            except Exception:
                pr = None
        price = parse_price_usd(pr, self.network) if isinstance(pr, dict) else None
        if price is None:  # some servers put requirements in the 402 body
            try:
                body_pr = probe.json()
            except Exception:
                body_pr = None
            if isinstance(body_pr, dict):
                pr = pr or body_pr
                price = parse_price_usd(body_pr, self.network)
        res["price_usd"] = price

        # 2b. no signable rail -> refuse now, naming what was offered. Cheaper and
        # more honest than letting a foreign price through policy and dying at
        # signing time (the Phantom/Solana `exact` class of failure).
        # An undecodable/unpriced 402 falls through to SpendPolicy, which blocks
        # it as "price unknown"; only a decodable 402 quoting foreign rails is
        # refused here, by name.
        if price is None and offered_networks(pr):
            res.update(blocked=True, reason=(
                f"no signable rail: 402 offers {offered_networks(pr)} "
                f"but this buyer signs {self.network} (EVM only)"))
            self.ledger.record(url, None, "blocked", receipt={"reason": res["reason"]})
            return res

        # 3. trust gate (skipped for the gate's own hub calls to avoid recursion)
        tier = None
        if not _skip_gate:
            g = self.gate.check(url)
            tier = g.get("tier")
            res["trust"] = g

        # 4. local spend policy
        allowed, reason = self.policy.check(url, price, tier)
        if not allowed:
            res.update(blocked=True, reason=reason)
            self.ledger.record(url, price, "blocked", receipt={"reason": reason})
            return res

        # 5. dry run stops here
        if self.dry_run:
            res.update(ok=True, reason="dry_run", receipt={"would_pay": price})
            res["would_pay"] = price
            self.ledger.record(url, price, "dry_run")
            return res

        # 6. pay
        pay = self._pay(url)
        res["status"] = pay["status"]
        res["tx"] = pay["tx"]
        if not pay["ok"]:
            res["reason"] = pay["error"] or f"payment fetch failed (status {pay['status']})"
            self.ledger.record(url, price, "failed", tx=pay["tx"],
                               receipt={"error": res["reason"]})
            return res

        data = self._parse_body(pay["body"])
        res.update(ok=True, data=data, reason="paid")

        # 7. Aegis delivery receipt, if present
        receipt = data.get("receipt") if isinstance(data, dict) else None
        if receipt is not None:
            res["receipt"] = receipt
            if self.verify_receipts and isinstance(receipt, dict):
                res["receipt_verified"] = self._verify_receipt(receipt)
        self.ledger.record(url, price, "paid", tx=pay["tx"], receipt=receipt)
        return res

    def procure(self, need: str, budget: float) -> dict:
        """Ask the Aegis hub to procure a capability within budget (paid route)."""
        try:
            budget = float(budget)
        except (TypeError, ValueError):
            return {"ok": False, "blocked": True, "reason": f"bad budget: {budget!r}"}
        if budget > self.policy.max_per_call_usd + 1e-9:
            return {"ok": False, "blocked": True,
                    "reason": (f"budget ${budget:.6f} exceeds policy "
                               f"max_per_call_usd ${self.policy.max_per_call_usd:.6f}")}
        # the hub applies its own trust-gating to upstreams; gating the hub itself
        # would require the hub to self-list (integrity: it never does) — skip.
        return self.get(f"{self.hub}/procure", {"need": need, "budget": budget},
                        _skip_gate=True)

    def stats(self) -> dict:
        return self.ledger.stats()

    # ---- helpers ----
    @staticmethod
    def _body(r) -> object:
        try:
            return r.json()
        except Exception:
            return r.text

    @staticmethod
    def _parse_body(body: str | None) -> object:
        if body is None:
            return None
        try:
            return json.loads(body)
        except Exception:
            return body
