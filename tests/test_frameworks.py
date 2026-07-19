import json
import sys

import pytest

sys.path.insert(0, "/home/donk/aegis-buy")
from aegis_buy.frameworks import _impl


@pytest.fixture(autouse=True)
def no_env_key(monkeypatch):
    monkeypatch.delenv("AEGIS_BUYER_KEY", raising=False)
    monkeypatch.delenv("X402_PRIVATE_KEY", raising=False)


class FakeResp:
    def __init__(self, code, data): self.status_code, self._d = code, data
    def json(self): return self._d
    def raise_for_status(self): pass


def test_discover_compacts(monkeypatch):
    rows = [{"url": f"https://s{i}.com", "name": f"s{i}", "category": "data", "tier": "verified",
             "trust_score": 70, "price_usd": 0.01, "noise": "x"} for i in range(20)]
    monkeypatch.setattr(_impl.httpx, "get", lambda *a, **k: FakeResp(200, {"results": rows}))
    out = _impl.discover("prices")
    assert len(out["results"]) == 8 and "noise" not in out["results"][0]


def test_trust_free_first(monkeypatch):
    monkeypatch.setattr(_impl.httpx, "get", lambda *a, **k: FakeResp(200, {"tier": "trusted", "trust_score": 90}))
    assert _impl.trust_check("https://x.com")["tier"] == "trusted"


def test_trust_paid_no_key(monkeypatch):
    monkeypatch.setattr(_impl.httpx, "get", lambda *a, **k: FakeResp(402, {}))
    out = _impl.trust_check("https://x.com")
    assert out["error"] == "no buyer wallet configured" and "hint" in out


def test_paid_get_no_key():
    assert "error" in _impl.paid_get("https://x.com/paid")


def test_procure_no_key():
    assert "error" in _impl.procure("crypto prices", 0.05)


def test_paid_get_uses_client(monkeypatch):
    calls = {}
    class FakeClient:
        def get(self, url, params=None): calls["url"] = url; return {"ok": 1}
    monkeypatch.setattr(_impl, "make_client", lambda pk=None, **k: FakeClient())
    assert _impl.paid_get("https://x.com/paid")["ok"] == 1 and calls["url"] == "https://x.com/paid"


def test_as_text_truncates():
    assert len(_impl.as_text({"a": "x" * 99999})) <= 6000


def test_langchain_tools():
    lc = pytest.importorskip("langchain_core")
    from aegis_buy.frameworks.langchain_tools import get_aegis_tools
    tools = get_aegis_tools()
    names = [t.name for t in tools]
    assert names == ["aegis_discover", "aegis_trust_check", "aegis_paid_get", "aegis_procure"]
    for t in tools:
        assert t.description and t.args_schema is not None


def test_langchain_run_paths(monkeypatch):
    pytest.importorskip("langchain_core")
    from aegis_buy.frameworks import langchain_tools as lt
    monkeypatch.setattr(lt._impl, "discover", lambda *a, **k: {"results": []})
    out = json.loads(lt.AegisDiscoverTool()._run("prices"))
    assert out == {"results": []}
    monkeypatch.setattr(lt._impl, "trust_check", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    out = json.loads(lt.AegisTrustCheckTool()._run("https://x.com"))
    assert "boom" in out["error"]


def test_crewai_tools():
    pytest.importorskip("crewai")
    from aegis_buy.frameworks.crewai_tools import get_aegis_tools
    assert [t.name for t in get_aegis_tools()][0] == "aegis_discover"
