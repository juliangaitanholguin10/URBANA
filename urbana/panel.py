"""Páginas del dueño: prendas, tallas, colecciones, drops, looks, medidas y pedidos.

Cada formulario se envía completo y vuelve a su página. Si algo no es válido se
muestra de nuevo con lo escrito y no se guarda nada.
"""
import json
import uuid
from datetime import timedelta

from flask import Blueprint, abort, redirect, render_template, request

from . import correo, envio, inventario, politicas, reclamos
from .db import fetch_all, fetch_one, get_db, run, transaction
from .orders import with_items
from .pagos import sin_revisar
from .products import borrar_foto, is_image_url, procesar_foto, products_json
from .security import ApiError, current_user, text, whole_number
from .seed import create_variants, free_slug
from .tienda import leer_guia

bp = Blueprint('panel', __name__, url_prefix='/panel')
MAX_FOTOS = 12
FOTOS_POR_ENVIO = 6


@bp.before_request
def solo_dueno():
    user = current_user()
    if not user:
        return redirect(f'/entrar?volver={request.path}')
    if user['role'] != 'organizer':
        raise ApiError('Esta página es solo para el dueño de la tienda.', 403)
    request.max_content_length = 20_000_000  # Varias fotos en un solo envío.
    request.max_form_parts = 5000


def guardado(path):
    return redirect(f'{path}?guardado=1', 303)


def campo(name, limit):
    return text(request.form.get(name), limit)


def digitos(raw, minimum=0, maximum=4_000_000_000):
    """Entero escrito solo con dígitos, o None. El navegador envía "329.000" tal cual y leído como decimal serían 329."""
    return whole_number(raw, minimum, maximum) if raw.isascii() and raw.isdigit() else None


def entero(name, minimum, message, maximum=4_000_000_000):
    value = digitos(campo(name, 20), minimum, maximum)
    if value is None:
        raise ApiError(message)
    return value


def elegidas(name):
    """Prendas marcadas en el formulario, en el orden que escribió el dueño."""
    ids = request.form.getlist(name)
    known = {row['id'] for row in fetch_all('SELECT id FROM products')}
    order = {pid: whole_number(campo(f'orden-{pid}', 6)) for pid in ids}
    return sorted((pid for pid in dict.fromkeys(ids) if pid in known), key=lambda pid: (order[pid] is None, order[pid] or 0))


class fotos_nuevas:
    """Procesa las fotos enviadas. Si el resto no se pudo guardar, las borra."""

    def __init__(self, name):
        self.files = [file for file in request.files.getlist(name) if file.filename]

    def __enter__(self):
        if len(self.files) > FOTOS_POR_ENVIO:
            raise ApiError(f'Sube máximo {FOTOS_POR_ENVIO} fotos a la vez.')
        self.urls = []
        try:
            for file in self.files:
                self.urls.append(procesar_foto(file.read()))
        except BaseException:
            self.limpiar()
            raise
        return self.urls

    def __exit__(self, error, *_):
        if error:
            self.limpiar()

    def limpiar(self):
        for url in self.urls:
            borrar_foto(url)


@bp.get('')
def inicio():
    now = inventario.ahora()
    rate = envio.tarifa()
    avisos = {
        'reloj': inventario.desfase_reloj() > inventario.DESFASE_MAXIMO,
        'por_contar': fetch_one('SELECT COUNT(*) AS n FROM variants v JOIN products p ON p.id = v.product_id WHERE v.stock IS NULL AND p.published = 1')['n'],
        'por_resolver': fetch_one('SELECT COUNT(*) AS n FROM payment_transactions WHERE issue IS NOT NULL AND resolved_at IS NULL')['n'],
        'sin_revisar': sin_revisar(),
        'sin_envio': not rate,
        'sin_plazo': rate and not rate['delivery_time'],
        'correos': correo.atascados(),
        'reclamos': fetch_one("SELECT COUNT(*) AS n FROM claims WHERE status <> 'RESUELTO'")['n'],
        'sin_politicas': len(politicas.NOMBRES) - len(politicas.publicas()),
        'sin_guia': fetch_one('SELECT COUNT(*) AS n FROM products WHERE size_guide_id IS NULL AND published = 1')['n'],
        'drops': fetch_all('SELECT id, name, opens_at, published FROM collections WHERE opens_at BETWEEN %s AND %s ORDER BY opens_at',
                           (now, now + timedelta(hours=24))),
    }
    return render_template('panel/inicio.html', avisos=avisos, prendas=lista_prendas())


