"""Páginas de la tienda dibujadas en el servidor."""
import json
import secrets
from urllib.parse import urlencode

from flask import Blueprint, abort, current_app, redirect, render_template, request

from . import envio, inventario, politicas
from .cart import cart_count, cart_json, find_cart
from .db import fetch_all, fetch_one
from .orders import own_order, pagos_abiertos, with_items
from .products import list_reviews, products_json
from .security import current_user, text, whole_number

bp = Blueprint('tienda', __name__)
POR_PAGINA = 24
ESTADOS = {'PENDIENTE': 'Por pagar', 'PAGADO': 'Pagado', 'RECHAZADO': 'Pago rechazado', 'ANULADO': 'Anulado', 'ERROR': 'Error en el pago'}
ORDENES = {'nuevo': 'p.created_at DESC, p.id DESC', 'menor': 'p.price, p.id', 'mayor': 'p.price DESC, p.id'}


@bp.app_template_filter('pesos')
def pesos(value):
    return '$' + f'{value:,}'.replace(',', '.')


@bp.app_template_filter('estado_pedido')
def estado_pedido(status):
    return ESTADOS.get(status, status)


@bp.app_template_filter('fecha')
def fecha(value):
    return inventario.fecha_bogota(value)


@bp.app_context_processor
def navegacion():
    # Son funciones para que una página de error pueda dibujarse sin consultar MySQL.
    return {'colecciones_del_menu': colecciones, 'secciones_del_menu': secciones, 'usuario': current_user, 'unidades_en_carrito': cart_count,
            'politicas_publicas': politicas.publicas, 'version_de_datos': politicas.version_de_datos,
            'frases_de_datos': politicas.FRASES}


def secciones():
    """El menú solo ofrece Drops y Lookbook cuando hay algo que ver."""
    return fetch_one('SELECT EXISTS(SELECT 1 FROM collections WHERE published = 1 AND opens_at IS NOT NULL) AS drops, '
                     'EXISTS(SELECT 1 FROM looks WHERE published = 1) AS looks')


def colecciones():
    return grupos('c.opens_at IS NULL')


def drops():
    """Drops publicados con su estado: primero los abiertos, luego los próximos por fecha y al final los anteriores."""
    now, found = inventario.ahora(), {'abierto': [], 'proximo': [], 'anterior': []}
    for row in grupos('c.opens_at IS NOT NULL', 'c.opens_at DESC, c.name'):
        row['estado'] = 'proximo' if row['opens_at'] > now else 'anterior' if row['closes_at'] and row['closes_at'] <= now else 'abierto'
        found[row['estado']].append(row)
    found['proximo'].reverse()
    return found


def grupos(where, orden='c.position, c.name'):
    """Colecciones o drops publicados con cuántas prendas tienen. Sin foto propia usan la de su primera prenda."""
    return fetch_all(
        'SELECT c.*, COUNT(p.id) AS total, COALESCE(NULLIF(c.image, %s), '
        '(SELECT f.image FROM collection_products cf JOIN products f ON f.id = cf.product_id '
        'WHERE cf.collection_id = c.id AND f.published = 1 ORDER BY cf.position, f.id LIMIT 1), %s) AS foto '
        'FROM collections c LEFT JOIN collection_products cp ON cp.collection_id = c.id '
        'LEFT JOIN products p ON p.id = cp.product_id AND p.published = 1 '
        f'WHERE c.published = 1 AND {where} GROUP BY c.id ORDER BY {orden}', ('', ''))


def listar(join='', where='', params=(), orden_propio=None):
    """Prendas publicadas con los filtros de la dirección. Hace siempre las mismas consultas, haya 4 prendas o 4000."""
    base, params = f'FROM products p {join} WHERE p.published = 1 {where}', list(params)
    tallas = [row['size'] for row in fetch_all(f'SELECT DISTINCT v.size FROM variants v WHERE v.product_id IN (SELECT p.id {base})', params)]
    categorias = [row['category'] for row in fetch_all(f'SELECT DISTINCT p.category {base} ORDER BY p.category', params)]
    talla, categoria = text(request.args.get('talla'), 12), text(request.args.get('categoria'), 40)
    disponible, orden = request.args.get('disponible') == '1', request.args.get('orden')
    orden = orden if orden in ORDENES else ''
    filtros = {'talla': talla, 'categoria': categoria, 'disponible': '1' if disponible else '', 'orden': orden}
    sql = base
    if categoria:
        sql += ' AND p.category = %s'
        params.append(categoria)
    if talla or disponible:
        condition, values = inventario.con_unidades(talla)
        sql += f' AND {condition}'
        params += values
    total = fetch_one(f'SELECT COUNT(*) AS n {sql}', params)['n']
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(whole_number(request.args.get('pagina'), 1, 100_000) or 1, paginas)
    rows = fetch_all(f"SELECT p.* {sql} ORDER BY {ORDENES[orden] if orden else orden_propio or ORDENES['nuevo']} LIMIT %s OFFSET %s",
                     (*params, POR_PAGINA, (pagina - 1) * POR_PAGINA))

    def enlace(**cambios):
        activos = {'q': text(request.args.get('q'), 80), **filtros, **cambios}
        query = urlencode({key: value for key, value in activos.items() if value})
        return request.path + (f'?{query}' if query else '')
    return {
        'prendas': products_json(rows), 'total': total, 'pagina': pagina, 'paginas': paginas, 'filtros': filtros, 'enlace': enlace,
        'filtrado': bool(talla or categoria or disponible),
        'tallas': sorted({*tallas, *([talla] if talla else [])}, key=inventario.orden_talla),
        'categorias': sorted({*categorias, *([categoria] if categoria else [])}),
    }


