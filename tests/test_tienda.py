import re
import sqlite3

import pytest

from conftest import OWNER
from urbana import create_app
from urbana.db import connect
from urbana.security import hash_password


def test_accounts(app):
    client = app.test_client()
    data = {'name': 'Ana', 'email': 'Ana@Correo.test', 'password': 'clave-segura'}
    assert client.get('/cuenta').status_code == 302
    created = client.post('/api/auth/register', json=data).json['user']
    assert (created['email'], created['role']) == ('ana@correo.test', 'customer') and 'ana@correo.test' in client.get('/cuenta').text
    assert client.post('/api/auth/register', json=data).status_code == 409
    client.post('/api/auth/logout')
    assert client.get('/cuenta').status_code == 302
    assert client.post('/api/auth/login', json={**data, 'password': 'otra-clave'}).status_code == 401
    assert client.post('/api/auth/login', json=data).status_code == 200


def test_reviews(app, customer):
    assert app.test_client().post('/api/products/p1/reviews', json={'rating': 5, 'text': 'x'}).status_code == 401
    assert customer.post('/api/products/p1/reviews', json={'rating': '5', 'text': 'Muy buena'}).status_code == 201
    assert customer.post('/api/products/p1/reviews', json={'rating': 9, 'text': 'x'}).status_code == 400
    # Escribir otra vez cambia la reseña anterior.
    customer.post('/api/products/p1/reviews', json={'rating': 4, 'text': 'Buena'})
    page = app.test_client().get('/prenda/silueta-de-lana').text
    assert '4,0 de 5, 1 reseña' in page and '<p>Buena</p>' in page and 'Muy buena' not in page


def test_owner_profile(owner, app):
    change = {'email': 'nuevo@urbana.test', 'currentPassword': 'mala', 'password': 'nueva-clave'}
    assert owner.patch('/api/owner/profile', json=change).status_code == 401
    assert owner.patch('/api/owner/profile', json={**change, 'currentPassword': OWNER['password']}).status_code == 200
    login = {'email': 'nuevo@urbana.test', 'password': 'nueva-clave'}
    assert app.test_client().post('/api/auth/login', json=login).status_code == 200


def test_private_files_are_not_served(app):
    client = app.test_client()
    assert client.get('/').status_code == 200
    for path in ('/index.html', '/.env', '/app.py', '/urbana.sqlite', '/../.env', '/%2e%2e/.env', '/uploads/../.env', '/migrations/001_tienda.sql'):
        assert client.get(path).status_code == 404, path


def test_restart_keeps_data(app, settings, sql):
    sql("DELETE FROM products WHERE id = 'p1'")
    create_app(settings)
    assert sql('SELECT COUNT(*) AS n FROM products')[0]['n'] == 3
    assert sql('SELECT COUNT(*) AS n FROM users')[0]['n'] == 1
    assert sql('SELECT COUNT(*) AS n FROM variants')[0]['n'] == 12


def test_whatsapp_link(settings, empty_db):
    client = create_app({**settings, 'WHATSAPP_NUMBER': '570000000000', 'WHATSAPP_MESSAGE': 'Hola & más'}).test_client()
    assert 'href="https://wa.me/570000000000?text=Hola%20%26%20m%C3%A1s"' in client.get('/').text


def test_cart_quantities_and_totals(customer, count):
    count('p1', 'M', 5)
    count('p1', 'L', 3)
    item = {'productId': 'p1', 'size': 'M'}
    customer.post('/api/cart', json=item)
    customer.post('/api/cart', json={**item, 'size': 'L', 'qty': 2})
    cart = customer.patch('/api/cart', json={**item, 'qty': 4}).json
    assert cart['count'] == 6 and cart['total'] == 6 * 329000
    assert {i['size']: i['subtotal'] for i in cart['items']} == {'M': 4 * 329000, 'L': 2 * 329000}
    # Cada talla tiene sus propias unidades.
    assert customer.patch('/api/cart', json={**item, 'qty': 5}).status_code == 200
    assert customer.patch('/api/cart', json={**item, 'qty': 6}).status_code == 409
    assert customer.post('/api/cart', json=item).status_code == 409
    for bad in ({'size': 'XXL'}, {'qty': 0}, {'qty': 1.5}, {'qty': 'x'}):
        assert customer.post('/api/cart', json={**item, **bad}).status_code == 400
    count('p1', 'M', 3)
    line = customer.get('/api/cart').json['items'][0]
    assert not line['available'] and 'quedan 3' in line['message']
    assert customer.patch('/api/cart', json={**item, 'qty': 4}).status_code == 200
    assert customer.delete('/api/cart', json=item).json['count'] == 2


def test_import_from_sqlite(tmp_path, empty_db, settings):
    from scripts.importar_sqlite import import_sqlite
    path = tmp_path / 'urbana.sqlite'
    old = sqlite3.connect(path)
    salt, digest = hash_password('clave-antigua')
    old.executescript('''
      CREATE TABLE users (id TEXT, name TEXT, email TEXT, salt TEXT, password_hash TEXT, role TEXT);
      CREATE TABLE products (id TEXT, name TEXT, category TEXT, price INTEGER, image TEXT, gallery TEXT, sizes TEXT, stock INTEGER,
        description TEXT, shipping TEXT, payment TEXT, badge TEXT, created_at TEXT);
      CREATE TABLE reviews (id TEXT, product_id TEXT, user_id TEXT, name TEXT, rating INTEGER, text TEXT, created_at TEXT);
      INSERT INTO products VALUES ('x1','Gorra','Accesorios',50000,'/uploads/a.png','[]','["Única"]',7,'','','','NUEVO','2026-12-16 10:00:00');
      INSERT INTO reviews VALUES ('r1','x1','u1','Dueño',5,'Excelente','2026-12-16 11:00:00');''')
    old.execute('INSERT INTO users VALUES (?,?,?,?,?,?)', ('u1', 'Dueño', 'Viejo@urbana.test', salt, digest, 'organizer'))
    old.commit()
    connection = connect(empty_db)
    assert import_sqlite(path, connection) == {'users': 1, 'products': 1, 'reviews': 1}
    with pytest.raises(SystemExit):
        import_sqlite(path, connection)
    connection.close()
    client = create_app(settings).test_client()
    assert client.post('/api/auth/login', json={'email': 'viejo@urbana.test', 'password': 'clave-antigua'}).status_code == 200
    # La talla única conserva su conteo.
    page = client.get('/prenda/gorra').text
    assert 'Disponible' in page and 'Excelente' in page and '7' == re.search(r'name="stock-[^"]+"[^>]*value="(\d+)"', client.get('/panel/unidades').text)[1]
