"""Comprar sin cuenta: carrito de invitado, unión con la cuenta, enlace privado, drops y looks."""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from urbana.inventario import ahora

SHIPPING = {'email': 'ana@correo.test', 'name': 'Ana Ruiz', 'phone': '3000000000', 'address': 'Calle 1 # 2-3', 'city': 'Bogotá'}
ACCOUNT = {'name': 'Ana', 'email': 'ana@correo.test', 'password': 'clave-segura'}
M, L = {'productId': 'p1', 'size': 'M'}, {'productId': 'p1', 'size': 'L'}


@pytest.fixture
def guest(app, count):
    count('p1', 'M', 5)
    count('p1', 'L', 5)
    client = app.test_client()
    assert client.post('/api/cart', json=M).status_code == 201
    return client


def buy(client, **extra):
    return client.post('/api/orders', json={**SHIPPING, **extra})


def key_of(order):
    return order['url'].split('/')[-1]


def pay(client, order, key=None, result='APPROVED'):
    return client.post(f"/api/orders/{order['reference']}/simulated-payment", json={'result': result, 'key': key or key_of(order)})


def lines(client):
    return {i['size']: i['qty'] for i in client.get('/api/cart').json['items']}


def test_guest_cart_lives_in_the_browser(app, guest, sql):
    cookie = guest.get_cookie('urbana_carrito')
    assert cookie.http_only and cookie.same_site == 'Lax' and cookie.max_age == 30 * 86400
    # En la base queda el hash, no la clave.
    assert cookie.value not in str(sql('SELECT * FROM carts')) and lines(guest) == {'M': 1}
    stranger = app.test_client()
    assert stranger.get('/api/cart').json['items'] == [] and stranger.get_cookie('urbana_carrito') is None
    assert 'Carrito, 1 unidad"' in guest.get('/').text and 'Silueta de lana' in guest.get('/carrito').text
    # Una clave inventada recibe otra nueva.
    stranger.set_cookie('urbana_carrito', 'inventada')
    stranger.post('/api/cart', json=M)
    assert stranger.get_cookie('urbana_carrito').value != 'inventada'


def test_old_guest_carts_are_deleted(app, guest, customer, clock, sql):
    customer.post('/api/cart', json=M)
    clock(days=20)
    guest.patch('/api/cart', json={**M, 'qty': 2})
    clock(days=20)
    app.test_client().post('/api/cart', json=M)
    assert lines(guest) == {'M': 2}
    clock(days=11)
    app.test_client().post('/api/cart', json=M)
    assert lines(guest) == {} and lines(customer) == {'M': 1}


def test_changing_size(guest, count, sql):
    ids = {v['size']: v['id'] for v in sql("SELECT id, size FROM variants WHERE product_id = 'p1'")}
    other = sql("SELECT id FROM variants WHERE product_id = 'p2' LIMIT 1")[0]['id']
    move = lambda old, new: guest.patch('/api/cart', json={'variantId': ids[old], 'newVariantId': ids.get(new, new)})
    assert move('M', 'L').status_code == 200 and lines(guest) == {'L': 1}
    guest.post('/api/cart', json={**M, 'qty': 3})
    assert move('M', 'L').status_code == 200 and lines(guest) == {'L': 4}
    count('p1', 'M', 3)
    assert move('L', 'M').status_code == 409 and lines(guest) == {'L': 4}
    assert move('L', other).status_code == move('L', 'nada').status_code == move('S', 'M').status_code == 404
    assert move('L', 'L').status_code == 200 and lines(guest) == {'L': 4}


def test_drop_limit_when_changing_size(guest, sql):
    ids = {v['size']: v['id'] for v in sql("SELECT id, size FROM variants WHERE product_id = 'p1'")}
    guest.post('/api/cart', json=L)
    drop(sql, timedelta(hours=-1))
    assert guest.patch('/api/cart', json={'variantId': ids['M'], 'newVariantId': ids['L']}).status_code == 200
    assert lines(guest) == {'L': 2}


