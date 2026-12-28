from concurrent.futures import ThreadPoolExecutor

import pytest

SHIPPING = {'name': 'Ana Ruiz', 'phone': '+57 300 000 0000', 'address': 'Calle 1 # 2-3', 'city': 'Bogotá'}


@pytest.fixture
def order(customer, count):
    count('p1', 'M', 10)
    count('p2', 'S', 10)
    customer.post('/api/cart', json={'productId': 'p1', 'size': 'M', 'qty': 2})
    customer.post('/api/cart', json={'productId': 'p2', 'size': 'S'})
    response = customer.post('/api/orders', json=SHIPPING)
    assert response.status_code == 201
    return response.json


@pytest.fixture
def pay(customer, order):
    return lambda result='APPROVED': customer.post(f"/api/orders/{order['reference']}/simulated-payment", json={'result': result})


def state(sql):
    return sql('SELECT status, inventory FROM orders')[0] | {v['product_id']: v['stock'] for v in sql(
        "SELECT product_id, stock FROM variants WHERE (product_id, size) IN (('p1','M'), ('p2','S'))")}


def test_order_is_priced_by_the_server(customer, order, sql):
    assert order['status'] == 'PENDIENTE' and order['total'] == 2 * 329000 + 189000
    assert state(sql)['p1'] == 10
    again = customer.post('/api/orders', json={**SHIPPING, 'total': 1}).json
    assert again['reference'] != order['reference'] and again['total'] == order['total']


def test_order_validations(app, customer, sql, count):
    count('p1', 'M', 10)
    assert app.test_client().post('/api/orders', json={**SHIPPING, 'email': 'ana@correo.test'}).status_code == 400
    assert customer.post('/api/orders', json=SHIPPING).status_code == 400
    customer.post('/api/cart', json={'productId': 'p1', 'size': 'M', 'qty': 5})
    assert customer.post('/api/orders', json={**SHIPPING, 'phone': 'abc'}).status_code == 400
    count('p1', 'M', 4)
    assert customer.post('/api/orders', json=SHIPPING).status_code == 409
    assert sql('SELECT COUNT(*) AS n FROM orders')[0]['n'] == 0


def test_approved_payment_is_applied_once(customer, pay, sql):
    assert pay().json['status'] == 'PAGADO' and pay().json['simulated']
    assert pay('DECLINED').json['status'] == 'PAGADO'
    assert state(sql) == {'status': 'PAGADO', 'inventory': 'DESCONTADO', 'p1': 8, 'p2': 9}
    assert customer.get('/api/cart').json['count'] == 0


def test_simultaneous_payments(app, order, sql):
    clients = [app.test_client() for _ in range(6)]
    for client in clients:
        client.post('/api/auth/login', json={'email': 'ana@correo.test', 'password': 'clave-segura'})

    def attempt(client):
        return client.post(f"/api/orders/{order['reference']}/simulated-payment", json={'result': 'APPROVED'}).json['status']
    with ThreadPoolExecutor(6) as pool:
        assert list(pool.map(attempt, clients)) == ['PAGADO'] * 6
    assert state(sql) == {'status': 'PAGADO', 'inventory': 'DESCONTADO', 'p1': 8, 'p2': 9}


@pytest.mark.parametrize('result,expected', [('DECLINED', 'RECHAZADO'), ('ERROR', 'ERROR'), ('VOIDED', 'ANULADO')])
def test_unpaid_results_keep_stock_and_cart(customer, pay, sql, result, expected):
    assert pay(result).json['status'] == expected
    assert state(sql) == {'status': expected, 'inventory': 'LIBERADO', 'p1': 10, 'p2': 10}
    assert customer.get('/api/cart').json['count'] == 3


def test_void_returns_stock(pay, sql):
    pay()
    pay('VOIDED')
    pay()
    assert state(sql) == {'status': 'ANULADO', 'inventory': 'DEVUELTO', 'p1': 10, 'p2': 10}


def test_invalid_result_changes_nothing(pay, sql):
    for result in ('PAGADO', None, 1):
        assert pay(result).status_code == 400
    assert state(sql)['status'] == 'PENDIENTE'


def test_production_turns_simulation_off(app, customer, pay, sql, monkeypatch):
    from urbana.config import load_config
    monkeypatch.setenv('URBANA_ENV', 'production')
    assert load_config()['SIMULATED_PAYMENTS'] is False
    app.config['SIMULATED_PAYMENTS'] = False
    assert pay().status_code == 503
    assert customer.post('/api/orders', json=SHIPPING).status_code == 503
    assert state(sql)['status'] == 'PENDIENTE'


def test_payment_without_units_is_kept_for_the_owner(customer, owner, order, pay, sql, count):
    count('p2', 'S', 0)
    assert pay().json['status'] == 'PAGADO'
    assert state(sql) == {'status': 'PAGADO', 'inventory': 'FALTANTE', 'p1': 10, 'p2': 0}
    assert sql('SELECT issue FROM payment_transactions') == [{'issue': 'FALTANTE'}]
    assert 'se agotó antes de confirmar' in customer.get(f"/pedido/{order['reference']}").text
    assert '1 pago necesita' in owner.get('/panel').text


def test_deleting_a_product_keeps_the_order(owner, customer, order):
    assert owner.post('/panel/prendas/p1/eliminar').status_code == 303
    page = customer.get(f"/pedido/{order['reference']}").text
    assert 'Silueta de lana' in page and 'Camisa estructura' in page


def test_orders_are_private(app, customer, order):
    other = app.test_client()
    other.post('/api/auth/register', json={'name': 'Leo', 'email': 'leo@correo.test', 'password': 'clave-segura'})
    path = f"/api/orders/{order['reference']}"
    assert other.get(f"/pedido/{order['reference']}").status_code == 404
    assert other.post(f'{path}/simulated-payment', json={'result': 'APPROVED'}).status_code == 404
    assert customer.get('/panel/pedidos').status_code == 403
