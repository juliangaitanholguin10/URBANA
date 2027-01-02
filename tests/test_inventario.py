"""Tallas, reservas, drops y paso de los datos anteriores."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from urbana import create_app
from urbana.db import MIGRATIONS, connect, migrate
from urbana.inventario import ahora
from urbana.seed import backfill

SHIPPING = {'name': 'Ana Ruiz', 'phone': '3000000000', 'address': 'Calle 1 # 2-3', 'city': 'Bogotá'}
ITEM = {'productId': 'p1', 'size': 'M'}


@pytest.fixture
def buyer(app):
    def create(name, item=ITEM):
        client = app.test_client()
        client.post('/api/auth/register', json={'name': name, 'email': f'{name}@correo.test', 'password': 'clave-segura'})
        assert client.post('/api/cart', json=item).status_code == 201
        return client
    return create


def buy(client, **extra):
    return client.post('/api/orders', json={**SHIPPING, **extra})


def pay(client, order, result='APPROVED'):
    return client.post(f"/api/orders/{order['reference']}/simulated-payment", json={'result': result})


def stock(sql, product_id='p1', size='M'):
    return sql('SELECT stock FROM variants WHERE product_id = %s AND size = %s', (product_id, size))[0]['stock']


def test_last_unit_goes_to_the_first_order(buyer, count, sql):
    count('p1', 'M', 1)
    ana, leo = buyer('ana'), buyer('leo')
    order = buy(ana).json
    assert buy(leo).status_code == 409
    # Para Ana su unidad sigue disponible; para los demás ya no.
    assert ana.get('/api/cart').json['items'][0]['available']
    assert not leo.get('/api/cart').json['items'][0]['available']
    assert pay(ana, order).json['status'] == 'PAGADO' and stock(sql) == 0


def test_twenty_buyers_and_one_unit(buyer, count, sql):
    count('p1', 'M', 1)
    clients = [buyer(f'c{n}') for n in range(20)]
    with ThreadPoolExecutor(20) as pool:
        codes = sorted(pool.map(lambda client: buy(client).status_code, clients))
    assert codes == [201] + [409] * 19
    assert sql("SELECT COUNT(*) AS n FROM orders WHERE inventory = 'RESERVADO'")[0]['n'] == 1


def test_crossed_carts_do_not_block_each_other(app, buyer, count, sql):
    """Dos carritos con las mismas prendas en orden contrario, comprados y pagados a la vez."""
    other = {'productId': 'p2', 'size': 'S'}
    count('p1', 'M', 50)
    count('p2', 'S', 50)
    clients = [buyer(f'c{n}', ITEM if n % 2 else other) for n in range(10)]
    for n, client in enumerate(clients):
        client.post('/api/cart', json=other if n % 2 else ITEM)
    with ThreadPoolExecutor(10) as pool:
        assert list(pool.map(lambda c: pay(c, buy(c).json).json['status'], clients)) == ['PAGADO'] * 10
    assert (stock(sql), stock(sql, 'p2', 'S')) == (40, 40)


def test_reservation_expires_at_fifteen_minutes(buyer, count, clock):
    count('p1', 'M', 1)
    ana, leo = buyer('ana'), buyer('leo')
    late = buy(ana).json
    clock(minutes=14, seconds=50)
    assert buy(leo).status_code == 409
    clock(seconds=10)
    taken = buy(leo).json
    # Ana paga tarde y Leo ya tiene la unidad apartada: no se le cobra.
    assert pay(ana, late).status_code == 409
    assert pay(leo, taken).json['status'] == 'PAGADO'
    assert pay(ana, late).status_code == 409


def test_late_payment_works_while_units_remain(buyer, count, clock, sql):
    count('p1', 'M', 1)
    ana = buyer('ana')
    order = buy(ana).json
    clock(hours=3)
    assert pay(ana, order).json['status'] == 'PAGADO' and stock(sql) == 0


def test_replaced_order_cannot_be_paid(buyer, count, sql):
    count('p1', 'M', 1)
    ana = buyer('ana')
    old, new = buy(ana).json, buy(ana).json
    response = pay(ana, old)
    assert response.status_code == 409 and 'reemplazado' in response.json['error']
    assert pay(ana, new).json['status'] == 'PAGADO' and stock(sql) == 0


def test_refused_payment_releases_the_unit(buyer, count):
    count('p1', 'M', 1)
    ana, leo = buyer('ana'), buyer('leo')
    assert pay(ana, buy(ana).json, 'DECLINED').json['status'] == 'RECHAZADO'
    assert buy(leo).status_code == 201


def test_failed_order_keeps_the_previous_one(buyer, count, sql):
    count('p1', 'M', 2)
    ana = buyer('ana')
    order = buy(ana).json
    ana.post('/api/cart', json=ITEM)
    count('p1', 'M', 1)
    assert buy(ana).status_code == 409
    assert pay(ana, order).json['status'] == 'PAGADO'


def test_same_request_key_creates_one_order(buyer, count, sql):
    count('p1', 'M', 5)
    ana, leo, key = buyer('ana'), buyer('leo'), 'k' * 20
    with ThreadPoolExecutor(5) as pool:
        responses = list(pool.map(lambda _: buy(app_copy(ana), requestKey=key), range(5)))
    assert sorted(r.status_code for r in responses) == [200, 200, 200, 200, 201]
    assert len({r.json['reference'] for r in responses}) == 1
    # La misma clave en manos de otra persona crea su propio pedido.
    assert buy(leo, requestKey=key).json['reference'] != responses[0].json['reference']
    assert buy(leo, requestKey='corta').status_code == 400
    assert buy(leo, requestKey=123).status_code == 400


def app_copy(client):
    """Otra pestaña del mismo navegador."""
    copy = client.application.test_client()
    copy.set_cookie('urbana_session', client.get_cookie('urbana_session').value)
    return copy


def drop(sql, opens, closes=None):
    now = ahora()
    sql("INSERT INTO collections (id,slug,name,published,opens_at,closes_at) VALUES ('d1','drop-1','Drop 1',0,%s,%s)",
        (now + opens, closes and now + closes))
    sql("INSERT INTO collection_products (collection_id,product_id) VALUES ('d1','p1')")


def test_drop_opens_on_time(app, customer, count, clock, sql):
    count('p1', 'M', 9)
    drop(sql, timedelta(minutes=10))
    refused = customer.post('/api/cart', json=ITEM)
    assert refused.status_code == 409 and 'sale a la venta el' in refused.json['error']
    clock(minutes=9, seconds=50)
    assert customer.post('/api/cart', json=ITEM).status_code == 409
    clock(seconds=11)
    assert customer.post('/api/cart', json=ITEM).status_code == 201


def test_drop_limit_counts_every_size(customer, count, clock, sql):
    count('p1', 'M', 9)
    count('p1', 'L', 9)
    drop(sql, timedelta(minutes=-1), timedelta(hours=1))
    customer.post('/api/cart', json=ITEM)
    assert customer.post('/api/cart', json={**ITEM, 'size': 'L'}).status_code == 201
    assert customer.post('/api/cart', json=ITEM).status_code == 409
    # Al cerrar el drop, lo que sobra se vende sin ese límite.
    clock(hours=2)
    assert customer.post('/api/cart', json=ITEM).status_code == 201


def test_limit_is_checked_again_when_ordering(customer, count, sql):
    count('p1', 'M', 9)
    customer.post('/api/cart', json={**ITEM, 'qty': 3})
    drop(sql, timedelta(minutes=-1))
    assert buy(customer).status_code == 409


def test_uncounted_and_hidden_pieces_are_not_sold(customer, count, sql):
    count('p1', 'M', None)
    refused = customer.post('/api/cart', json=ITEM)
    assert refused.status_code == 409 and 'todavía no' in refused.json['error']
    sql("UPDATE products SET published = 0 WHERE id = 'p2'")
    assert customer.post('/api/cart', json={'productId': 'p2', 'size': 'S'}).status_code == 404
    assert 'Camisa estructura' not in customer.get('/prendas').text


def test_returning_an_uncounted_size_invents_nothing(buyer, count, sql):
    count('p1', 'M', 3)
    ana = buyer('ana')
    order = buy(ana).json
    pay(ana, order)
    count('p1', 'M', None)
    assert pay(ana, order, 'VOIDED').json['status'] == 'ANULADO'
    assert stock(sql) is None


@pytest.fixture
def old_store(empty_db, settings, monkeypatch, tmp_path):
    """Una tienda con las dos primeras migraciones y datos reales de esa versión."""
    folder = tmp_path / 'migraciones'
    folder.mkdir()
    for path in sorted(MIGRATIONS.glob('00[12]*.sql')):
        (folder / path.name).write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
    connection = connect(empty_db)
    with monkeypatch.context() as patch:
        patch.setattr('urbana.db.MIGRATIONS', folder)
        migrate(connection)

    def query(statement, params=()):
        with connection.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.fetchall()
    query("INSERT INTO users VALUES ('u1','Ana','ana@correo.test','s',REPEAT('0',64),'customer')")
    for pid, name, sizes, units in (('a', 'Camión Ñandú', ['S', 'M'], 9), ('b', 'Camion nandu', ['Única'], 4), ('c', '¿?', [], 2)):
        query("INSERT INTO products (id,name,category,price,image,gallery,sizes,stock) VALUES (%s,%s,'Prendas',1000,'x','[]',%s,%s)",
              (pid, name, json.dumps(sizes), units))
    query("INSERT INTO cart_items (user_id,product_id,size,qty) VALUES ('u1','a','M',2), ('u1','b','Única',1), ('u1','a','XXL',1)")
    query("INSERT INTO orders (id,reference,user_id,amount_in_cents,ship_name,ship_phone,ship_address,ship_city) VALUES (1,'R1','u1',100000,'Ana','3','c','b')")
    query("INSERT INTO order_items (order_id,product_id,name,image,size,unit_price,qty) VALUES (1,'b','B','x','Única',1000,1)")
    yield query
    connection.close()


def test_old_store_moves_to_sizes(old_store, settings, empty_db):
    app = create_app(settings)
    snapshot = lambda: [old_store(f'SELECT * FROM {table} ORDER BY 1, 2') for table in ('products', 'variants', 'carts', 'cart_lines', 'orders', 'order_items')]
    first = snapshot()
    assert {p['id']: p['slug'] for p in first[0]} == {'a': 'camion-nandu', 'b': 'camion-nandu-2', 'c': 'prenda'}
    assert {(v['product_id'], v['size']): v['stock'] for v in first[1]} == {('a', 'S'): None, ('a', 'M'): None, ('b', 'Única'): 4, ('c', 'Única'): 2}
    assert sorted(line['qty'] for line in first[3]) == [1, 2]
    assert first[4][0]['email'] == 'ana@correo.test' and first[5][0]['variant_id']
    # Repetirlo no duplica tallas ni devuelve al carrito lo que el cliente ya quitó.
    old_store('DELETE FROM cart_lines')
    connection = connect(empty_db)
    backfill(connection)
    connection.close()
    create_app(settings)
    second = snapshot()
    assert second[:3] == first[:3] and second[3] == () and second[4:] == first[4:]
    # El pedido que quedó por pagar antes del cambio todavía se puede pagar.
    from urbana.orders import apply_payment
    with app.app_context():
        apply_payment(1, {'id': 'SIM-R1', 'status': 'APPROVED', 'method': 'SIMULADO', 'amount': 100000, 'currency': 'COP'})
    assert old_store("SELECT stock FROM variants WHERE product_id = 'b'")[0]['stock'] == 3


def test_migration_cut_before_being_recorded(app, settings, sql):
    sql("DELETE FROM schema_migrations WHERE name >= '003'")
    create_app(settings)
    assert sql('SELECT COUNT(*) AS n FROM schema_migrations')[0]['n'] == len(list(MIGRATIONS.glob('*.sql')))
    assert sql('SELECT COUNT(*) AS n FROM collections')[0]['n'] == 5


def test_deadlock_is_retried(app):
    from pymysql.err import OperationalError
    from urbana.db import retry_deadlock
    calls = []

    @retry_deadlock
    def work(failures, code=1213):
        calls.append(1)
        if len(calls) <= failures:
            raise OperationalError(code, 'x')
        return 'listo'
    assert work(2) == 'listo' and len(calls) == 3
    calls.clear()
    with pytest.raises(OperationalError):
        work(3)
    calls.clear()
    with pytest.raises(OperationalError):
        work(1, 1205)
    assert len(calls) == 1