def test_cart_page_explains_and_blocks(guest, count):
    guest.patch('/api/cart', json={**M, 'qty': 4})
    count('p1', 'M', 2)
    data = guest.get('/api/cart?html=1').json
    assert 'quedan 2' in data['html'] and 'Dejar 2' in data['html'] and 'href="/compra"' not in data['html']
    assert data['html'] in guest.get('/carrito').text
    assert guest.get('/compra').location == '/carrito'
    count('p1', 'M', 0)
    assert 'agotada' in guest.get('/carrito').text and 'Dejar' not in guest.get('/carrito').text
    guest.delete('/api/cart', json=M)
    assert 'Tu carrito está vacío' in guest.get('/carrito').text


def test_login_joins_both_carts(app, guest, customer, count):
    count('p2', 'S', 5)
    customer.post('/api/cart', json={**M, 'qty': 3})
    guest.patch('/api/cart', json={**M, 'qty': 4})
    guest.post('/api/cart', json={'productId': 'p2', 'size': 'S', 'qty': 2})
    old_key = guest.get_cookie('urbana_carrito').value
    response = guest.post('/api/auth/login', json=ACCOUNT)
    assert response.json['notices'] == ['Silueta de lana, talla M: tu carrito quedó con 5 porque no puedes llevar más.']
    assert lines(guest) == lines(customer) == {'M': 5, 'S': 2}
    # La clave anterior ya no sirve y cerrar sesión deja el navegador sin carrito.
    assert guest.get_cookie('urbana_carrito') is None
    copy = app.test_client()
    copy.set_cookie('urbana_carrito', old_key)
    assert lines(copy) == {}
    guest.post('/api/auth/logout')
    assert lines(guest) == {} and lines(customer) == {'M': 5, 'S': 2}
    assert guest.post('/api/auth/login', json=ACCOUNT).json['notices'] == []


def test_joining_respects_sold_out_and_drops(guest, customer, count, sql):
    count('p2', 'S', 1)
    guest.post('/api/cart', json={'productId': 'p2', 'size': 'S'})
    guest.post('/api/cart', json=L)
    customer.post('/api/cart', json=M)
    count('p2', 'S', 0)
    drop(sql, timedelta(hours=-1))
    notices = guest.post('/api/auth/login', json=ACCOUNT).json['notices']
    assert sum(lines(guest).values()) == 2 and set(lines(guest)) == {'M'}
    assert len(notices) == 2 and any('no pasó a tu carrito' in n for n in notices)


def test_joining_keeps_the_pending_order(guest, customer, count, sql):
    count('p1', 'M', 1)
    order = buy(guest).json
    assert guest.post('/api/auth/login', json=ACCOUNT).json['notices'] == []
    assert lines(guest) == {'M': 1}
    assert pay(guest, order).json['status'] == 'PAGADO' and lines(guest) == {}


def test_guest_buys_and_keeps_a_private_link(app, guest, sql):
    order = buy(guest, requestKey='a' * 32).json
    assert buy(guest, requestKey='a' * 32).json['url'] == order['url']
    key, stranger = key_of(order), app.test_client()
    assert key not in str(sql('SELECT * FROM orders')) and 'a' * 32 not in str(sql('SELECT * FROM orders'))
    page = stranger.get(order['url'])
    assert page.status_code == 200 and 'Calle 1' in page.text and 'noindex' in page.text and page.headers['Referrer-Policy'] == 'same-origin'
    for path in (f"/pedido/{order['reference']}", f"/pedido/{order['reference']}/{key[:-1]}x", f'/pedido/URB-0/{key}'):
        assert stranger.get(path).status_code == 404
    assert pay(stranger, order, 'otra').status_code == 404
    assert pay(guest, order).json['status'] == 'PAGADO' and lines(guest) == {}
    assert 'Compra confirmada' in guest.get(order['url']).text


def test_guest_order_needs_an_email(guest):
    for email in ('', 'ana', None):
        assert buy(guest, email=email).status_code == 400


def test_new_order_replaces_the_guest_one(guest, count):
    count('p1', 'M', 1)
    old, new = buy(guest).json, buy(guest).json
    assert pay(guest, old).status_code == 409 and 'Pedido anulado' in guest.get(old['url']).text
    assert pay(guest, new).json['status'] == 'PAGADO'


