"""Pagos reales contra un Wompi de mentira: nada sale a internet."""
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlparse

import pytest

from test_compra import SHIPPING, M, buy, guest, key_of, lines  # noqa: F401
from urbana.config import load_config
from urbana.pagos import conciliar
from urbana.wompi import firma
from wompi_falso import LLAVES, WompiFalso

TOTAL = 32900000


@pytest.fixture
def order(guest, wompi):  # noqa: F811
    return buy(guest).json


def checkout(client, order):
    return client.post(f"/api/orders/{order['reference']}/checkout", json={'key': key_of(order)})


def notify(app, pago, **extra):
    return app.test_client().post('/api/webhooks/wompi', json=WompiFalso.aviso(pago, **extra)).status_code


def state(sql, reference):
    row = sql('SELECT status, inventory FROM orders WHERE reference = %s', (reference,))[0]
    return row['status'], row['inventory'], sql("SELECT stock FROM variants WHERE product_id = 'p1' AND size = 'M'")[0]['stock']


def issues(sql):
    return [row['issue'] for row in sql('SELECT issue FROM payment_transactions WHERE issue IS NOT NULL AND resolved_at IS NULL ORDER BY id')]


def run_task(app):
    with app.app_context():
        return conciliar()


def test_checkout_is_signed_and_keeps_the_key(guest, order, wompi):  # noqa: F811
    response = checkout(guest, order)
    query = {k: v[0] for k, v in parse_qs(urlparse(response.json['url']).query).items()}
    assert response.json['url'].startswith(wompi.url) and wompi.firma_valida(query)
    assert query['amount-in-cents'] == str(TOTAL) and query['reference'] == order['reference'] and query['redirect-url'] == 'http://localhost/pago/regreso'
    assert query['expiration-time'][:19] == order['reservedUntil'][:19]
    assert key_of(order) not in response.json['url'] and SHIPPING['email'] not in response.json['url']
    assert 'HttpOnly' in response.headers['Set-Cookie'] and 'Path=/pago' in response.headers['Set-Cookie']


def test_official_signature_example():
    # Ejemplo publicado en docs.wompi.co, paso 3 de Widget & Checkout Web.
    assert firma('sk8-438k4-xmxm392-sn2m', 2490000, 'COP', '', 'prod_integrity_Z5mMke9x0k8gpErbDqwrJXMqsI6SFli6') == \
        '37c8407747e595535433ef8f6a811d853cd943046624a0ec04662b17bbf33bf5'


def test_checkout_is_private_and_simulation_is_off(app, guest, order):  # noqa: F811
    path = f"/api/orders/{order['reference']}"
    for action in ('checkout', 'estado'):
        assert app.test_client().post(f'{path}/{action}', json={'key': 'x'}).status_code == 404
    assert guest.post(f'{path}/simulated-payment', json={'result': 'APPROVED', 'key': key_of(order)}).status_code == 503
    page = guest.get(order['url']).text
    assert 'Ir a pagar' in page and 'Aprobar pago' not in page


def test_return_asks_wompi_and_not_the_browser(guest, order, wompi, sql):  # noqa: F811
    checkout(guest, order)
    back = guest.get('/pago/regreso?id=inventado&status=APPROVED')
    assert back.headers['Location'] == order['url'] and state(sql, order['reference']) == ('PENDIENTE', 'RESERVADO', 5)
    assert 'No pagues otra vez' in guest.get(order['url']).text
    wompi.pagar(order['reference'], TOTAL)
    sql('UPDATE orders SET payment_checked_at = NULL')
    guest.get('/pago/regreso')
    assert state(sql, order['reference']) == ('PAGADO', 'DESCONTADO', 4) and not lines(guest)
    assert 'Compra confirmada' in guest.get(order['url']).text
    # El correo del pagador no se guarda.
    assert 'pagador@' not in str(sql('SELECT * FROM payment_transactions'))


