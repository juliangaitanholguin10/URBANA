"""Portada, colecciones, filtros, búsqueda y ficha, tal como las recibe el navegador."""
import json
import re

import pytest

from urbana.inventario import orden_talla

SHIPPING = {'name': 'Ana', 'phone': '3000000000', 'address': 'Calle 1', 'city': 'Bogotá'}


@pytest.fixture
def shop(app, sql):
    """Abre páginas y devuelve los nombres de las prendas de la lista, en orden."""
    client = app.test_client()

    def names(path):
        response = client.get(path)
        assert response.status_code == 200, path
        return re.findall(r'<h3><a href="[^"]+">([^<]+)</a></h3>', response.text)
    names.get = client.get
    return names


def publish(sql, slug, *products):
    sql('UPDATE collections SET published = 1 WHERE slug = %s', (slug,))
    for position, product in enumerate(products):
        sql('INSERT INTO collection_products (collection_id, product_id, position) VALUES (%s, %s, %s)', (f'col-{slug}', product, position))


def add_pieces(sql, total):
    for n in range(total):
        sql("INSERT INTO products (id,slug,name,category,price,image,gallery,sizes) VALUES (%s,%s,%s,'Prendas',1000,'/uploads/x.png','[]','[]')", (f'n{n}', f'n{n}', f'Prenda {n}'))
        sql("INSERT INTO variants (id,product_id,size,stock) VALUES (%s,%s,'M',5)", (f'v{n}', f'n{n}'))


def test_home_with_and_without_collections(shop, sql):
    assert len(shop('/')) == 4 and '<h2>Colecciones</h2>' not in shop.get('/').text
    publish(sql, 'baggy', 'p3', 'p1')
    publish(sql, 'street')
    page = shop.get('/').text
    # Una colección sin prendas no se anuncia y la portada usa la foto de la primera.
    assert '>Baggy</h1>' in page and '/coleccion/street' not in page
    sql('DELETE FROM products')
    assert 'Pronto habrá prendas aquí' in shop.get('/').text


def test_collection_keeps_the_owner_order(shop, sql):
    publish(sql, 'baggy', 'p3', 'p1', 'p2')
    assert shop('/coleccion/baggy') == ['Bolso forma', 'Silueta de lana', 'Camisa estructura']
    assert shop('/coleccion/baggy?orden=menor') == ['Camisa estructura', 'Bolso forma', 'Silueta de lana']
    assert shop.get('/coleccion/luxe').status_code == 404 and shop.get('/coleccion/nada').status_code == 404
    publish(sql, 'street')
    assert 'Pronto habrá prendas aquí' in shop.get('/coleccion/street').text


def test_size_filter_only_shows_what_can_be_bought(shop, customer, sql, count, clock):
    sql("UPDATE variants SET stock = 0 WHERE size = 'XL'")
    count('p1', 'XL', 1)
    count('p2', 'XL', None)
    assert shop('/prendas?talla=XL') == ['Silueta de lana']
    customer.post('/api/cart', json={'productId': 'p1', 'size': 'XL'})
    customer.post('/api/orders', json=SHIPPING)
    assert shop('/prendas?talla=XL') == [] and 'Quitar filtros' in shop.get('/prendas?talla=XL').text
    clock(minutes=16)
    assert shop('/prendas?talla=XL') == ['Silueta de lana']
    sql("INSERT INTO collections (id,slug,name,opens_at) VALUES ('d','d','D',UTC_TIMESTAMP() + INTERVAL 5 DAY)")
    sql("INSERT INTO collection_products (collection_id,product_id) VALUES ('d','p1')")
    assert shop('/prendas?talla=XL') == [] and 'Silueta de lana' not in shop('/prendas?disponible=1')


def test_filters_combine_and_survive_odd_values(shop):
    assert shop('/prendas?categoria=Accesorios') == ['Bolso forma']
    assert shop('/prendas?categoria=Prendas&orden=mayor') == ['Abrigo esencial', 'Silueta de lana', 'Camisa estructura']
    for odd in ('pagina=0', 'pagina=-3', 'pagina=x', 'pagina=999', 'orden=;drop', 'talla=&categoria=&orden='):
        assert len(shop(f'/prendas?{odd}')) == 4, odd
    page = shop.get("/prendas?talla=%22%3E%3Cscript%3Ealert(1)</script>").text
    assert '<script>alert' not in page


def test_pages_of_twenty_four(shop, sql):
    add_pieces(sql, 26)
    first, second = shop('/prendas?categoria=Prendas'), shop('/prendas?categoria=Prendas&pagina=2')
    assert (len(first), len(second)) == (24, 5) and not set(first) & set(second)
    page = shop.get('/prendas?categoria=Prendas').text
    assert 'href="/prendas?categoria=Prendas&amp;pagina=2"' in page and 'Página 1 de 2' in page


def test_queries_do_not_grow_with_the_catalog(shop, sql, monkeypatch):
    from urbana import db
    real, calls = db.run, []
    monkeypatch.setattr(db, 'run', lambda *args: calls.append(args[0]) or real(*args))
    shop('/prendas')
    few = len(calls)
    add_pieces(sql, 20)
    calls.clear()
    assert len(shop('/prendas')) == 24 and len(calls) == few <= 10