def lista_prendas():
    rows = fetch_all('SELECT * FROM products ORDER BY created_at DESC, id DESC')
    published = {row['id']: row['published'] for row in rows}
    return [{**piece, 'published': published[piece['id']]} for piece in products_json(rows, owner=True)]


# --- Conteo de unidades ---

@bp.route('/unidades', methods=['GET', 'POST'])
def unidades():
    errores = {}
    if request.method == 'POST':
        for variant_id in dict.fromkeys(request.form.getlist('talla')):
            try:
                guardar_conteo(variant_id)
            except ApiError as error:
                errores[variant_id] = error.message
        if not errores:
            return guardado('/panel/unidades')
    return render_template('panel/unidades.html', prendas=lista_prendas(), errores=errores), 409 if errores else 200


def guardar_conteo(variant_id):
    """Escribe el conteo solo si el dueño lo cambió. Vacío significa por contar."""
    raw, before = campo(f'stock-{variant_id}', 12), campo(f'antes-{variant_id}', 12)
    if raw == before:
        return
    stock, previous = digitos(raw), digitos(before)
    if (raw and stock is None) or (before and previous is None):
        raise ApiError('Escribe las unidades solo con números, sin puntos ni decimales. Por ejemplo, 1000.')
    inventario.contar(variant_id, stock, previous)


# --- Prendas ---

@bp.route('/prendas/nueva', methods=['GET', 'POST'])
@bp.route('/prendas/<product_id>', methods=['GET', 'POST'])
def prenda(product_id=None):
    row = product_id and fetch_one('SELECT * FROM products WHERE id = %s', (product_id,))
    if product_id and not row:
        abort(404)
    error = None
    if request.method == 'POST':
        try:
            return guardado(f'/panel/prendas/{guardar_prenda(row)}')
        except ApiError as failure:
            error = failure
    guias = fetch_all('SELECT id, name FROM size_guides ORDER BY name')
    marcadas = {r['collection_id'] for r in fetch_all('SELECT collection_id FROM collection_products WHERE product_id = %s', (product_id,))}
    return render_template(
        'panel/prenda.html', row=row or {}, datos=request.form if error else row or {'published': 1}, error=error and error.message,
        prenda=products_json([row], owner=True)[0] if row else None, guias=guias,
        fotos=[row['image'], *json.loads(row['gallery'])] if row and row['image'] else [],
        colecciones=fetch_all('SELECT id, name, opens_at FROM collections ORDER BY position, name'),
        marcadas=set(request.form.getlist('coleccion')) if error else marcadas,
        categorias=[r['category'] for r in fetch_all('SELECT DISTINCT category FROM products ORDER BY category')],
    ), error.status if error else 200