@bp.get('/')
def portada():
    todas, lanzamientos = colecciones(), drops()
    nuevas = products_json(fetch_all(f"SELECT p.* FROM products p WHERE p.published = 1 ORDER BY {ORDENES['nuevo']} LIMIT 8"))
    # Un drop abierto o próximo tiene la apertura; si no hay, la primera colección.
    principal = next((grupo for grupo in [*lanzamientos['abierto'], *lanzamientos['proximo'], *todas] if grupo['total'] and grupo['foto']), None)
    look = fetch_one('SELECT * FROM looks WHERE published = 1 ORDER BY position, title LIMIT 1')
    return render_template('portada.html', principal=principal, look=look, ahora=inventario.ahora(), colecciones=[c for c in todas if c is not principal], nuevas=nuevas)


@bp.get('/prendas')
def prendas():
    return render_template('lista.html', titulo='Todas las prendas', **listar())


@bp.get('/colecciones')
def ver_colecciones():
    return render_template('colecciones.html', colecciones=colecciones())


@bp.get('/coleccion/<slug>')
def coleccion(slug):
    found = next((row for row in colecciones() if row['slug'] == slug), None)
    if not found:
        abort(404)
    return pagina_de(found)


def pagina_de(grupo):
    return render_template('lista.html', titulo=grupo['name'], coleccion=grupo, ahora=inventario.ahora(), maximo=inventario.MAXIMO_EN_DROP, **listar(
        'JOIN collection_products cp ON cp.product_id = p.id', 'AND cp.collection_id = %s', [grupo['id']], 'cp.position, p.id'))


@bp.get('/drops')
def ver_drops():
    return render_template('drops.html', drops=drops(), ahora=inventario.ahora())


@bp.get('/drop/<slug>')
def drop(slug):
    found = next((row for group in drops().values() for row in group if row['slug'] == slug), None)
    if not found:
        abort(404)
    return pagina_de(found)


@bp.get('/lookbook')
def lookbook():
    return render_template('lookbook.html', looks=fetch_all('SELECT * FROM looks WHERE published = 1 ORDER BY position, title'))


@bp.get('/look/<slug>')
def look(slug):
    row = fetch_one('SELECT * FROM looks WHERE slug = %s AND published = 1', (slug,))
    if not row:
        abort(404)
    prendas = products_json(fetch_all('SELECT p.* FROM products p JOIN look_products lp ON lp.product_id = p.id '
                                      'WHERE lp.look_id = %s AND p.published = 1 ORDER BY lp.position, p.id', (row['id'],)))
    return render_template('look.html', look=row, prendas=prendas, ventas=inventario.ventas([prenda['id'] for prenda in prendas]))


@bp.get('/buscar')
def buscar():
    q = text(request.args.get('q'), 80)
    where, params = '', []
    for word in q.split()[:8]:
        like = '%' + word.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        # La comparación de MySQL ignora tildes y mayúsculas.
        where += (' AND (p.name LIKE %s OR p.category LIKE %s OR p.id IN (SELECT cp.product_id FROM collection_products cp '
                  'JOIN collections c ON c.id = cp.collection_id WHERE c.published = 1 AND c.name LIKE %s))')
        params += [like] * 3
    if not q:
        return render_template('buscar.html', colecciones=colecciones())
    return render_template('lista.html', titulo=f'Resultados para “{q}”', q=q, **listar(where=where, params=params))