def test_double_click_buys_once(guest, sql):
    def attempt(_):
        copy = guest.application.test_client()
        copy.set_cookie('urbana_carrito', guest.get_cookie('urbana_carrito').value)
        return buy(copy, requestKey='b' * 32).json['url']
    with ThreadPoolExecutor(5) as pool:
        assert len(set(pool.map(attempt, range(5)))) == 1
    assert sql('SELECT COUNT(*) AS n FROM orders')[0]['n'] == 1


def test_account_only_gets_the_order_it_can_prove(app, guest, sql):
    order = buy(guest).json
    pay(guest, order)
    # Mismo correo sin la clave: no recibe nada.
    thief = app.test_client()
    thief.post('/api/auth/register', json={**ACCOUNT, 'reference': order['reference'], 'key': 'x'})
    assert 'Cuando compres' in thief.get('/cuenta').text
    assert thief.post(f"/api/orders/{order['reference']}/account", json={'key': 'x'}).status_code == 409
    data = {**ACCOUNT, 'email': 'otra@correo.test', 'reference': order['reference'], 'key': key_of(order)}
    guest.post('/api/auth/register', json=data)
    assert order['reference'] in guest.get('/cuenta').text and guest.get(f"/pedido/{order['reference']}").status_code == 200
    # Ya tiene dueño: el enlace no lo pasa a otra cuenta.
    assert thief.post(f"/api/orders/{order['reference']}/account", json={'key': key_of(order)}).status_code == 409
    assert thief.get(f"/pedido/{order['reference']}").status_code == 404


def test_checkout_remembers_only_unpaid_data(app, guest):
    assert 'Calle 1' not in guest.get('/compra').text
    order = buy(guest).json
    assert 'Calle 1' in guest.get('/compra').text
    pay(guest, order, result='DECLINED')
    assert 'Calle 1' in guest.get('/compra').text and 'Volver a intentar' in guest.get(order['url']).text
    pay(guest, buy(guest).json)
    guest.post('/api/cart', json=M)
    # Hubo un intento rechazado antes: tampoco se muestra a la siguiente persona del mismo navegador.
    assert 'Calle 1' not in guest.get('/compra').text


def test_production_shows_payments_as_unavailable(app, guest):
    order = buy(guest).json
    app.config['SIMULATED_PAYMENTS'] = False
    assert 'todavía no están disponibles' in guest.get('/compra').text and 'Aprobar pago' not in guest.get(order['url']).text


def test_owner_account_page(owner):
    page = owner.get('/cuenta').text
    assert 'Abrir panel' in page and 'data-metodo="PATCH"' in page


def drop(sql, opens, closes=None, published=1, slug='drop-1'):
    now = ahora()
    sql('INSERT INTO collections (id,slug,name,published,opens_at,closes_at) VALUES (%s,%s,%s,%s,%s,%s)',
        (slug, slug, slug.title(), published, now + opens, closes and now + closes))
    sql("INSERT INTO collection_products (collection_id,product_id) VALUES (%s,'p1')", (slug,))


def test_drop_page_opens_on_the_second(app, sql, clock):
    client = app.test_client()
    assert client.get('/drop/drop-1').status_code == 404 and 'href="/drops"' not in client.get('/').text
    drop(sql, timedelta(minutes=10), timedelta(hours=1))
    page = client.get('/drop/drop-1').text
    assert 'data-abre' in page and 'Próximo drop' in page and 'data-variante' not in page
    assert 'Próximos</h2>' in client.get('/drops').text and '>Drop-1</h1>' in client.get('/').text
    assert '/drop/drop-1' in client.get('/prenda/silueta-de-lana').text
    clock(minutes=9, seconds=50)
    assert 'data-variante' not in client.get('/drop/drop-1').text
    clock(seconds=11)
    page = client.get('/drop/drop-1').text
    assert 'data-variante' in page and 'data-abre' not in page and 'Máximo 2 unidades' in page
    assert 'A la venta</h2>' in client.get('/drops').text
    clock(hours=1)
    assert 'Este drop terminó' in client.get('/drop/drop-1').text and 'Anteriores</h2>' in client.get('/drops').text
    # Un drop terminado deja la apertura de la portada.
    assert '>Drop-1</h1>' not in client.get('/').text


def test_hidden_drops_stay_hidden(app, sql):
    drop(sql, timedelta(minutes=10), published=0)
    client = app.test_client()
    assert client.get('/drop/drop-1').status_code == 404 and 'Drop-1' not in client.get('/drops').text
    assert 'Drop-1' not in client.get('/prenda/silueta-de-lana').text and client.get('/coleccion/drop-1').status_code == 404