def test_return_without_the_cookie(app, customer, wompi):
    assert app.test_client().get('/pago/regreso?id=1').status_code == 404
    assert customer.get('/pago/regreso').headers['Location'] == '/cuenta'


def test_repeated_and_late_notices(app, order, wompi, sql):
    pago = wompi.pagar(order['reference'], TOTAL)
    with ThreadPoolExecutor(5) as pool:
        assert set(pool.map(lambda _: notify(app, pago), range(5))) == {200}
    for status in ('PENDING', 'DECLINED', 'APPROVED'):
        notify(app, {**pago, 'status': status})
    assert state(sql, order['reference']) == ('PAGADO', 'DESCONTADO', 4) and issues(sql) == []


def test_false_notices(app, order, wompi, sql):
    pago = wompi.pagar(order['reference'], TOTAL)
    event = WompiFalso.aviso(pago)
    unsigned = {**event, 'signature': {**event['signature'], 'properties': ['transaction.id']}}
    changed = {**event, 'data': {'transaction': {**pago, 'amount_in_cents': 1}}}
    client = app.test_client()
    for bad in (unsigned, changed, {}, [], {'signature': 1}, {**event, 'signature': {**event['signature'], 'properties': [[1]]}}):
        assert client.post('/api/webhooks/wompi', json=bad).status_code == 400, bad
    assert client.post('/api/webhooks/wompi', data='{').status_code == 400
    # Auténticos, pero de otro ambiente, de otro tipo o de otra tienda.
    assert notify(app, pago, environment='prod') == notify(app, pago, event='nequi_token.updated') == 200
    assert notify(app, wompi.pagar('OTRA', TOTAL)) == notify(app, {**pago, 'currency': None}) == 200
    assert state(sql, order['reference'])[0] == 'PENDIENTE' and not sql('SELECT id FROM payment_transactions')


def test_a_notice_cannot_be_reused_for_another_order(app, guest, order, wompi, sql):  # noqa: F811
    pago = wompi.pagar(order['reference'], TOTAL)
    notify(app, pago)
    guest.post('/api/cart', json=M)
    other = buy(guest).json
    assert notify(app, {**pago, 'reference': other['reference']}) == 200
    assert state(sql, other['reference'])[0] == 'PENDIENTE'


def test_pending_payment_holds_the_units(guest, order, wompi, clock, sql):  # noqa: F811
    checkout(guest, order)
    pago = wompi.pagar(order['reference'], TOTAL, 'PENDING', 'PSE')
    status = lambda: guest.post(f"/api/orders/{order['reference']}/estado", json={'key': key_of(order)}).json
    assert status() == {'status': 'PENDIENTE', 'paying': True}
    assert 'No vuelvas a pagar' in guest.get(order['url']).text and 'Ir a pagar' not in guest.get(order['url']).text
    assert checkout(guest, order).json['url'] == order['url']
    clock(minutes=40)
    # Mientras sigue en proceso no se puede crear otro pedido ni pagar dos veces.
    assert buy(guest).json == {'url': '/pago/regreso'} and state(sql, order['reference'])[:2] == ('PENDIENTE', 'RESERVADO')
    pago['status'] = 'APPROVED'
    clock(minutes=1)
    assert status() == {'status': 'PAGADO', 'paying': False}


def test_stuck_payment_frees_the_customer_after_an_hour(guest, order, wompi, clock, sql, app):  # noqa: F811
    checkout(guest, order)
    pago = wompi.pagar(order['reference'], TOTAL, 'PENDING', 'PSE')
    guest.get('/pago/regreso')
    clock(minutes=61)
    second = buy(guest)
    assert second.status_code == 201 and state(sql, order['reference'])[:2] == ('ANULADO', 'LIBERADO')
    # Si el banco aprueba después, el dinero no se pierde: el dueño decide.
    notify(app, {**pago, 'status': 'APPROVED'})
    assert state(sql, order['reference']) == ('PAGADO', 'DESCONTADO', 4) and issues(sql) == ['REEMPLAZADO']


