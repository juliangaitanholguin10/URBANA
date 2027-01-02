"""Panel del dueño y fotos, siempre a través de sus formularios."""
import io
import json

import pytest
from PIL import Image

from conftest import photo

PIECE = {'name': 'Camisa Ñandú', 'price': '120000', 'category': 'Prendas', 'published': '1'}


def file(content, name='foto.jpg'):
    return io.BytesIO(content), name


def post(client, path, data):
    return client.post(path, data=data, content_type='multipart/form-data')


def new_piece(owner, sql, **extra):
    response = post(owner, '/panel/prendas/nueva', {**PIECE, 'fotos': file(photo()), **extra})
    assert response.status_code == 303, response.text
    return sql('SELECT * FROM products WHERE id = %s', (response.location.split('/')[-1].split('?')[0],))[0]


def sizes(sql, product_id):
    return [(v['size'], v['stock']) for v in sql('SELECT size, stock FROM variants WHERE product_id = %s ORDER BY position', (product_id,))]


def test_only_the_owner_enters(app, customer):
    paths = ['/panel', '/panel/unidades', '/panel/prendas/nueva', '/panel/prendas/p1', '/panel/colecciones', '/panel/looks', '/panel/medidas', '/panel/envio', '/panel/pedidos']
    for path in paths:
        assert app.test_client().get(path).location == f'/entrar?volver={path}'
        assert customer.get(path).status_code == 403
    assert customer.post('/panel/prendas/p1/eliminar').status_code == 403
    assert app.test_client().post('/panel/prendas/p1/eliminar').status_code == 302


def test_every_page_opens(owner):
    for path in ('', '/unidades', '/prendas/nueva', '/prendas/p1', '/colecciones', '/colecciones/nueva', '/colecciones/col-baggy',
                 '/looks', '/looks/nuevo', '/medidas', '/medidas/nueva', '/envio', '/pedidos'):
        assert owner.get(f'/panel{path}').status_code == 200, path
    for path in ('/prendas/nada', '/colecciones/nada', '/looks/nada', '/medidas/nada', '/nada'):
        assert owner.get(f'/panel{path}').status_code == 404, path


def test_a_whole_collection_is_published_from_the_panel(app, owner, sql):
    piece = new_piece(owner, sql, tallas_nuevas='XL, S, 10, M, S')
    assert piece['slug'] == 'camisa-nandu' and sizes(sql, piece['id']) == [('S', None), ('M', None), ('XL', None), ('10', None)]
    ids = {v['size']: v['id'] for v in sql('SELECT id, size FROM variants WHERE product_id = %s', (piece['id'],))}
    counted = owner.post('/panel/unidades', data={'talla': [ids['M'], ids['S']], f"stock-{ids['M']}": '5', f"antes-{ids['M']}": '',
                                                  f"stock-{ids['S']}": '', f"antes-{ids['S']}": ''})
    assert counted.status_code == 303 and dict(sizes(sql, piece['id'])) == {'S': None, 'M': 5, 'XL': None, '10': None}
    data = {'name': 'Verano', 'description': 'Lino', 'position': '1', 'tipo': 'coleccion', 'published': '1',
            'prenda': ['p1', piece['id']], 'orden-p1': '2', f"orden-{piece['id']}": '1'}
    assert post(owner, '/panel/colecciones/nueva', data).status_code == 303
    page = app.test_client().get('/coleccion/verano').text
    assert page.index('Camisa Ñandú') < page.index('Silueta de lana') and 'Lino' in page