def test_search(shop, sql):
    publish(sql, 'street', 'p4')
    sql("UPDATE products SET name = 'Camión 100%% Ñandú' WHERE id = 'p2'")
    assert shop('/buscar?q=camion') == shop('/buscar?q=ÑANDU') == shop('/buscar?q=100%25') == ['Camión 100% Ñandú']
    assert shop('/buscar?q=street') == ['Abrigo esencial'] and shop('/buscar?q=abrigo+street') == ['Abrigo esencial']
    assert shop('/buscar?q=%25') == ['Camión 100% Ñandú'] and shop('/buscar?q=_') == [] and shop('/buscar?q=%5C') == []
    assert 'Prueba con otra palabra' in shop.get('/buscar?q=zapato').text
    assert 'name="q"' in shop.get('/buscar').text
    page = shop.get('/buscar?q=%3Cscript%3Ex').text
    assert '<script>x' not in page and 'noindex' in page


def test_piece_page(shop, count):
    count('p1', 'S', 0)
    count('p1', 'M', 1)
    count('p1', 'L', None)
    count('p1', 'XL', 9)
    page = shop.get('/prenda/silueta-de-lana').text
    states = [re.sub(r'\s+', ' ', s).strip() for s in re.findall(r'talla-estado">([^<]+)<', page)]
    assert states == ['Agotada', 'Queda 1', 'Próximamente', 'Disponible']
    assert len(re.findall(r'type="radio"[^>]*disabled', page)) == 2 and 'checked' not in page
    assert 'og:image' in page and '$329.000' in page and 'Reseñas</h2>' not in page and 'PSE' not in page
    for size in 'S M L XL'.split():
        count('p1', size, 0)
    assert re.search(r'<button class="boton ancho" disabled>Agotada', shop.get('/prenda/silueta-de-lana').text)
    assert shop.get('/prenda/nada').status_code == 404


def test_piece_waiting_for_its_drop(shop, sql):
    sql("INSERT INTO collections (id,slug,name,opens_at) VALUES ('d','d','D','2099-01-11 00:00:00')")
    sql("INSERT INTO collection_products (collection_id,product_id) VALUES ('d','p1')")
    page = shop.get('/prenda/silueta-de-lana').text
    assert 'Sale a la venta el 10/01/2099 a las 19:00' in page and 'data-abre="2099-01-11T00:00:00Z"' in page
    assert re.search(r'<button class="boton ancho" disabled>Próximamente', page) and 'Agotada' not in page


def test_retired_piece_offers_its_collection(shop, sql):
    publish(sql, 'baggy', 'p1', 'p2')
    sql("UPDATE products SET published = 0 WHERE id = 'p1'")
    response = shop.get('/prenda/silueta-de-lana')
    assert response.status_code == 404 and 'ya no está publicada' in response.text and 'Camisa estructura' in response.text
    assert 'Silueta de lana' not in response.text
    for path in ('/', '/prendas', '/coleccion/baggy', '/buscar?q=silueta'):
        assert 'Silueta de lana' not in shop(path)


def test_written_text_is_never_code(shop, customer, sql):
    bad = '<img src=x onerror=alert(1)>'
    sql("UPDATE products SET name = %s, description = %s, care = %s WHERE id = 'p1'", (bad, bad, bad))
    customer.post('/api/products/p1/reviews', json={'rating': 5, 'text': bad, 'name': bad})
    for path in ('/', '/prendas', '/prenda/silueta-de-lana', '/buscar?q=img'):
        text = shop.get(path).text
        assert '<img src=x' not in text and '&lt;img src=x' in text, path


def test_adding_by_variant(customer, sql):
    size = sql("SELECT id FROM variants WHERE product_id = 'p1' AND size = 'M'")[0]['id']
    assert customer.post('/api/cart', json={'variantId': size}).json['count'] == 1
    assert customer.post('/api/cart', json={'variantId': 'nada'}).status_code == 404
    page = customer.get('/prendas')
    assert 'Carrito, 1 unidad"' in page.text and page.headers['Cache-Control'] == 'private, no-cache'


@pytest.mark.parametrize('target,safe', [('/prendas?talla=M', '/prendas?talla=M'), ('https://otra.test', '/'), ('//otra.test', '/'),
                                         ('/\\otra.test', '/'), ('/\t/otra.test', '/'), ('javascript:alert(1)', '/'), ('', '/')])
def test_login_returns_only_to_this_store(app, customer, target, safe):
    assert customer.get('/entrar', query_string={'volver': target}).location == safe
    assert f'data-listo="{safe}"' in app.test_client().get('/entrar', query_string={'volver': target}).text


def test_account_links(app, customer):
    assert app.test_client().get('/cuenta').location == '/entrar?volver=/cuenta'
    page = customer.get('/cuenta').text
    assert 'ana@correo.test' in page and 'Abrir panel' not in page


def test_size_order():
    assert sorted(['XL', '10', 'Única', 'S', '9,5', 'xs', 'M', '32'], key=orden_talla) == ['xs', 'S', 'M', 'XL', '9,5', '10', '32', 'Única']