def test_new_order_first_confirms_the_previous_payment(guest, order, wompi, sql):  # noqa: F811
    checkout(guest, order)
    wompi.pagar(order['reference'], TOTAL)
    assert buy(guest).json == {'url': '/pago/regreso'}
    assert state(sql, order['reference'])[0] == 'PAGADO' and sql('SELECT COUNT(*) AS n FROM orders')[0]['n'] == 1


def test_retry_after_a_declined_payment(app, guest, order, wompi, clock, sql):  # noqa: F811
    notify(app, wompi.pagar(order['reference'], TOTAL, 'DECLINED'))
    assert state(sql, order['reference']) == ('RECHAZADO', 'RESERVADO', 5) and lines(guest) == {'M': 1}
    assert 'El pago fue rechazado' in guest.get(order['url']).text
    # Wompi permite reintentar unos minutos con la misma referencia.
    second = wompi.pagar(order['reference'], TOTAL, 'PENDING', 'NEQUI')
    notify(app, second)
    assert state(sql, order['reference'])[0] == 'PENDIENTE'
    notify(app, {**second, 'status': 'APPROVED'})
    assert state(sql, order['reference']) == ('PAGADO', 'DESCONTADO', 4) and issues(sql) == []


def test_declined_units_are_released(app, guest, order, wompi, count, clock, sql):  # noqa: F811
    count('p1', 'M', 1)
    other = app.test_client()
    notify(app, wompi.pagar(order['reference'], TOTAL, 'DECLINED'))
    assert other.post('/api/cart', json=M).status_code == 409
    clock(minutes=6)
    assert other.post('/api/cart', json=M).status_code == 201 and buy(other).status_code == 201


def test_new_order_after_a_declined_one(app, guest, order, wompi, sql):  # noqa: F811
    notify(app, wompi.pagar(order['reference'], TOTAL, 'DECLINED'))
    assert buy(guest).status_code == 201
    assert state(sql, order['reference'])[:2] == ('RECHAZADO', 'LIBERADO')


def test_paid_without_units(app, guest, owner, order, wompi, count, clock, sql):  # noqa: F811
    count('p1', 'M', 1)
    clock(minutes=16)
    other = app.test_client()
    other.post('/api/cart', json=M)
    assert buy(other).status_code == 201
    pago = wompi.pagar(order['reference'], TOTAL, method='NEQUI')
    notify(app, pago)
    # No le quita la prenda a quien la tiene apartada.
    assert state(sql, order['reference']) == ('PAGADO', 'FALTANTE', 1) and issues(sql) == ['FALTANTE']
    page = guest.get(order['url']).text
    assert 'Recibimos tu pago' in page and 'La tienda te contactará' in page
    page = owner.get('/panel/pedidos').text
    assert 'Por resolver' in page and 'haz una transferencia' in page and '1 pago necesita' in owner.get('/panel').text
    assert owner.post('/panel/pedidos/resolver', data={'pago': pago['id'], 'nota': ''}).status_code == 400
    assert guest.post('/panel/pedidos/resolver', data={'pago': pago['id'], 'nota': 'x'}).status_code in (302, 403)
    assert issues(sql) == ['FALTANTE']
    assert owner.post('/panel/pedidos/resolver', data={'pago': pago['id'], 'nota': 'Devuelto por Nequi'}).status_code == 303
    page = owner.get('/panel/pedidos').text
    assert issues(sql) == [] and 'Devuelto por Nequi' in page and 'Por resolver' not in page


