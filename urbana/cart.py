"""Carrito de una cuenta o de un invitado. El invitado se reconoce por una clave al azar guardada en su navegador."""
import secrets
import uuid
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, render_template, request

from . import envio, inventario
from .db import fetch_all, fetch_one, retry_deadlock, run, transaction
from .security import ApiError, current_user, json_body, text, token_hash, whole_number

bp = Blueprint('cart', __name__, url_prefix='/api/cart')
COOKIE = 'urbana_carrito'
GUEST_LIFE = timedelta(days=30)
MAX_QTY = 1000


def guest_token():
    return g.get('guest_token') or request.cookies.get(COOKIE)


def buyer():
    """Columna y valor que identifican el carrito de quien visita, o None si todavía no tiene."""
    user = current_user()
    if user:
        return 'user_id', user['id']
    token = guest_token()
    return ('guest_hash', token_hash(token)) if token else None


def find_cart():
    who = buyer()
    cart = who and fetch_one(f'SELECT id FROM carts WHERE {who[0]} = %s', (who[1],))
    return cart and cart['id']


def lock_cart():
    """Crea el carrito si falta y lo bloquea: pone en fila todo lo que hace el mismo comprador."""
    if not current_user() and not find_cart():
        # Una clave desconocida no se acepta: podría venir de otra persona o de un carrito ya unido a una cuenta.
        g.guest_token, g.new_guest = secrets.token_urlsafe(32), True
    return lock_cart_of(*buyer())


def lock_cart_of(column, value):
    if not fetch_one(f'SELECT id FROM carts WHERE {column} = %s', (value,)):
        run(f'INSERT INTO carts (id,{column},updated_at) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE id = id',
            (str(uuid.uuid4()), value, inventario.ahora()))
    return fetch_one(f'SELECT id FROM carts WHERE {column} = %s FOR UPDATE', (value,))['id']


@bp.after_app_request
def save_guest(response):
    if g.get('forget_guest'):
        response.delete_cookie(COOKIE, httponly=True, samesite='Lax')
    elif g.get('guest_token'):
        response.set_cookie(COOKIE, g.guest_token, max_age=int(GUEST_LIFE.total_seconds()), httponly=True, samesite='Lax',
                            secure=current_app.config['SECURE_COOKIES'])
    return response


def olvidar_invitado():
    g.forget_guest = True


def delete_old_guests():
    limit = inventario.ahora() - GUEST_LIFE
    for cart in fetch_all('SELECT id FROM carts WHERE user_id IS NULL AND updated_at < %s LIMIT 100', (limit,)):
        run('DELETE FROM carts WHERE id = %s AND updated_at < %s', (cart['id'], limit))


def cart_lines(cart_id):
    """Líneas del carrito con el precio que hay ahora en MySQL."""
    return fetch_all('SELECT l.variant_id, l.qty, v.product_id, v.size, p.name, p.slug, p.image, p.price FROM cart_lines l '
                     'JOIN variants v ON v.id = l.variant_id JOIN products p ON p.id = v.product_id '
                     'WHERE l.cart_id = %s ORDER BY l.added_at, l.variant_id', (cart_id,))


def cart_count():
    who = buyer()
    return int(fetch_one('SELECT COALESCE(SUM(l.qty), 0) AS total FROM cart_lines l JOIN carts c ON c.id = l.cart_id '
                         f'WHERE c.{who[0]} = %s', (who[1],))['total']) if who else 0


def cart_json():
    cart_id = find_cart()
    lines = cart_lines(cart_id) if cart_id else []
    errors = inventario.problemas(lines, cart_id)
    sizes = inventario.consultar([line['product_id'] for line in lines], cart_id)
    left = {size['id']: size['available'] for group in sizes.values() for size in group}
    items = [{'productId': line['product_id'], 'variantId': line['variant_id'], 'size': line['size'], 'qty': line['qty'],
              'name': line['name'], 'slug': line['slug'], 'image': line['image'], 'price': line['price'], 'stock': left[line['variant_id']],
              'sizes': [{'id': size['id'], 'size': size['size'], 'stock': size['available']} for size in sizes[line['product_id']]],
              'subtotal': line['price'] * line['qty'], 'available': line['variant_id'] not in errors,
              'message': errors[line['variant_id']].message if line['variant_id'] in errors else None} for line in lines]
    total, units = sum(item['subtotal'] for item in items), sum(item['qty'] for item in items)
    message = inventario.DemasiadasUnidades(units).message if units > inventario.MAXIMO_POR_PEDIDO else None
    return {'items': items, 'count': units, 'subtotal': total, **envio.calcular(total), 'message': message,
            'ready': bool(items) and not message and all(item['available'] for item in items)}


def answer(status=200):
    """El carrito al día. Con ?html=1 trae también las líneas dibujadas, iguales en el panel y en la página."""
    cart = cart_json()
    if request.args.get('html'):
        cart['html'] = render_template('carrito_contenido.html', carrito=cart)
    return jsonify(cart), status


def save_line(cart_id, variant_id, qty):
    run('INSERT INTO cart_lines (cart_id,variant_id,qty) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE qty = %s', (cart_id, variant_id, qty, qty))


def touch(cart_id):
    """Cada cambio alarga la vida del carrito de invitado, en la base y en el navegador."""
    run('UPDATE carts SET updated_at = %s WHERE id = %s', (inventario.ahora(), cart_id))
    if not current_user():
        g.guest_token = guest_token()