def test_editing_a_piece(owner, sql):
    piece = new_piece(owner, sql, tallas_nuevas='S,M')
    path = f"/panel/prendas/{piece['id']}"
    first = piece['image']
    s, m = [v['id'] for v in sql('SELECT id FROM variants WHERE product_id = %s ORDER BY position', (piece['id'],))]
    edit = {**PIECE, 'name': 'Otro nombre', 'care': 'Agua fría', f'stock-{m}': '4', f'antes-{m}': '', f'quitar-{s}': '1',
            'fotos': file(photo()), 'coleccion': ['col-luxe']}
    assert post(owner, path, edit).status_code == 303
    row = sql('SELECT * FROM products WHERE id = %s', (piece['id'],))[0]
    # El enlace compartido sigue sirviendo aunque cambie el nombre.
    assert (row['name'], row['slug'], row['care']) == ('Otro nombre', 'camisa-nandu', 'Agua fría')
    assert sizes(sql, piece['id']) == [('M', 4)] and len(json.loads(row['gallery'])) == 1
    second = json.loads(row['gallery'])[0]
    assert post(owner, path, {**PIECE, 'foto-orden-0': '2', 'foto-orden-1': '1'}).status_code == 303
    row = sql('SELECT image, gallery FROM products WHERE id = %s', (piece['id'],))[0]
    assert row['image'] == second and json.loads(row['gallery']) == [first]
    assert sql('SELECT COUNT(*) AS n FROM collection_products WHERE product_id = %s', (piece['id'],))[0]['n'] == 0


def test_invalid_piece_saves_nothing(app, owner, sql):
    before = sql('SELECT COUNT(*) AS n FROM products')[0]['n']
    for bad in ({'name': ' '}, {'price': '0'}, {'price': '12.5'}, {'price': '329.000'}, {'price': '1e3'}, {'price': 'x'}, {'tallas_nuevas': 'talla demasiado larga'},
                {'size_guide_id': 'nada'}, {'fotos': file(b'<script>')}, {'fotos': [file(photo()), file(b'falsa')]}):
        response = post(owner, '/panel/prendas/nueva', {**PIECE, 'fotos': file(photo()), **bad})
        assert response.status_code == 400, bad
        assert 'role="alert"' in response.text
    response = post(owner, '/panel/prendas/nueva', PIECE)
    assert response.status_code == 400 and 'al menos una foto' in response.text and 'Camisa Ñandú' in response.text
    assert sql('SELECT COUNT(*) AS n FROM products')[0]['n'] == before
    # Las fotos buenas de un envío fallido tampoco quedan en el disco.
    assert list(app.config['UPLOAD_DIR'].glob('*')) == []


def test_count_from_an_old_tab_is_refused(owner, sql, count):
    count('p1', 'M', 3)
    size = sql("SELECT id FROM variants WHERE product_id = 'p1' AND size = 'M'")[0]['id']
    data = {'talla': [size], f'stock-{size}': '9', f'antes-{size}': '4'}
    response = owner.post('/panel/unidades', data=data)
    assert response.status_code == 409 and 'cambió mientras' in response.text
    response = post(owner, '/panel/prendas/p1', {**PIECE, 'name': 'No debe quedar', **data})
    assert response.status_code == 409
    assert sql("SELECT stock FROM variants WHERE id = %s", (size,))[0]['stock'] == 3
    assert sql("SELECT name FROM products WHERE id = 'p1'")[0]['name'] == 'Silueta de lana'
    # Si no se tocó el número, vender una unidad entretanto no impide guardar lo demás.
    assert post(owner, '/panel/prendas/p1', {**PIECE, f'stock-{size}': '4', f'antes-{size}': '4'}).status_code == 303
    assert sql("SELECT stock FROM variants WHERE id = %s", (size,))[0]['stock'] == 3


def test_invalid_counts_change_nothing(owner, sql):
    size = sql("SELECT id FROM variants WHERE product_id = 'p1' AND size = 'M'")[0]['id']
    for name, value in ((size, '-1'), (size, '1.5'), (size, '1.000'), (size, 'x'), ('nada', '3')):
        assert owner.post('/panel/unidades', data={'talla': [name], f'stock-{name}': value, f'antes-{name}': '4' if name == size else ''}).status_code == 409
    assert sql('SELECT stock FROM variants WHERE id = %s', (size,))[0]['stock'] == 4