def test_second_payment_and_wrong_amount(app, order, owner, wompi, sql):
    wrong = wompi.pagar(order['reference'], 100)
    notify(app, wrong)
    assert state(sql, order['reference']) == ('PENDIENTE', 'RESERVADO', 5) and issues(sql) == ['MONTO']
    notify(app, wompi.pagar(order['reference'], TOTAL))
    extra = wompi.pagar(order['reference'], TOTAL)
    notify(app, extra)
    assert state(sql, order['reference']) == ('PAGADO', 'DESCONTADO', 4) and issues(sql) == ['MONTO', 'DUPLICADO']
    # Anular el segundo pago no toca el pedido.
    notify(app, {**extra, 'status': 'VOIDED'})
    assert state(sql, order['reference']) == ('PAGADO', 'DESCONTADO', 4) and issues(sql) == ['MONTO']
    assert 'no coincide con el pedido' in owner.get('/panel/pedidos').text


def test_void_returns_the_units(app, guest, order, wompi, sql):  # noqa: F811
    pago = wompi.pagar(order['reference'], TOTAL)
    notify(app, pago)
    notify(app, {**pago, 'status': 'VOIDED'})
    assert state(sql, order['reference']) == ('ANULADO', 'DEVUELTO', 5)
    assert 'depende de tu banco' in guest.get(order['url']).text


def test_paying_an_expired_order(app, guest, order, wompi, count, clock, sql):  # noqa: F811
    clock(minutes=16)
    assert checkout(guest, order).json['url'].startswith(wompi.url)
    until = sql('SELECT reserved_until FROM orders')[0]['reserved_until']
    clock(minutes=16)
    count('p1', 'M', 0)
    refused = checkout(guest, order)
    assert refused.status_code == 409 and 'agotada' in refused.json['error']
    assert sql('SELECT reserved_until FROM orders')[0]['reserved_until'] == until
    clock(hours=24)
    count('p1', 'M', 5)
    assert 'venció' in checkout(guest, order).json['error']


def test_a_lost_notice_is_recovered(app, guest, order, owner, wompi, clock, sql):  # noqa: F811
    checkout(guest, order)
    wompi.pagar(order['reference'], TOTAL)
    clock(minutes=16)
    assert 'Hay pagos sin consultar' in owner.get('/panel').text
    wompi.caido = True
    assert run_task(app) == (0, False) and state(sql, order['reference'])[0] == 'PENDIENTE'
    wompi.caido = False
    clock(minutes=5)
    assert run_task(app) == (1, True) and state(sql, order['reference'])[0] == 'PAGADO'
    assert run_task(app) == (0, True)
    clock(days=4)
    assert run_task(app) == (0, True)
    assert 'Hay pagos sin consultar' not in owner.get('/panel').text


def test_replaced_order_is_still_reviewed(app, guest, order, wompi, clock, sql):  # noqa: F811
    checkout(guest, order)
    second = buy(guest).json
    wompi.pagar(order['reference'], TOTAL)
    clock(minutes=5)
    run_task(app)
    assert state(sql, order['reference'])[0] == 'PAGADO' and issues(sql) == ['REEMPLAZADO'] and state(sql, second['reference'])[0] == 'PENDIENTE'


def test_wompi_down_keeps_the_order_open(guest, order, wompi, sql):  # noqa: F811
    checkout(guest, order)
    wompi.caido = True
    assert guest.get('/pago/regreso').status_code == 302
    assert state(sql, order['reference']) == ('PENDIENTE', 'RESERVADO', 5)
    # Preguntar muchas veces no golpea a Wompi.
    for _ in range(4):
        guest.post(f"/api/orders/{order['reference']}/estado", json={'key': key_of(order)})
    assert wompi.consultas == 1


def test_turning_payments_off_keeps_confirming(app, guest, order, wompi, sql):  # noqa: F811
    checkout(guest, order)
    app.config['WOMPI_PUBLIC_KEY'] = ''
    assert checkout(guest, order).status_code == buy(guest).status_code == 503
    notify(app, wompi.pagar(order['reference'], TOTAL))
    assert state(sql, order['reference'])[0] == 'PAGADO'
    app.config['WOMPI_EVENTS_SECRET'] = ''
    assert notify(app, wompi.pagar(order['reference'], TOTAL)) == 404