def guardar_prenda(row):
    data = {'name': campo('name', 80), 'category': campo('category', 40) or 'Prendas', 'description': campo('description', 1000),
            'shipping': campo('shipping', 400), 'care': campo('care', 600), 'published': 1 if request.form.get('published') else 0,
            'price': entero('price', 1, 'Escribe el precio en pesos, solo con números y sin puntos. Por ejemplo, 329000.'),
            'size_guide_id': campo('size_guide_id', 36) or None}
    if not data['name']:
        raise ApiError('Escribe el nombre de la prenda.')
    if data['size_guide_id'] and not fetch_one('SELECT id FROM size_guides WHERE id = %s', (data['size_guide_id'],)):
        raise ApiError('Esa guía de medidas ya no existe. Elige otra.')
    nuevas_tallas = [size for size in dict.fromkeys(part.strip() for part in campo('tallas_nuevas', 200).split(',')) if size]
    if any(len(size) > 12 for size in nuevas_tallas):
        raise ApiError('Cada talla puede tener máximo 12 caracteres.')
    with fotos_nuevas('fotos') as subidas, transaction():
        fotos = fotos_en_orden(row) + subidas
        if len(fotos) > MAX_FOTOS:
            raise ApiError(f'Cada prenda puede tener máximo {MAX_FOTOS} fotos.')
        if data['published'] and not fotos:
            raise ApiError('Agrega al menos una foto para publicar la prenda.')
        data.update(image=fotos[0] if fotos else '', gallery=json.dumps(fotos[1:]))
        product_id = row['id'] if row else str(uuid.uuid4())
        cursor = get_db().cursor()
        if row:
            # La dirección no cambia con el nombre: los enlaces ya compartidos siguen sirviendo.
            run(f"UPDATE products SET {', '.join(f'{key} = %s' for key in data)} WHERE id = %s", (*data.values(), product_id))
        else:
            data.update(id=product_id, slug=free_slug(cursor, data['name']), sizes=json.dumps(nuevas_tallas))
            run(f"INSERT INTO products ({', '.join(data)}) VALUES ({', '.join(['%s'] * len(data))})", tuple(data.values()))
        guardar_tallas(cursor, product_id, nuevas_tallas)
        guardar_colecciones(product_id)
    return product_id


def fotos_en_orden(row):
    actuales = [row['image'], *json.loads(row['gallery'])] if row and row['image'] else []
    quedan = [(whole_number(campo(f'foto-orden-{n}', 4)), n, url) for n, url in enumerate(actuales)
              if not (request.form.get(f'foto-quitar-{n}') == url)]
    return [url for _, _, url in sorted(quedan, key=lambda item: (item[0] is None, item[0] or 0, item[1]))]


def guardar_tallas(cursor, product_id, nuevas):
    actuales = fetch_all('SELECT id, size FROM variants WHERE product_id = %s', (product_id,))
    for size in actuales:
        if request.form.get(f"quitar-{size['id']}"):
            quitar_talla(size)
        elif f"stock-{size['id']}" in request.form:
            guardar_conteo(size['id'])
    conocidas = {size['size'] for size in fetch_all('SELECT size FROM variants WHERE product_id = %s', (product_id,))}
    for size in nuevas or ([] if conocidas else ['Única']):
        if size not in conocidas:
            create_variants(cursor, product_id, [size], None)
    todas = fetch_all('SELECT id, size FROM variants WHERE product_id = %s', (product_id,))
    for position, size in enumerate(sorted(todas, key=lambda s: inventario.orden_talla(s['size']))):
        run('UPDATE variants SET position = %s WHERE id = %s', (position, size['id']))


def quitar_talla(size):
    inventario.bloquear([size['id']])
    if inventario.apartadas(size['id']):
        raise ApiError(f"La talla {size['size']} está apartada en un pedido por pagar. Inténtalo más tarde.", 409)
    run('DELETE FROM variants WHERE id = %s', (size['id'],))


def guardar_colecciones(product_id):
    marcadas = set(request.form.getlist('coleccion'))
    actuales = {row['collection_id'] for row in fetch_all('SELECT collection_id FROM collection_products WHERE product_id = %s', (product_id,))}
    for collection_id in actuales - marcadas:
        run('DELETE FROM collection_products WHERE collection_id = %s AND product_id = %s', (collection_id, product_id))
    for collection_id in marcadas - actuales:
        run('INSERT INTO collection_products (collection_id, product_id, position) '
            'SELECT c.id, %s, (SELECT COALESCE(MAX(x.position), 0) + 1 FROM collection_products x WHERE x.collection_id = c.id) '
            'FROM collections c WHERE c.id = %s', (product_id, collection_id))


# --- Colecciones, drops y looks ---

@bp.get('/colecciones')
def ver_colecciones():
    rows = fetch_all('SELECT c.*, (SELECT COUNT(*) FROM collection_products cp WHERE cp.collection_id = c.id) AS total '
                     'FROM collections c ORDER BY c.opens_at IS NULL, c.opens_at DESC, c.position, c.name')
    return render_template('panel/colecciones.html', colecciones=rows, ahora=inventario.ahora())


