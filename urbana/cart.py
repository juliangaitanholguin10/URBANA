import json

from flask import Blueprint, jsonify

from .db import fetch_all, fetch_one, run, transaction
from .security import ApiError, current_user, json_body, login_required, text, whole_number

bp = Blueprint('cart', __name__, url_prefix='/api/cart')
LOGIN = 'Inicia sesión para agregar productos al carrito.'
MAX_QTY = 1000


def cart_lines(user_id, lock=False):
    """Líneas del carrito con el precio y las unidades que hay ahora en MySQL."""
    # El orden por producto evita bloqueos cruzados entre compras simultáneas.
    order = 'p.id, c.size FOR UPDATE' if lock else 'c.added_at, p.id, c.size'
    return fetch_all('SELECT c.product_id, c.size, c.qty, p.name, p.image, p.price, p.stock FROM cart_items c '
                     f'JOIN products p ON p.id = c.product_id WHERE c.user_id = %s ORDER BY {order}', (user_id,))


def cart_json(user_id):
    lines = cart_lines(user_id)
    wanted = {}
    for line in lines:
        wanted[line['product_id']] = wanted.get(line['product_id'], 0) + line['qty']
    items = [{'productId': line['product_id'], 'size': line['size'], 'qty': line['qty'], 'name': line['name'],
              'image': line['image'], 'price': line['price'], 'stock': line['stock'],
              'subtotal': line['price'] * line['qty'], 'available': wanted[line['product_id']] <= line['stock']}
             for line in lines]
    total = sum(item['subtotal'] for item in items)
    return {'items': items, 'count': sum(item['qty'] for item in items), 'subtotal': total, 'total': total}


def set_quantity(user_id, data, add):
    product_id, size = text(data.get('productId'), 36), text(data.get('size'), 12) or 'Única'
    qty = whole_number(data.get('qty', 1), 1, MAX_QTY)
    if qty is None:
        raise ApiError('Ingresa una cantidad válida.')
    with transaction():
        product = fetch_one('SELECT stock, sizes FROM products WHERE id = %s FOR UPDATE', (product_id,))
        if not product:
            raise ApiError('No encontramos esta pieza.', 404)
        if size not in (json.loads(product['sizes']) or ['Única']):
            raise ApiError('Elige una de las tallas disponibles.')
        rows = fetch_all('SELECT size, qty FROM cart_items WHERE user_id = %s AND product_id = %s', (user_id, product_id))
        current = {row['size']: row['qty'] for row in rows}
        if not add and size not in current:
            raise ApiError('Esa pieza ya no está en tu carrito.', 404)
        target = current.get(size, 0) + qty if add else qty
        others = sum(count for other, count in current.items() if other != size)
        if product['stock'] == 0:
            raise ApiError('Esta pieza está agotada.', 409)
        # Siempre se permite reducir, aunque el inventario haya bajado después.
        if others + target > product['stock'] and target >= current.get(size, 0):
            raise ApiError(f"Solo hay {product['stock']} unidades disponibles.", 409)
        run('INSERT INTO cart_items (user_id,product_id,size,qty) VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE qty=%s',
            (user_id, product_id, size, target, target))


@bp.get('')
@login_required('Inicia sesión para ver tu carrito.')
def show_cart():
    return jsonify(cart_json(current_user()['id']))


@bp.post('')
@login_required(LOGIN)
def add_item():
    set_quantity(current_user()['id'], json_body(), add=True)
    return jsonify(cart_json(current_user()['id'])), 201


@bp.patch('')
@login_required(LOGIN)
def change_item():
    set_quantity(current_user()['id'], json_body(), add=False)
    return jsonify(cart_json(current_user()['id']))


@bp.delete('')
@login_required(LOGIN)
def remove_item():
    data = json_body()
    run('DELETE FROM cart_items WHERE user_id=%s AND product_id=%s AND size=%s',
        (current_user()['id'], text(data.get('productId'), 36), text(data.get('size'), 12)))
    return jsonify(cart_json(current_user()['id']))
