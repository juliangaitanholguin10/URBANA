"""Sesión, origen de las solicitudes, intentos de acceso y páginas de error."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from pymysql.err import OperationalError

from conftest import OWNER
from urbana import create_app

LOGIN = '/api/auth/login'
WRONG = {**OWNER, 'password': 'otra-clave'}


def test_session_survives_external_links(app):
    cookie = app.test_client().post(LOGIN, json=OWNER).headers['Set-Cookie']
    assert 'SameSite=Lax' in cookie and 'HttpOnly' in cookie


@pytest.mark.parametrize('headers', [{'Origin': 'https://otra.test'}, {'Origin': 'null'}, {'Origin': 'http://localhost.otra.test'},
                                     {'Sec-Fetch-Site': 'cross-site'}, {'Sec-Fetch-Site': 'same-site'}])
def test_other_sites_cannot_change_anything(owner, headers, sql):
    assert owner.post('/panel/prendas/p1/eliminar', headers=headers).status_code == 403
    assert owner.get('/panel', headers=headers).status_code == 200
    assert sql("SELECT COUNT(*) AS n FROM products WHERE id = 'p1'")[0]['n'] == 1


def test_own_pages_can_change_things(owner):
    assert owner.post('/panel/prendas/p1/eliminar', headers={'Origin': 'http://localhost', 'Sec-Fetch-Site': 'same-origin'}).status_code == 303


def test_login_attempts_are_limited(app, clock):
    client = app.test_client()
    assert [client.post(LOGIN, json=WRONG).status_code for _ in range(6)] == [401] * 5 + [429]
    assert client.post(LOGIN, json=OWNER).status_code == 429
    # Otra conexión y otra cuenta no pagan por esos fallos.
    assert app.test_client().post(LOGIN, json=OWNER, environ_base={'REMOTE_ADDR': '10.0.0.9'}).status_code == 200
    assert client.post(LOGIN, json={'email': 'x@correo.test', 'password': 'x'}).status_code == 401
    clock(minutes=15, seconds=5)
    assert client.post(LOGIN, json=OWNER).status_code == 200


def test_a_correct_login_clears_the_failures(app, sql):
    client = app.test_client()
    for _ in range(3):
        for _ in range(4):
            client.post(LOGIN, json=WRONG)
        assert client.post(LOGIN, json=OWNER).status_code == 200
    assert sql('SELECT COUNT(*) AS n FROM login_attempts')[0]['n'] == 0


def test_many_accounts_from_one_ip(app, monkeypatch):
    monkeypatch.setattr('urbana.security.ATTEMPTS_PER_IP', 3)
    client = app.test_client()
    codes = [client.post(LOGIN, json={'email': f'{n}@correo.test', 'password': 'x'}).status_code for n in range(4)]
    assert codes == [401, 401, 401, 429]


def test_simultaneous_logins_never_break(app):
    def attempt(n):
        return app.test_client().post(LOGIN, json=WRONG if n % 2 else OWNER).status_code
    with ThreadPoolExecutor(12) as pool:
        assert set(pool.map(attempt, range(36))) <= {200, 401, 429}


@pytest.mark.parametrize('proxies,last', [(1, 401), (0, 429)])
def test_client_ip_comes_only_from_trusted_proxies(empty_db, settings, proxies, last):
    client = create_app({**settings, 'TRUSTED_PROXIES': proxies}).test_client()
    codes = [client.post(LOGIN, json=WRONG, headers={'X-Forwarded-For': f'10.0.0.{n}'}).status_code for n in range(6)]
    assert codes[-1] == last


def test_errors_are_pages_except_in_the_api(app, sql):
    client = app.test_client()
    page = client.get('/no-existe')
    assert page.status_code == 404 and page.mimetype == 'text/html' and 'No encontramos esta página' in page.text
    assert client.get('/api/no-existe').status_code == 404 and client.get('/api/no-existe').json['error']
    sql("UPDATE collections SET published = 1 WHERE slug = 'baggy'")
    # Una colección sin prendas todavía no se anuncia en el menú.
    assert '/coleccion/baggy' not in client.get('/no-existe').text
    sql("INSERT INTO collection_products (collection_id, product_id) VALUES ('col-baggy', 'p1'), ('col-luxe', 'p1')")
    assert '/coleccion/baggy' in client.get('/no-existe').text and '/coleccion/luxe' not in client.get('/no-existe').text


def test_store_without_mysql(app, monkeypatch, caplog):
    def down(_config):
        raise OperationalError(2003, 'secreto')
    monkeypatch.setattr('urbana.db.connect', down)
    client = app.test_client()
    page = client.get('/estilos')
    assert page.status_code == 503 and 'Volvemos pronto' in page.text and 'secreto' not in page.text
    assert client.get('/no-existe').status_code == 404
    api = client.post('/api/cart', json={'productId': 'p1', 'size': 'M'})
    assert api.status_code == 503 and api.json['error'] and client.get('/salud').status_code == 503
    # El código que ve el cliente es el mismo que queda en el registro.
    code = page.headers['X-Request-ID']
    assert code in page.text and code in [record.solicitud for record in caplog.records]


def test_style_page_is_only_for_development(app):
    client = app.test_client()
    page = client.get('/estilos').text
    assert '$329.000' in page and 'Queda 1' in page
    app.config['DEVELOPMENT'] = False
    assert client.get('/estilos').status_code == 404


def test_health(app, clock):
    client = app.test_client()
    assert client.get('/salud').json == {'estado': 'ok', 'base': 'ok', 'desfase_segundos': 0}
    clock(minutes=5)
    late = client.get('/salud')
    assert late.status_code == 200 and late.json['estado'] == 'revisar'


def test_log_tells_what_happened_without_personal_data(app, caplog):
    client, key = app.test_client(), 'k' * 32
    client.post('/api/cart', json={'productId': 'p1', 'size': 'M'})
    data = {'email': 'ana@correo.test', 'name': 'Ana Ruiz', 'phone': '3001234567', 'address': 'Calle Secreta', 'city': 'Bogotá', 'requestKey': key}
    order = client.post('/api/orders', json=data).json
    access = order['url'].split('/')[-1]
    client.get(order['url'])
    for _ in range(2):
        client.post(f"/api/orders/{order['reference']}/simulated-payment", json={'result': 'APPROVED', 'key': access})
    client.post('/api/cart', json={'productId': 'p1', 'size': 'M', 'qty': 900})
    log = caplog.text
    assert f"Reserva creada: pedido={order['reference']} unidades=1" in log and log.count('resultado=PAGADO') == 1
    assert 'GET /pedido/<reference>/<key> 200' in log and 'POST /api/cart 409' in log and 'SinUnidades' in log
    for private in (access, key, 'ana@', 'Ana Ruiz', '3001234567', 'Secreta', client.get_cookie('urbana_carrito').value):
        assert private not in log


def test_mysql_lost_while_ordering_leaves_nothing_half_done(app, sql, monkeypatch):
    """La conexión se corta con el pedido ya escrito y sin confirmar."""
    from urbana import orders
    client, real = app.test_client(), orders.run
    client.post('/api/cart', json={'productId': 'p1', 'size': 'M'})

    def cut(statement, params=()):
        if statement.startswith('INSERT INTO order_items'):
            sql(f'KILL {orders.fetch_one("SELECT CONNECTION_ID() AS id")["id"]}')
        return real(statement, params)
    data = {'email': 'ana@correo.test', 'name': 'Ana', 'phone': '3001234567', 'address': 'Calle 1', 'city': 'Bogotá'}
    with monkeypatch.context() as patch:
        patch.setattr(orders, 'run', cut)
        assert client.post('/api/orders', json=data).status_code == 503
    assert sql('SELECT COUNT(*) AS n FROM orders')[0]['n'] == 0
    assert client.post('/api/orders', json=data).status_code == 201


def test_new_password_closes_other_sessions(app, owner):
    other = app.test_client()
    other.post(LOGIN, json=OWNER)
    change = {'email': OWNER['email'], 'currentPassword': OWNER['password'], 'password': 'clave-nueva-1'}
    assert owner.patch('/api/owner/profile', json=change).status_code == 200
    assert owner.get('/panel').status_code == 200 and other.get('/panel').status_code == 302


def test_deleted_samples_stay_deleted(settings, app, sql):
    sql('DELETE FROM products')
    create_app(settings)
    assert sql('SELECT COUNT(*) AS n FROM products')[0]['n'] == 0