def test_a_reserved_size_cannot_be_removed(owner, customer, clock, sql):
    customer.post('/api/cart', json={'productId': 'p1', 'size': 'M'})
    customer.post('/api/orders', json={'name': 'Ana', 'phone': '3000000000', 'address': 'Calle 1', 'city': 'Bogotá'})
    size = sql("SELECT id FROM variants WHERE product_id = 'p1' AND size = 'M'")[0]['id']
    assert post(owner, '/panel/prendas/p1', {**PIECE, f'quitar-{size}': '1'}).status_code == 409
    clock(minutes=16)
    assert post(owner, '/panel/prendas/p1', {**PIECE, f'quitar-{size}': '1'}).status_code == 303


def test_drop_dates_are_in_bogota_time(owner, sql):
    drop = {'name': 'Drop 1', 'position': '0', 'tipo': 'drop', 'prenda': ['p1'], 'opens_at': '2030-01-10T19:00'}
    for bad in ({'opens_at': ''}, {'opens_at': 'mañana'}, {'closes_at': '2030-01-10T18:59'}, {'published': '1', 'prenda': []},
                {'position': '-1'}, {'name': ''}):
        response = post(owner, '/panel/colecciones/nueva', {**drop, **bad})
        assert response.status_code == 400, bad
    response = post(owner, '/panel/colecciones/nueva', drop)
    row = sql("SELECT opens_at, closes_at FROM collections WHERE slug = 'drop-1'")[0]
    assert f"{row['opens_at']}" == '2030-01-11 00:00:00' and row['closes_at'] is None
    assert 'value="2030-01-10T19:00"' in owner.get(response.location).text


def test_looks(owner, sql):
    look = {'title': 'Noche', 'image_alt': 'Persona con abrigo', 'position': '0', 'published': '1', 'prenda': ['p4', 'p1'], 'orden-p4': '1', 'orden-p1': '2'}
    assert post(owner, '/panel/looks/nuevo', look).status_code == 400
    assert post(owner, '/panel/looks/nuevo', {**look, 'foto': file(photo()), 'image_alt': ''}).status_code == 400
    response = post(owner, '/panel/looks/nuevo', {**look, 'foto': file(photo())})
    assert response.status_code == 303
    assert [r['product_id'] for r in sql('SELECT product_id FROM look_products ORDER BY position')] == ['p4', 'p1']
    path = response.location.split('?')[0]
    # Editar sin elegir otra foto conserva la que tenía.
    assert post(owner, path, {**look, 'title': 'Día'}).status_code == 303
    assert sql('SELECT title, image FROM looks')[0]['image'].startswith('/uploads/')
    assert owner.post(f'{path}/eliminar').status_code == 303 and not sql('SELECT id FROM looks')


def test_size_guides(app, owner, sql):
    guide = {'name': 'Camisas', 'instructions': 'De axila a axila', 'columna-0': 'Pecho', 'columna-1': 'Largo',
             'talla-0': 'S', 'medida-0-0': '50', 'medida-0-1': '70,5', 'talla-1': 'M', 'medida-1-0': '52', 'medida-1-1': '72'}
    for bad in ({'name': ''}, {'medida-1-1': ''}, {'medida-1-1': 'x'}, {'medida-1-1': '-4'}, {'medida-1-1': 'nan'}, {'medida-0-3': '4'},
                {'talla-1': ''}, {'talla-1': 'S'}, {'columna-0': '', 'columna-1': ''}):
        assert owner.post('/panel/medidas/nueva', data={**guide, **bad}).status_code == 400, bad
    response = owner.post('/panel/medidas/nueva', data=guide)
    assert response.status_code == 303 and '70.5' in owner.get(response.location).text
    guide_id = sql('SELECT id FROM size_guides')[0]['id']
    post(owner, '/panel/prendas/p1', {**PIECE, 'size_guide_id': guide_id})
    page = app.test_client().get('/prenda/silueta-de-lana').text
    assert 'De axila a axila' in page and '70,5' in page
    assert 'Guía de medidas' not in app.test_client().get('/prenda/camisa-estructura').text
    assert owner.post(f'/panel/medidas/{guide_id}/eliminar').status_code == 303
    assert app.test_client().get('/prenda/silueta-de-lana').status_code == 200