@bp.get('/prenda/<slug>')
def prenda(slug):
    row = fetch_one('SELECT * FROM products WHERE slug = %s', (slug,))
    if not row:
        abort(404)
    coleccion = fetch_one('SELECT c.id, c.slug, c.name FROM collections c JOIN collection_products cp ON cp.collection_id = c.id '
                          'WHERE cp.product_id = %s AND c.published = 1 AND c.opens_at IS NULL ORDER BY c.position, c.name LIMIT 1', (row['id'],))
    relacionadas = products_json(fetch_all(
        'SELECT p.* FROM products p JOIN collection_products cp ON cp.product_id = p.id '
        'WHERE cp.collection_id = %s AND p.id <> %s AND p.published = 1 ORDER BY cp.position, p.id LIMIT 4',
        (coleccion['id'], row['id']))) if coleccion else []
    lanzamiento = fetch_one('SELECT c.slug, c.name FROM collections c JOIN collection_products cp ON cp.collection_id = c.id '
                            'WHERE cp.product_id = %s AND c.published = 1 AND c.opens_at IS NOT NULL AND (c.closes_at IS NULL OR c.closes_at > %s) '
                            'ORDER BY c.opens_at DESC LIMIT 1', (row['id'], inventario.ahora()))
    if not row['published']:
        return render_template('retirada.html', coleccion=coleccion, relacionadas=relacionadas), 404
    guia = row['size_guide_id'] and fetch_one('SELECT * FROM size_guides WHERE id = %s', (row['size_guide_id'],))
    sale = inventario.ventas([row['id']])[row['id']]
    return render_template('prenda.html', prenda=products_json([row])[0], cuidado=row['care'], guia=guia and leer_guia(guia),
                           coleccion=coleccion, lanzamiento=lanzamiento, relacionadas=relacionadas, resenas=list_reviews(row['id']),
                           abre=sale['opens_at'], tarifa=envio.tarifa(), maximo=inventario.MAXIMO_EN_DROP if sale['in_drop'] else None, ahora=inventario.ahora())


def leer_guia(guia):
    return {**guia, **json.loads(guia['measurements'])}


def volver_seguro(value):
    """Solo rutas de esta tienda: un enlace ajeno no puede usar el inicio de sesión para llevar a otra página."""
    value = value or '/'
    return value if value.startswith('/') and not value.startswith('//') and not any(c in value for c in '\\\r\n\t') else '/'


@bp.get('/entrar', defaults={'crear': False})
@bp.get('/crear-cuenta', defaults={'crear': True})
def entrar(crear):
    volver = volver_seguro(request.args.get('volver'))
    if current_user():
        return redirect(volver)
    return render_template('entrar.html', crear=crear, volver=volver)


@bp.get('/carrito')
def carrito():
    return render_template('carrito.html', carrito=cart_json())


@bp.get('/compra')
def compra():
    cart, user = cart_json(), current_user()
    if not cart['ready']:
        return redirect('/carrito')
    where, value = ('user_id = %s', user['id']) if user else ('cart_id = %s AND user_id IS NULL', find_cart())
    datos = fetch_one(f'SELECT status, email, ship_name, ship_phone, ship_address, ship_city FROM orders WHERE {where} ORDER BY id DESC LIMIT 1', (value,))
    # Un invitado solo recupera los datos mientras no haya pagado: el navegador puede ser compartido.
    if datos and not user and datos['status'] == 'PAGADO':
        datos = None
    return render_template('compra.html', carrito=cart, datos=datos or {}, pagos_abiertos=pagos_abiertos(), tarifa=envio.tarifa(), solicitud=secrets.token_urlsafe(32))


@bp.get('/pedido/<reference>')
@bp.get('/pedido/<reference>/<key>')
def pedido(reference, key=None):
    row = own_order(reference, key)
    return render_template('pedido.html', pedido=with_items([row])[0], fila=row, clave=key, ahora=inventario.ahora())


@bp.get('/politicas/<slug>')
def politica(slug):
    found, user = politicas.leer(slug) if slug in politicas.NOMBRES else None, current_user()
    # El borrador solo lo ve el dueño.
    if not found or not (found['published_at'] or (user and user['role'] == 'organizer')):
        abort(404)
    return render_template('politica.html', politica=found, bloques=politicas.bloques(found['body']))


@bp.get('/cuenta')
def cuenta():
    user = current_user()
    if not user:
        return redirect('/entrar?volver=/cuenta')
    pedidos = with_items(fetch_all('SELECT * FROM orders WHERE user_id = %s ORDER BY id DESC LIMIT 50', (user['id'],)))
    return render_template('cuenta.html', pedidos=pedidos)


@bp.get('/estilos')
def estilos():
    """Muestra del sistema visual con prendas reales. Solo existe mientras se desarrolla."""
    if not current_app.config['DEVELOPMENT']:
        abort(404)
    rows = fetch_all('SELECT * FROM products WHERE published = 1 ORDER BY created_at DESC, id DESC LIMIT 4')
    return render_template('estilos.html', prendas=products_json(rows))
