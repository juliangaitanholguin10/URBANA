import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from urbana import wompi

SHIPPING = {'name': 'Ana Ruiz', 'phone': '+57 300 000 0000', 'address': 'Calle 1 # 2-3', 'city': 'Bogotá'}


def signed(transaction, secret='test_events_x', timestamp=1767000000, name='transaction.updated'):
    properties = ['transaction.id', 'transaction.status', 'transaction.amount_in_cents']
    raw = f"{transaction['id']}{transaction['status']}{transaction['amount_in_cents']}{timestamp}{secret}"
    return {'event': name, 'data': {'transaction': transaction}, 'timestamp': timestamp,
            'signature': {'properties': properties, 'checksum': hashlib.sha256(raw.encode()).hexdigest()}}


@pytest.fixture
def order(customer):
    customer.post('/api/cart', json={'productId': 'p1', 'size': 'M', 'qty': 2})
    customer.post('/api/cart', json={'productId': 'p2', 'size': 'S'})
    response = customer.post('/api/orders', json=SHIPPING)
    assert response.status_code == 201
    return response.json


@pytest.fixture
def notify(app, order):
    def send(status='APPROVED', secret='test_events_x', **changes):
        transaction = {'id': 'tx-1', 'status': status, 'reference': order['order']['reference'], 'currency': 'COP',
                       'amount_in_cents': order['checkout']['amountInCents'], 'payment_method_type': 'CARD', **changes}
        return app.test_client().post('/api/webhooks/wompi', json=signed(transaction, secret))
    return send


def state(sql):
    return sql('SELECT status, inventory FROM orders')[0] | {p['id']: p['stock'] for p in sql("SELECT id, stock FROM products WHERE id IN ('p1','p2')")}


def test_signature_matches_wompi_documentation():
    # Ejemplo publicado en docs.wompi.co, widget y checkout web.
    digest = wompi.integrity_signature('sk8-438k4-xmxm392-sn2m', 2490000, 'COP', 'prod_integrity_Z5mMke9x0k8gpErbDqwrJXMqsI6SFli6')
    assert digest.startswith('37c8407')


def test_order_is_priced_by_the_server(customer, order, sql):
    checkout = order['checkout']
    assert order['order']['status'] == 'PENDIENTE'
    assert checkout['amountInCents'] == (2 * 329000 + 189000) * 100
    assert checkout['signature'] == wompi.integrity_signature(checkout['reference'], checkout['amountInCents'], 'COP', 'test_integrity_x')
    assert 'test_integrity' not in str(order) and 'test_events' not in str(order)
    assert state(sql)['p1'] == 10
    again = customer.post('/api/orders', json={**SHIPPING, 'total': 1}).json
    assert again['checkout']['reference'] != checkout['reference'] and again['checkout']['amountInCents'] == checkout['amountInCents']


def test_order_validations(app, customer, sql):
    assert app.test_client().post('/api/orders', json=SHIPPING).status_code == 401
    assert customer.post('/api/orders', json=SHIPPING).status_code == 400
    customer.post('/api/cart', json={'productId': 'p1', 'size': 'M', 'qty': 5})
    assert customer.post('/api/orders', json={**SHIPPING, 'phone': 'abc'}).status_code == 400
    sql("UPDATE products SET stock = 4 WHERE id = 'p1'")
    assert customer.post('/api/orders', json=SHIPPING).status_code == 409
    app.config['WOMPI_EVENTS_SECRET'] = ''
    assert customer.post('/api/orders', json=SHIPPING).status_code == 503
    assert sql('SELECT COUNT(*) AS n FROM orders')[0]['n'] == 0


def test_approved_payment_is_applied_once(customer, notify, sql):
    assert notify().json == {'result': 'aplicado'}
    assert notify().json == {'result': 'repetido'}
    assert state(sql) == {'status': 'PAGADO', 'inventory': 'DESCONTADO', 'p1': 8, 'p2': 9}
    assert customer.get('/api/cart').json['count'] == 0
    assert customer.get('/api/orders').json[0]['status'] == 'PAGADO'


def test_simultaneous_notifications(notify, sql):
    with ThreadPoolExecutor(6) as pool:
        results = [r.json['result'] for r in pool.map(lambda _: notify(), range(6))]
    assert sorted(results) == ['aplicado'] + ['repetido'] * 5
    assert state(sql)['p1'] == 8