@bp.route('/colecciones/nueva', methods=['GET', 'POST'])
@bp.route('/colecciones/<item_id>', methods=['GET', 'POST'])
def coleccion(item_id=None):
    return editar('collections', item_id, guardar_coleccion, '/panel/colecciones', 'panel/coleccion.html')


@bp.get('/looks')
def ver_looks():
    return render_template('panel/looks.html', looks=fetch_all('SELECT * FROM looks ORDER BY position, title'))


@bp.route('/looks/nuevo', methods=['GET', 'POST'])
@bp.route('/looks/<item_id>', methods=['GET', 'POST'])
def look(item_id=None):
    return editar('looks', item_id, guardar_look, '/panel/looks', 'panel/look.html',
                  colecciones=fetch_all('SELECT id, name FROM collections ORDER BY position, name'))


ENLACES = {'collections': ('collection_products', 'collection_id'), 'looks': ('look_products', 'look_id')}


def editar(table, item_id, guardar, path, template, **extra):
    """Formulario común de colecciones y looks: ambos agrupan prendas en orden."""
    row = item_id and fetch_one(f'SELECT * FROM {table} WHERE id = %s', (item_id,))
    if item_id and not row:
        abort(404)
    error = None
    if request.method == 'POST':
        try:
            return guardado(f'{path}/{guardar(row)}')
        except ApiError as failure:
            error = failure
    links, column = ENLACES[table]
    posiciones = {r['product_id']: r['position'] for r in fetch_all(f'SELECT product_id, position FROM {links} WHERE {column} = %s', (item_id,))}
    if error:
        posiciones = {pid: campo(f'orden-{pid}', 6) for pid in request.form.getlist('prenda')}
    todas = fetch_all('SELECT id, name, image, published FROM products ORDER BY name')
    todas.sort(key=lambda p: p['id'] not in posiciones)
    return render_template(template, row=row or {}, datos=request.form if error else row or {}, error=error and error.message,
                           prendas=todas, posiciones=posiciones, campo_bogota=inventario.campo_bogota, **extra), error.status if error else 200


def guardar_grupo(table, row, data, name, prendas, foto):
    """Guarda una colección o un look con su foto y sus prendas, todo o nada."""
    links, column = ENLACES[table]
    with fotos_nuevas('foto') as subidas, transaction():
        if subidas:
            data['image'] = subidas[0]
        elif row and not request.form.get('quitar_foto'):
            data['image'] = row['image']
        else:
            data['image'] = ''
        if foto and not data['image']:
            raise ApiError('Agrega la foto del look.')
        item_id = row['id'] if row else str(uuid.uuid4())
        if row:
            run(f"UPDATE {table} SET {', '.join(f'{key} = %s' for key in data)} WHERE id = %s", (*data.values(), item_id))
        else:
            data.update(id=item_id, slug=free_slug(get_db().cursor(), name, table))
            run(f"INSERT INTO {table} ({', '.join(data)}) VALUES ({', '.join(['%s'] * len(data))})", tuple(data.values()))
        run(f'DELETE FROM {links} WHERE {column} = %s', (item_id,))
        for position, product_id in enumerate(prendas, 1):
            run(f'INSERT INTO {links} ({column}, product_id, position) VALUES (%s, %s, %s)', (item_id, product_id, position))
    return item_id


def guardar_coleccion(row):
    prendas = elegidas('prenda')
    data = {'name': campo('name', 80), 'description': campo('description', 400), 'published': 1 if request.form.get('published') else 0,
            'position': entero('position', 0, 'El orden debe ser un número entre 0 y 999.', 999), 'opens_at': None, 'closes_at': None}
    if not data['name']:
        raise ApiError('Escribe el nombre.')
    if request.form.get('tipo') == 'drop':
        if not campo('opens_at', 30):
            raise ApiError('Un drop necesita fecha y hora de apertura.')
        data['opens_at'] = inventario.desde_bogota(campo('opens_at', 30))
        if campo('closes_at', 30):
            data['closes_at'] = inventario.desde_bogota(campo('closes_at', 30))
            if data['closes_at'] <= data['opens_at']:
                raise ApiError('El cierre debe ser después de la apertura.')
    if data['published'] and not prendas:
        raise ApiError('Elige al menos una prenda antes de publicar.')
    return guardar_grupo('collections', row, data, data['name'], prendas, foto=False)