def test_photos_are_rebuilt_in_three_sizes(app, owner, sql):
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, 'Celular'  # Girada, con datos del equipo.
    piece = new_piece(owner, sql, fotos=file(photo(size=(2000, 1000), exif=exif)))
    base = piece['image'].removesuffix('-1600.webp')
    found = {}
    for width in (400, 800, 1600):
        response = app.test_client().get(f'{base}-{width}.webp')
        assert 'max-age=31536000' in response.headers['Cache-Control']
        image = Image.open(io.BytesIO(response.data))
        assert image.format == 'WEBP' and not dict(image.getexif())
        found[width] = image.size
    # Queda derecha y nunca se agranda.
    assert found == {400: (400, 800), 800: (800, 1600), 1600: (1000, 2000)}
    assert f'{base}-400.webp 400w' in app.test_client().get(f"/prenda/{piece['slug']}").text


def test_bad_photos(app, owner, monkeypatch):
    send = lambda content: post(owner, '/panel/prendas/nueva', {**PIECE, 'fotos': file(content)})
    broken = photo()[:2000]
    assert send(broken).status_code == 400
    assert send(photo('GIF')).status_code == 400
    assert send(b'x' * (3 * 1024 * 1024 + 1)).status_code == 413
    assert send(photo('PNG', size=(8000, 6000))).status_code == 413
    assert send(b'x' * 21_000_000).status_code == 413
    real, saved = Image.Image.save, []

    def full_disk(self, path, *args, **kwargs):
        if saved:
            raise OSError(28, 'sin espacio')
        saved.append(path)
        return real(self, path, *args, **kwargs)
    good = photo()
    monkeypatch.setattr(Image.Image, 'save', full_disk)
    response = send(good)
    assert response.status_code == 507 and 'No se guardó la foto' in response.text
    assert list(app.config['UPLOAD_DIR'].glob('*')) == []


def test_deleting_keeps_orders_and_photos(app, owner, customer, sql, clock):
    piece = new_piece(owner, sql)
    assert sizes(sql, piece['id']) == [('Única', None)]
    sql('UPDATE variants SET stock = 2 WHERE product_id = %s', (piece['id'],))
    customer.post('/api/cart', json={'productId': piece['id'], 'size': 'Única'})
    customer.post('/api/orders', json={'name': 'Ana', 'phone': '3000000000', 'address': 'Calle 1', 'city': 'Bogotá'})
    clock(minutes=16)
    assert owner.post(f"/panel/prendas/{piece['id']}/eliminar").status_code == 303
    assert 'Camisa Ñandú' in customer.get('/cuenta').text
    assert customer.get(piece['image']).status_code == 200
    assert 'Camisa Ñandú' in owner.get('/panel/pedidos').text


def test_panel_warnings(owner, sql, count, clock):
    count('p1', 'M', None)
    sql("INSERT INTO collections (id,slug,name,opens_at) VALUES ('d','d','Drop cercano',UTC_TIMESTAMP() + INTERVAL 5 HOUR)")
    page = owner.get('/panel').text
    assert '1 talla no se vende' in page and 'Drop cercano abre el' in page and 'no está publicado' in page
    assert '4 prendas no tienen guía' in page and 'no coinciden' not in page
    clock(minutes=2)
    assert 'no coinciden' in owner.get('/panel').text


@pytest.mark.parametrize('origin,status', [('https://otra.test', 403), ('http://localhost', 303)])
def test_forms_from_other_sites_are_refused(owner, origin, status):
    assert owner.post('/panel/prendas/p1/eliminar', headers={'Origin': origin}).status_code == status
