import base64
import sqlite3

import pytest

from conftest import OWNER
from urbana import create_app
from urbana.db import connect
from urbana.security import hash_password


def test_accounts(app):
    client = app.test_client()
    assert client.get('/api/session').json == {'user': None}
    data = {'name': 'Ana', 'email': 'Ana@Correo.test', 'password': 'clave-segura'}
    assert client.post('/api/auth/register', json=data).json['user']['email'] == 'ana@correo.test'
    assert client.get('/api/session').json['user']['role'] == 'customer'
    assert client.post('/api/auth/register', json=data).status_code == 409
    client.post('/api/auth/logout')
    assert client.get('/api/session').json['user'] is None
    assert client.post('/api/auth/login', json={**data, 'password': 'otra-clave'}).status_code == 401
    assert client.post('/api/auth/login', json=data).status_code == 200


def test_owner_manages_inventory(owner, customer):
    product = {'name': 'Jean baggy', 'price': 150000, 'stock': 3, 'image': 'https://ejemplo.com/a.jpg', 'sizes': ['30', '32'], 'gallery': ['javascript:x']}
    assert customer.post('/api/products', json=product).status_code == 403
    created = owner.post('/api/products', json=product)
    assert created.status_code == 201 and created.json['gallery'] == [] and created.json['sizes'] == ['30', '32']
    assert owner.get('/api/products').json[0]['id'] == created.json['id']
    path = f"/api/products/{created.json['id']}"
    assert owner.patch(path, json={'stock': 8}).json['stock'] == 8
    assert owner.patch(path, json={'stock': -1}).status_code == 400
    assert owner.patch('/api/products/nada', json={'stock': 1}).status_code == 404
    assert owner.delete(path).status_code == 200
    assert len(owner.get('/api/products').json) == 4


def test_uploads(owner, customer):
    data = {'dataUrl': 'data:image/png;base64,' + base64.b64encode(b'imagen').decode()}
    assert customer.post('/api/uploads', json=data).status_code == 403
    url = owner.post('/api/uploads', json=data).json['url']
    assert customer.get(url).data == b'imagen'
    assert owner.post('/api/uploads', json={'dataUrl': 'data:text/html;base64,AAAA'}).status_code == 400


def test_reviews(app, customer):
    assert app.test_client().post('/api/products/p1/reviews', json={'rating': 5, 'text': 'x'}).status_code == 401
    assert customer.post('/api/products/p1/reviews', json={'rating': '5', 'text': 'Muy buena'}).status_code == 201
    assert customer.post('/api/products/p1/reviews', json={'rating': 9, 'text': 'x'}).status_code == 400
    updated = customer.post('/api/products/p1/reviews', json={'rating': 4, 'text': 'Buena'}).json
    assert [(r['rating'], r['text']) for r in updated] == [(4, 'Buena')]


def test_owner_profile(owner, app):
    change = {'email': 'nuevo@urbana.test', 'currentPassword': 'mala', 'password': 'nueva-clave'}
    assert owner.patch('/api/owner/profile', json=change).status_code == 401
    assert owner.patch('/api/owner/profile', json={**change, 'currentPassword': OWNER['password']}).status_code == 200
    login = {'email': 'nuevo@urbana.test', 'password': 'nueva-clave'}
    assert app.test_client().post('/api/auth/login', json=login).status_code == 200


def test_private_files_are_not_served(app):
    client = app.test_client()
    assert client.get('/').status_code == 200
    for path in ('/.env', '/app.py', '/urbana.sqlite', '/../.env', '/%2e%2e/.env', '/uploads/../.env', '/migrations/001_tienda.sql'):
        assert client.get(path).status_code == 404, path


def test_restart_keeps_data(app, settings, sql):
    sql("DELETE FROM products WHERE id = 'p1'")
    create_app(settings)
    assert sql('SELECT COUNT(*) AS n FROM products')[0]['n'] == 3
    assert sql('SELECT COUNT(*) AS n FROM users')[0]['n'] == 1


def test_mixed_wompi_keys_are_refused(settings, empty_db):
    with pytest.raises(RuntimeError):
        create_app({**settings, 'WOMPI_ENV': 'production'})


def test_whatsapp_link(settings, empty_db):
    client = create_app({**settings, 'WHATSAPP_NUMBER': '570000000000', 'WHATSAPP_MESSAGE': 'Hola & más'}).test_client()
    assert client.get('/api/config').json['whatsapp'] == 'https://wa.me/570000000000?text=Hola%20%26%20m%C3%A1s'


def test_cart_needs_login(app):
    client = app.test_client()
    assert client.post('/api/cart', json={'productId': 'p1', 'size': 'M'}).status_code == 401
    assert client.get('/api/cart').status_code == 401


def test_cart_quantities_and_totals(customer, sql):
    item = {'productId': 'p1', 'size': 'M'}
    customer.post('/api/cart', json=item)
    customer.post('/api/cart', json={**item, 'size': 'L', 'qty': 2})
    cart = customer.patch('/api/cart', json={**item, 'qty': 4}).json
    assert cart['count'] == 6 and cart['total'] == 6 * 329000
    assert {i['size']: i['subtotal'] for i in cart['items']} == {'M': 4 * 329000, 'L': 2 * 329000}
    # El inventario se comparte entre tallas: 8 + 2 cabe, 9 + 2 no.
    assert customer.patch('/api/cart', json={**item, 'qty': 8}).status_code == 200
    assert customer.patch('/api/cart', json={**item, 'qty': 9}).status_code == 409
    assert customer.post('/api/cart', json=item).status_code == 409
    for bad in ({'size': 'XXL'}, {'qty': 0}, {'qty': 1.5}, {'qty': 'x'}):
        assert customer.post('/api/cart', json={**item, **bad}).status_code == 400
    sql("UPDATE products SET stock = 3 WHERE id = 'p1'")
    assert not customer.get('/api/cart').json['items'][0]['available']
    assert customer.patch('/api/cart', json={**item, 'qty': 7}).status_code == 200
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
    assert [p['stock'] for p in client.get('/api/products').json] == [7]
    assert client.get('/api/products/x1/reviews').json[0]['date'] == '2026-12-16 11:00:00'