def guardar_look(row):
    prendas = elegidas('prenda')
    data = {'title': campo('title', 80), 'image_alt': campo('image_alt', 200), 'published': 1 if request.form.get('published') else 0,
            'position': entero('position', 0, 'El orden debe ser un número entre 0 y 999.', 999), 'collection_id': campo('collection_id', 36) or None}
    if not data['title'] or not data['image_alt']:
        raise ApiError('Escribe el título y la descripción de la foto.')
    if data['collection_id'] and not fetch_one('SELECT id FROM collections WHERE id = %s', (data['collection_id'],)):
        raise ApiError('Esa colección ya no existe. Elige otra.')
    if data['published'] and not prendas:
        raise ApiError('Elige al menos una prenda antes de publicar.')
    return guardar_grupo('looks', row, data, data['title'], prendas, foto=True)


# --- Guías de medidas ---

@bp.get('/medidas')
def ver_medidas():
    return render_template('panel/medidas.html', guias=fetch_all(
        'SELECT g.id, g.name, (SELECT COUNT(*) FROM products p WHERE p.size_guide_id = g.id) AS total FROM size_guides g ORDER BY g.name'))


@bp.route('/medidas/nueva', methods=['GET', 'POST'])
@bp.route('/medidas/<item_id>', methods=['GET', 'POST'])
def medida(item_id=None):
    row = item_id and fetch_one('SELECT * FROM size_guides WHERE id = %s', (item_id,))
    if item_id and not row:
        abort(404)
    error = None
    if request.method == 'POST':
        try:
            return guardado(f'/panel/medidas/{guardar_medida(row)}')
        except ApiError as failure:
            error = failure
    guia = leer_guia(row) if row else {'name': '', 'instructions': '', 'columns': [], 'rows': []}
    return render_template('panel/medida.html', row=row or {}, guia=guia, enviado=request.form if error else None,
                           error=error and error.message), error.status if error else 200


COLUMNAS_GUIA, FILAS_GUIA = 5, 12


@bp.context_processor
def limites():
    return {'COLUMNAS_GUIA': COLUMNAS_GUIA, 'FILAS_GUIA': FILAS_GUIA, 'FOTOS_POR_ENVIO': FOTOS_POR_ENVIO}


def guardar_medida(row):
    name, instructions = campo('name', 80), campo('instructions', 1000)
    usadas = [c for c in range(COLUMNAS_GUIA) if campo(f'columna-{c}', 30)]
    filas = []
    for f in range(FILAS_GUIA):
        size, celdas = campo(f'talla-{f}', 12), [campo(f'medida-{f}-{c}', 8) for c in range(COLUMNAS_GUIA)]
        if not size and not any(celdas):
            continue
        valores = [centimetros(celdas[c]) for c in usadas]
        if not size or None in valores or any(celdas[c] for c in range(COLUMNAS_GUIA) if c not in usadas):
            raise ApiError(f'Completa la fila {f + 1}: necesita la talla y todas sus medidas en centímetros.')
        filas.append({'size': size, 'values': valores})
    if not name or not usadas or not filas:
        raise ApiError('La guía necesita un nombre, al menos una medida y una talla.')
    if len({fila['size'] for fila in filas}) < len(filas):
        raise ApiError('Hay una talla repetida.')
    measurements = json.dumps({'columns': [campo(f'columna-{c}', 30) for c in usadas], 'rows': filas}, ensure_ascii=False)
    item_id = row['id'] if row else str(uuid.uuid4())
    run('INSERT INTO size_guides (id, name, instructions, measurements) VALUES (%s, %s, %s, %s) '
        'ON DUPLICATE KEY UPDATE name = %s, instructions = %s, measurements = %s',
        (item_id, name, instructions, measurements, name, instructions, measurements))
    return item_id