@retry_deadlock
def set_quantity(data, add):
    product_id, size = text(data.get('productId'), 36), text(data.get('size'), 12) or 'Única'
    if data.get('variantId'):
        known = fetch_one('SELECT product_id, size FROM variants WHERE id = %s', (text(data['variantId'], 36),))
        product_id, size = (known['product_id'], known['size']) if known else ('', '')
    qty = whole_number(data.get('qty', 1), 1, MAX_QTY)
    if qty is None:
        raise ApiError('Ingresa una cantidad válida.')
    with transaction():
        product = fetch_one('SELECT id, name FROM products WHERE id = %s AND published = 1', (product_id,))
        if not product:
            raise ApiError('No encontramos esta pieza.', 404)
        variant = fetch_one('SELECT id, size FROM variants WHERE product_id = %s AND size = %s', (product_id, size))
        if not variant:
            raise ApiError('Elige una de las tallas disponibles.')
        cart_id = lock_cart()
        lines = {line['variant_id']: line for line in cart_lines(cart_id) if line['product_id'] == product_id}
        current = lines[variant['id']]['qty'] if variant['id'] in lines else 0
        if not add and not current:
            raise ApiError('Esa pieza ya no está en tu carrito.', 404)
        target = min(current + qty, MAX_QTY) if add else qty
        # Siempre se permite reducir, aunque el inventario haya bajado después.
        if target >= current:
            lines[variant['id']] = {'variant_id': variant['id'], 'product_id': product_id, 'name': product['name'],
                                    'size': variant['size'], 'qty': target}
            error = inventario.problemas(list(lines.values()), cart_id).get(variant['id'])
            if error:
                raise error
        save_line(cart_id, variant['id'], target)
        touch(cart_id)
    if g.pop('new_guest', False):
        delete_old_guests()


@retry_deadlock
def change_size(old_id, new_id):
    """Pasa las unidades de una talla a otra de la misma prenda. Si no alcanzan, no cambia nada."""
    with transaction():
        cart_id = lock_cart()
        lines = {line['variant_id']: line for line in cart_lines(cart_id)}
        old = lines.get(old_id)
        new = old and fetch_one('SELECT id, size FROM variants WHERE id = %s AND product_id = %s', (new_id, old['product_id']))
        if not new:
            raise ApiError('Esa talla ya no está disponible.', 404)
        if new_id == old_id:
            return
        qty = min(old['qty'] + (lines[new_id]['qty'] if new_id in lines else 0), MAX_QTY)
        rest = [line for line in lines.values() if line['variant_id'] not in (old_id, new_id)]
        error = inventario.problemas([*rest, {**old, 'variant_id': new_id, 'size': new['size'], 'qty': qty}], cart_id).get(new_id)
        if error:
            raise error
        run('DELETE FROM cart_lines WHERE cart_id = %s AND variant_id = %s', (cart_id, new_id))
        run('UPDATE cart_lines SET variant_id = %s, qty = %s WHERE cart_id = %s AND variant_id = %s', (new_id, qty, cart_id, old_id))
        touch(cart_id)


@retry_deadlock
def fusionar(user_id):
    """Une el carrito de invitado al de la cuenta y devuelve en palabras lo que no cupo."""
    token, notices = request.cookies.get(COOKIE), []
    if not token:
        return notices
    olvidar_invitado()
    with transaction():
        guest = fetch_one('SELECT id FROM carts WHERE guest_hash = %s FOR UPDATE', (token_hash(token),))
        if not guest:
            return notices
        cart_id = lock_cart_of('user_id', user_id)
        # Con el pedido por pagar pasa también su reserva: no debe contar contra su propio dueño.
        run("UPDATE orders SET cart_id = %s WHERE cart_id = %s AND (status = 'PENDIENTE' OR inventory = 'RESERVADO')", (cart_id, guest['id']))
        merged = {line['variant_id']: line for line in cart_lines(cart_id)}
        incoming = cart_lines(guest['id'])
        ids = [line['product_id'] for line in incoming]
        sales = inventario.ventas(ids)
        left = {size['id']: size['available'] for group in inventario.consultar(ids, cart_id).values() for size in group}
        for line in incoming:
            variant_id, sale = line['variant_id'], sales[line['product_id']]
            had = merged[variant_id]['qty'] if variant_id in merged else 0
            room = min(left[variant_id], MAX_QTY) - had if sale['published'] and not sale['opens_at'] else 0
            if sale['in_drop']:
                room = min(room, inventario.MAXIMO_EN_DROP - sum(
                    other['qty'] for other in merged.values() if other['product_id'] == line['product_id']))
            qty = had + max(0, min(line['qty'], room))
            if qty:
                merged[variant_id] = {**line, 'qty': qty}
                save_line(cart_id, variant_id, qty)
            if qty < had + line['qty']:
                piece = f"{line['name']}, talla {line['size']}"
                notices.append(f"{piece}: tu carrito quedó con {qty} porque no puedes llevar más." if qty else
                               f'{piece}: ya no está disponible y no pasó a tu carrito.')
        run('DELETE FROM carts WHERE id = %s', (guest['id'],))
    return notices


@bp.get('')
def show_cart():
    return answer()


@bp.post('')
def add_item():
    set_quantity(json_body(), add=True)
    return answer(201)


@bp.patch('')
def change_item():
    data = json_body()
    if data.get('newVariantId'):
        change_size(text(data.get('variantId'), 36), text(data['newVariantId'], 36))
    else:
        set_quantity(data, add=False)
    return answer()


@bp.delete('')
def remove_item():
    data, cart_id = json_body(), find_cart()
    if data.get('variantId'):
        run('DELETE FROM cart_lines WHERE cart_id = %s AND variant_id = %s', (cart_id, text(data['variantId'], 36)))
    else:
        run('DELETE l FROM cart_lines l JOIN variants v ON v.id = l.variant_id WHERE l.cart_id = %s AND v.product_id = %s AND v.size = %s',
            (cart_id, text(data.get('productId'), 36), text(data.get('size'), 12)))
    return answer()