def test_keys_of_another_environment_stop_the_store(monkeypatch):
    for name in (*LLAVES, 'PUBLIC_URL'):
        monkeypatch.setenv(name, '')
    monkeypatch.setenv('URBANA_ENV', 'development')
    assert load_config()['SIMULATED_PAYMENTS']
    monkeypatch.setenv('WOMPI_PUBLIC_KEY', 'pub_test_x')
    with pytest.raises(SystemExit, match='falta WOMPI_PRIVATE_KEY'):
        load_config()
    for name, value in LLAVES.items():
        monkeypatch.setenv(name, value)
    for url in ('http://tienda.test', 'https://tienda.test/ruta', 'tienda.test'):
        monkeypatch.setenv('PUBLIC_URL', url)
        with pytest.raises(SystemExit, match='PUBLIC_URL'):
            load_config()
    monkeypatch.setenv('PUBLIC_URL', 'https://tienda.test/')
    config = load_config()
    assert not config['SIMULATED_PAYMENTS'] and config['WOMPI_API'] == 'https://sandbox.wompi.co/v1' and config['PUBLIC_URL'] == 'https://tienda.test'
    monkeypatch.setenv('URBANA_ENV', 'production')
    with pytest.raises(SystemExit) as error:
        load_config()
    assert 'pub_prod_' in str(error.value) and 'pub_test_x' not in str(error.value)


def test_notice_with_broken_text(app, order, wompi):
    event = WompiFalso.aviso(wompi.pagar(order['reference'], TOTAL))
    event['data']['transaction']['id'] = '\ud800'
    assert app.test_client().post('/api/webhooks/wompi', data=json.dumps(event)).status_code == 400


def test_login_after_a_declined_payment(app, guest, order, wompi, count, customer):  # noqa: F811
    count('p1', 'M', 1)
    notify(app, wompi.pagar(order['reference'], TOTAL, 'DECLINED'))
    # Sus propias unidades, todavía apartadas para reintentar, no cuentan contra la cuenta a la que entra.
    assert guest.post('/api/auth/login', json={'email': 'ana@correo.test', 'password': 'clave-segura'}).status_code == 200
    assert lines(guest) == {'M': 1} and buy(guest).status_code == 201


def test_wompi_down_does_not_slow_every_customer(app, order, guest, wompi, clock, sql):  # noqa: F811
    other = app.test_client()
    other.post('/api/cart', json=M)
    second = buy(other).json
    checkout(guest, order), checkout(other, second)
    wompi.caido = True
    status = lambda client, bought: client.post(f"/api/orders/{bought['reference']}/estado", json={'key': key_of(bought)}).json['status']
    status(guest, order), status(other, second)
    assert wompi.consultas == 1
    wompi.caido = False
    wompi.pagar(second['reference'], TOTAL)
    clock(seconds=31)
    assert status(other, second) == 'PAGADO'


def test_order_without_shipping_is_not_charged(guest, order, wompi, sql):  # noqa: F811
    sql('UPDATE orders SET shipping_in_cents = NULL')
    assert checkout(guest, order).status_code == 409


def test_retry_in_process_without_units(app, guest, order, wompi, count):  # noqa: F811
    notify(app, wompi.pagar(order['reference'], TOTAL, 'DECLINED'))
    count('p1', 'M', 0)
    notify(app, wompi.pagar(order['reference'], TOTAL, 'PENDING', 'PSE'))
    page = guest.get(order['url']).text
    assert 'No vuelvas a pagar' in page and 'No se hizo ningún cobro' not in page


def test_paying_again_after_a_wrong_amount_is_resolved(app, guest, owner, order, wompi):  # noqa: F811
    wrong = wompi.pagar(order['reference'], 100)
    notify(app, wrong)
    assert checkout(guest, order).json['url'] == order['url']
    owner.post('/panel/pedidos/resolver', data={'pago': wrong['id'], 'nota': 'Devuelto'})
    assert 'Ir a pagar' in guest.get(order['url']).text and checkout(guest, order).json['url'].startswith(wompi.url)