def centimetros(value):
    try:
        number = float(value.replace(',', '.'))
    except ValueError:
        return None
    return (int(number) if number.is_integer() else round(number, 1)) if 0 < number < 500 else None


# --- Envío ---

@bp.route('/envio', methods=['GET', 'POST'])
def tarifa_envio():
    error = None
    if request.method == 'POST':
        try:
            envio.guardar(*leer_tarifa())
            return guardado('/panel/envio')
        except ApiError as failure:
            error = failure
    rate = envio.tarifa()
    return render_template('panel/envio.html', tarifa=rate, datos=request.form if error else rate or {},
                           error=error and error.message), error.status if error else 200


def leer_tarifa():
    price, free_from = pesos_enteros('price', 1_000_000), pesos_enteros('free_from', 100_000_000)
    if price is None:
        raise ApiError('Escribe cuánto cuesta el envío. Si siempre es gratis, escribe 0.')
    if free_from == 0:
        raise ApiError('Para que el envío siempre sea gratis, escribe 0 en el costo y deja vacío el monto.')
    return price, free_from, campo('delivery_time', 80).rstrip('.') or None


def pesos_enteros(name, maximum):
    """Pesos escritos solo con dígitos, o None si está vacío. "12.000" se leería como 12."""
    raw = campo(name, 12)
    if raw and not (raw.isascii() and raw.isdigit() and int(raw) <= maximum):
        raise ApiError('Escribe los valores en pesos, solo con números y sin puntos. Por ejemplo, 12000.')
    return int(raw) if raw else None


# --- Pedidos y borrado ---

@bp.get('/pedidos')
def pedidos():
    orders = lambda where, limit='': with_items(fetch_all(f'SELECT * FROM orders WHERE id {where} IN (SELECT order_id FROM payment_transactions '
                                                          f'WHERE issue IS NOT NULL AND resolved_at IS NULL) ORDER BY id DESC {limit}'), owner=True)
    return render_template('panel/pedidos.html', medios=correo.MEDIOS, por_resolver=orders(''), pedidos=orders('NOT', 'LIMIT 200'))


@bp.post('/pedidos/resolver')
def resolver_pago():
    note = campo('nota', 300)
    if not note:
        raise ApiError('Escribe cómo lo resolviste.')
    run('UPDATE payment_transactions SET resolved_at = %s, resolved_note = %s WHERE id = %s AND issue IS NOT NULL AND resolved_at IS NULL',
        (inventario.ahora(), note, campo('pago', 100)))
    return guardado('/panel/pedidos')


BORRABLES = {'prendas': ('products', '/panel'), 'colecciones': ('collections', '/panel/colecciones'),
             'looks': ('looks', '/panel/looks'), 'medidas': ('size_guides', '/panel/medidas')}


@bp.post('/<kind>/<item_id>/eliminar')
def eliminar(kind, item_id):
    if kind not in BORRABLES:
        abort(404)
    table, path = BORRABLES[kind]
    with transaction():
        if kind == 'prendas':
            # Con las tallas bloqueadas nadie puede apartarlas mientras se comprueba y se borra.
            tallas = [size['id'] for size in fetch_all('SELECT id FROM variants WHERE product_id = %s', (item_id,))]
            inventario.bloquear(tallas)
            if any(inventario.apartadas(size) for size in tallas):
                raise ApiError('Esta prenda está apartada en un pedido por pagar. Inténtalo más tarde.', 409)
        # Los archivos de las fotos se conservan: los pedidos ya hechos las siguen mostrando.
        run(f'DELETE FROM {table} WHERE id = %s', (item_id,))
    return guardado(path)


# --- Políticas ---

@bp.get('/politicas')
def lista_politicas():
    return render_template('panel/politicas.html', politicas=[politicas.leer(slug) for slug in politicas.NOMBRES])