def test_lookbook(app, sql):
    client = app.test_client()
    assert 'href="/lookbook"' not in client.get('/').text and client.get('/lookbook').status_code == 200
    for slug, published in (('noche', 1), ('oculto', 0)):
        sql("INSERT INTO looks (id,slug,title,image,image_alt,published) VALUES (%s,%s,%s,'/uploads/x.png','<b>Abrigo</b>',%s)", (slug, slug, slug.title(), published))
    sql("INSERT INTO look_products (look_id,product_id,position) VALUES ('noche','p4',1), ('noche','p1',2), ('noche','p2',3)")
    sql("UPDATE products SET published = 0 WHERE id = 'p2'")
    page = client.get('/look/noche').text
    assert page.index('Abrigo esencial') < page.index('Silueta de lana') and 'Camisa estructura' not in page
    assert len(re.findall('data-comprar', page)) == 2 and '<b>Abrigo' not in page
    assert client.get('/look/oculto').status_code == 404 and 'Oculto' not in client.get('/lookbook').text
    assert '/look/noche' in client.get('/').text
    drop(sql, timedelta(minutes=10))
    page = client.get('/look/noche').text
    assert len(re.findall('data-comprar', page)) == 1 and 'Sale a la venta el' in page


def test_ten_units_per_order(app, guest, count, sql):
    count('p1', 'M', 50)
    count('p1', 'L', 50)
    guest.patch('/api/cart', json={**M, 'qty': 6})
    assert guest.post('/api/cart', json={**L, 'qty': 5}).status_code == 201
    warning = 'máximo 10 unidades y tu carrito tiene 11. Quita 1'
    assert warning in guest.get('/carrito').text and guest.get('/compra').status_code == 302
    refused = buy(guest)
    assert refused.status_code == 409 and warning in refused.json['error']
    assert sql('SELECT COUNT(*) AS n FROM orders')[0]['n'] == 0
    guest.patch('/api/cart', json={**L, 'qty': 4})
    assert guest.get('/compra').status_code == 200 and buy(guest).status_code == 201


def shopper(app, ip):
    client = app.test_client()
    client.environ_base = {**client.environ_base, 'REMOTE_ADDR': ip}
    assert client.post('/api/cart', json=M).status_code == 201
    return client


def test_unpaid_reservations_per_connection(app, count, clock, sql, monkeypatch):
    monkeypatch.setattr('urbana.inventario.RESERVAS_POR_CONEXION', 3)
    count('p1', 'M', 50)
    shoppers = [shopper(app, '10.0.0.1') for _ in range(8)]
    # A la vez: ninguna solicitud se cuela mientras otra se está contando.
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(buy, shoppers))
    assert sorted(a.status_code for a in answers) == [201] * 3 + [429] * 5
    done = [(client, a.json) for client, a in zip(shoppers, answers) if a.status_code == 201]
    waiting = [client for client, a in zip(shoppers, answers) if a.status_code == 429]
    assert buy(shopper(app, '10.0.0.2')).status_code == 201
    # Cambiar el propio pedido no gasta otro cupo; pagar libera el suyo.
    assert buy(done[0][0]).status_code == 201
    assert buy(waiting[0]).status_code == 429
    assert pay(*done[1]).status_code == 200
    assert buy(waiting[0]).status_code == 201 and buy(waiting[1]).status_code == 429
    clock(minutes=15)
    assert buy(waiting[1]).status_code == 201
    assert sql("SELECT COUNT(*) AS n FROM orders WHERE status <> 'PENDIENTE' AND reserved_ip IS NOT NULL")[0]['n'] == 0


def test_ipv6_counts_the_whole_network(app, count, monkeypatch):
    monkeypatch.setattr('urbana.inventario.RESERVAS_POR_CONEXION', 1)
    count('p1', 'M', 50)
    assert buy(shopper(app, '2001:db8:1:2::1')).status_code == 201
    assert buy(shopper(app, '2001:db8:1:2:ffff::9')).status_code == 429
    assert buy(shopper(app, '2001:db8:1:3::1')).status_code == 201
