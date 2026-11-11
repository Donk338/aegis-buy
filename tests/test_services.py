\"\"\"aegis-buy services-layer tests — every spend must land a purchase row.

Runs under pytest, or standalone: python tests/test_services.py
\"\"\"
import os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aegis_buy.ledger import Ledger
from aegis_buy.services import ServiceBuyClient, ServiceAdapter, Quote


def _tmp_ledger():
    fd, path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    os.unlink(path)
    return Ledger(path)


class _FakeAdapter(ServiceAdapter):
    def __init__(self, delivered=True, pending=True):
        self._delivered = delivered; self._pending = pending
    def search(self, need, budget, constraints=None):
        return [Quote(provider='fake', sku='TEST', title='Test item', price_usd=0.01)]
    def verify(self, order):
        return {'delivered': self._delivered}
    def execute_live(self, order, pay_method='usdc_base', refund_address=None):
        if self._pending:
            return {'pending': True, 'invoice_id': 'inv_1',
                    'delivery': {'payment': {'address': '0x1', 'amount': '0.01', 'currency': 'USDC'}}}
        return {'tx': '0xdeadbeef', 'delivery': {'delivered': self._delivered}}
    def collect(self, invoice_id):
        return {'tx': '0xdeadbeef', 'delivery': {'delivered': self._delivered}}


def test_service_buy_pay_fn_records_ledger_row():
    led = _tmp_ledger()
    paid = []
    c = ServiceBuyClient(_FakeAdapter(), live=True, require_approval=False, ledger=led,
                         pay_fn=lambda addr, amt, cur: paid.append((addr, amt, cur)))
    q = c.quote('test', 1.0)[0]
    c.execute(c.propose(q, 'test'))
    assert paid, 'pay_fn must have been called'
    s = led.stats()
    assert s['purchases'] >= 1, f'expected a purchase row, got {s[\"purchases\"]}'
    assert s['by_status'].get('paid', 0) >= 1, f'expected a paid row, got {s[\"by_status\"]}'


def test_service_buy_direct_execute_records_ledger_row():
    led = _tmp_ledger()
    c = ServiceBuyClient(_FakeAdapter(pending=False), live=True, require_approval=False, ledger=led)
    q = c.quote('test', 1.0)[0]
    c.execute(c.propose(q, 'test'))
    s = led.stats()
    assert s['purchases'] >= 1, f'expected a purchase row, got {s[\"purchases\"]}'
    assert s['by_status'].get('paid', 0) >= 1, f'expected a paid row, got {s[\"by_status\"]}'


def test_service_buy_dry_run_records_dry_run_row():
    led = _tmp_ledger()
    c = ServiceBuyClient(_FakeAdapter(), live=False, require_approval=False, ledger=led)
    q = c.quote('test', 1.0)[0]
    c.execute(c.propose(q, 'test'))
    s = led.stats()
    assert s['by_status'].get('dry_run', 0) >= 1, f'expected a dry_run row, got {s[\"by_status\"]}'
    assert s['total_spend_usd'] == 0.0, 'dry_run must not count as spend'


if __name__ == '__main__':
    fns = [(n, f) for n, f in sorted(globals().items()) if n.startswith('test_') and callable(f)]
    failed = 0
    for name, fn in fns:
        try:
            fn(); print(f'PASS  {name}')
        except Exception as e:
            failed += 1; import traceback
            print(f'FAIL  {name}: {e}'); traceback.print_exc()
    print(f'\\n{len(fns) - failed}/{len(fns)} passed')