@bp.route('/politicas/<slug>', methods=['GET', 'POST'])
def editar_politica(slug):
    if slug not in politicas.NOMBRES:
        abort(404)
    error, body = None, None
    if request.method == 'POST':
        # Se lee más del máximo para avisar que no cabe en vez de recortarlo.
        body = campo('body', 2 * politicas.MAXIMO).replace('\r\n', '\n')
        try:
            politicas.guardar(slug, body, bool(request.form.get('publicar')))
            return guardado(f'/panel/politicas/{slug}')
        except ApiError as failure:
            error = failure
    found = politicas.leer(slug)
    return render_template('panel/politica.html', politica=found, texto=body if error else found['body'],
                           error=error and error.message), error.status if error else 200


@bp.route('/autorizaciones', methods=['GET', 'POST'])
def autorizaciones():
    # Se busca con POST: el correo no debe quedar en la dirección ni en los registros.
    email = campo('correo', 254).lower()
    found = fetch_all('SELECT c.*, o.reference, r.reference AS radicado FROM consents c LEFT JOIN orders o ON o.id = c.order_id '
                      'LEFT JOIN claims r ON r.id = c.claim_id WHERE c.email = %s ORDER BY c.id DESC LIMIT 200',
                      (email,)) if email else []
    return render_template('panel/autorizaciones.html', correo=email, encontradas=found)


@bp.get('/autorizaciones/<text_id>')
def texto_aceptado(text_id):
    found = fetch_one('SELECT * FROM policy_texts WHERE id = %s', (text_id,))
    if not found:
        abort(404)
    return render_template('panel/texto_aceptado.html', texto=found, bloques=politicas.bloques(found['body']))


# --- Reclamos ---

@bp.get('/reclamos')
def lista_reclamos():
    now = inventario.ahora()
    # Los abiertos, del más antiguo al más nuevo: ese es el que lleva más tiempo esperando.
    opened = fetch_all("SELECT * FROM claims WHERE status <> 'RESUELTO' ORDER BY id")
    return render_template('panel/reclamos.html', abiertos=[{**row, 'dias': (now - row['created_at']).days} for row in opened],
                           resueltos=fetch_all("SELECT * FROM claims WHERE status = 'RESUELTO' ORDER BY id DESC LIMIT 200"),
                           tipos=reclamos.TIPOS, estados=reclamos.ESTADOS)


@bp.route('/reclamos/<reference>', methods=['GET', 'POST'])
def ver_reclamo(reference):
    claim, error = fetch_one('SELECT * FROM claims WHERE reference = %s', (reference,)), None
    if not claim:
        abort(404)
    if request.method == 'POST':
        try:
            reclamos.responder(claim, request.form.get('estado'), reclamos.largo('respuesta'))
            return guardado(f"/panel/reclamos/{claim['reference']}")
        except ApiError as failure:
            error = failure
    order = claim['order_reference'] and fetch_one('SELECT email FROM orders WHERE reference = %s', (claim['order_reference'],))
    return render_template('panel/reclamo.html', reclamo=claim, pedido=order, respuestas=reclamos.respuestas(claim['id']), tipos=reclamos.TIPOS,
                           estados=reclamos.ESTADOS, datos=request.form, error=error and error.message), error.status if error else 200


# --- Correos ---

@bp.route('/correos', methods=['GET', 'POST'])
def correos():
    if request.method == 'POST':
        where = 'WHERE id = %s AND sent_at IS NULL AND attempts >= %s'
        if request.form.get('accion') == 'quitar':
            run(f'DELETE FROM emails {where}', (campo('correo', 20), correo.INTENTOS))
        else:
            run(f'UPDATE emails SET attempts = 0, next_at = %s, created_at = %s {where}',
                (inventario.ahora(), inventario.ahora(), campo('correo', 20), correo.INTENTOS))
        return guardado('/panel/correos')
    pending = fetch_all('SELECT * FROM emails WHERE sent_at IS NULL ORDER BY attempts >= %s DESC, id LIMIT 200', (correo.INTENTOS,))
    return render_template('panel/correos.html', correos=pending, intentos=correo.INTENTOS)