def test_forged_or_mismatched_notifications_change_nothing(app, order, notify, sql):
    assert notify(secret='test_events_otro').status_code == 403
    tampered = signed({'id': 'tx-1', 'status': 'DECLINED', 'reference': order['order']['reference'], 'currency': 'COP',
                       'amount_in_cents': order['checkout']['amountInCents']})
    tampered['data']['transaction']['status'] = 'APPROVED'
    unsigned = signed(tampered['data']['transaction'])
    unsigned['signature'] = {'properties': [], 'checksum': hashlib.sha256(b'1767000000test_events_x').hexdigest()}
    for event in (tampered, unsigned, {}, {'data': 'x', 'timestamp': 1, 'signature': {'properties': ['transaction.id'], 'checksum': ''}}):
        assert app.test_client().post('/api/webhooks/wompi', json=event).status_code == 403
    assert notify(amount_in_cents=100).json == {'result': 'ignorado'}
    assert notify(currency='USD').json == {'result': 'ignorado'}
    assert notify(reference='URB-OTRA').json == {'result': 'ignorado'}
    assert state(sql) == {'status': 'PENDIENTE', 'inventory': 'PENDIENTE', 'p1': 10, 'p2': 10}


@pytest.mark.parametrize('status,expected', [('DECLINED', 'RECHAZADO'), ('ERROR', 'ERROR'), ('VOIDED', 'ANULADO'), ('PENDING', 'PENDIENTE')])
def test_unpaid_results_keep_stock_and_cart(customer, notify, sql, status, expected):
    notify(status)
    assert state(sql) == {'status': expected, 'inventory': 'PENDIENTE', 'p1': 10, 'p2': 10}
    assert customer.get('/api/cart').json['count'] == 3


def test_void_returns_stock_and_late_approval_is_ignored(notify, sql):
    notify()
    notify('VOIDED')
    assert state(sql) == {'status': 'ANULADO', 'inventory': 'DEVUELTO', 'p1': 10, 'p2': 10}
    assert notify().json == {'result': 'repetido'}
    assert state(sql)['status'] == 'ANULADO'


def test_later_decline_does_not_undo_a_paid_order(notify, sql):
    notify('DECLINED', id='tx-0')
    notify()
    notify('DECLINED', id='tx-2')
    assert state(sql) == {'status': 'PAGADO', 'inventory': 'DESCONTADO', 'p1': 8, 'p2': 9}


def test_paid_without_enough_stock_is_flagged(owner, notify, sql):
    sql("UPDATE products SET stock = 0 WHERE id = 'p2'")
    notify()
    assert state(sql) == {'status': 'PAGADO', 'inventory': 'FALTANTE', 'p1': 10, 'p2': 0}
    assert owner.get('/api/owner/orders').json[0]['inventory'] == 'FALTANTE'


def test_deleting_a_product_keeps_the_order(owner, customer, order):
    owner.delete('/api/products/p1')
    assert [i['name'] for i in customer.get('/api/orders').json[0]['items']] == ['Silueta de lana', 'Camisa estructura']


def test_orders_are_private(app, customer, order):
    other = app.test_client()
    other.post('/api/auth/register', json={'name': 'Leo', 'email': 'leo@correo.test', 'password': 'clave-segura'})
    assert other.get(f"/api/orders/{order['order']['reference']}").status_code == 404
    assert customer.get('/api/owner/orders').status_code == 403


def test_verify_asks_wompi_and_not_the_browser(customer, order, sql, monkeypatch):
    path, answer = f"/api/orders/{order['order']['reference']}/verify", {}
    monkeypatch.setattr(wompi, 'fetch_transaction', lambda *_: answer.get('data'))
    assert customer.post(path, json={'transactionId': 'tx-1', 'status': 'APPROVED'}).json['status'] == 'PENDIENTE'
    answer['data'] = {'id': 'tx-1', 'status': 'APPROVED', 'reference': 'URB-OTRA', 'currency': 'COP', 'amount_in_cents': order['checkout']['amountInCents']}
    assert customer.post(path, json={'transactionId': 'tx-1'}).json['status'] == 'PENDIENTE'
    answer['data']['reference'] = order['order']['reference']
    assert customer.post(path, json={'transactionId': 'tx-1'}).json['status'] == 'PAGADO'
