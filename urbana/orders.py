import re
import secrets

from flask import Blueprint, current_app, jsonify

from .cart import cart_lines
from .db import fetch_all, fetch_one, run, transaction
from .security import ApiError, current_user, json_body, login_required, owner_required, text

bp = Blueprint('orders', __name__, url_prefix='/api')
CURRENCY = 'COP'
ORDER_STATUS = {'APPROVED': 'PAGADO', 'DECLINED': 'RECHAZADO', 'VOIDED': 'ANULADO', 'ERROR': 'ERROR'}
# Un pago solo avanza: repetir un resultado o enviar otro después no lo cambia,
# salvo la anulación.
STAGE = {'APPROVED': 1, 'DECLINED': 1, 'ERROR': 1, 'VOIDED': 2}


def order_json(order, items, owner=False):
    data = {
        'reference': order['reference'], 'status': order['status'],
        'simulated': (order['paid_transaction_id'] or '').startswith('SIM-'), 'total': order['amount_in_cents'] // 100,
        'createdAt': f"{order['created_at']:%Y-%m-%dT%H:%M:%SZ}",
        'items': [{'name': i['name'], 'image': i['image'], 'size': i['size'], 'qty': i['qty'],
                   'price': i['unit_price'], 'subtotal': i['unit_price'] * i['qty']} for i in items],
    }
    if owner:
        data.update(inventory=order['inventory'], customer={
            'email': order['email'], 'name': order['ship_name'], 'phone': order['ship_phone'],
            'address': order['ship_address'], 'city': order['ship_city']})
    return data


def require_payments():
    if not current_app.config['SIMULATED_PAYMENTS']:
        raise ApiError('Los pagos en línea todavía no están disponibles.', 503)


def with_items(orders, owner=False):
    if not orders:
        return []
    marks = ','.join(['%s'] * len(orders))
    items = {}
    for item in fetch_all(f'SELECT * FROM order_items WHERE order_id IN ({marks}) ORDER BY id', [o['id'] for o in orders]):
        items.setdefault(item['order_id'], []).append(item)
    return [order_json(order, items.get(order['id'], []), owner) for order in orders]


def own_order(reference):
    order = fetch_one('SELECT * FROM orders WHERE reference = %s AND user_id = %s', (reference, current_user()['id']))
    if not order:
        raise ApiError('No encontramos ese pedido.', 404)
    return order


@bp.post('/orders')
@login_required('Inicia sesión para finalizar tu compra.')
def create_order():
    require_payments()
    user, data = current_user(), json_body()
    name, phone = text(data.get('name'), 80), re.sub(r'[\s()-]', '', text(data.get('phone'), 30))
    address, city = text(data.get('address'), 200), text(data.get('city'), 80)
    if not name or not re.fullmatch(r'\+?\d{7,15}', phone) or not address or not city:
        raise ApiError('Completa el nombre, un teléfono válido, la dirección y la ciudad de entrega.')
    reference = f'URB-{secrets.token_hex(10).upper()}'
    with transaction():
        lines = cart_lines(user['id'], lock=True)
        if not lines:
            raise ApiError('Tu carrito está vacío.')
        wanted = {}
        for line in lines:
            wanted[line['product_id']] = wanted.get(line['product_id'], 0) + line['qty']
        for line in lines:
            if wanted[line['product_id']] > line['stock']:
                raise ApiError(f"Solo hay {line['stock']} unidades de {line['name']}. Ajusta tu carrito.", 409)
        amount = sum(line['price'] * line['qty'] for line in lines) * 100
        order_id = run('INSERT INTO orders (reference,user_id,amount_in_cents,currency,ship_name,ship_phone,ship_address,ship_city) '
                       'VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                       (reference, user['id'], amount, CURRENCY, name, phone, address, city)).lastrowid
        for line in lines:
            run('INSERT INTO order_items (order_id,product_id,name,image,size,unit_price,qty) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                (order_id, line['product_id'], line['name'], line['image'], line['size'], line['price'], line['qty']))
    return jsonify(with_items([own_order(reference)])[0]), 201


@bp.get('/orders')
@login_required('Inicia sesión para ver tus pedidos.')
def my_orders():
    return jsonify(with_items(fetch_all('SELECT * FROM orders WHERE user_id = %s ORDER BY id DESC LIMIT 50', (current_user()['id'],))))


@bp.get('/orders/<reference>')
@login_required('Inicia sesión para ver tus pedidos.')
def show_order(reference):
    return jsonify(with_items([own_order(reference)])[0])


@bp.post('/orders/<reference>/simulated-payment')
@login_required('Inicia sesión para ver tus pedidos.')
def simulate_payment(reference):
    """Aplica al pedido el resultado elegido por el cliente. No cobra ni contacta a un banco."""
    require_payments()
    order, status = own_order(reference), json_body().get('result')
    if status not in ORDER_STATUS:
        raise ApiError('Elige un resultado válido para el pago simulado.')
    # Un solo identificador por pedido: un doble clic no lo paga dos veces.
    apply_payment(order['id'], f'SIM-{reference}', status, 'SIMULADO')
    return show_order(reference)


@bp.get('/owner/orders')
@owner_required
def owner_orders():
    return jsonify(with_items(fetch_all('SELECT o.*, u.email FROM orders o JOIN users u ON u.id = o.user_id '
                                        'ORDER BY o.id DESC LIMIT 500'), owner=True))


def apply_payment(order_id, payment_id, status, method):
    """Registra el resultado de un pago. Repetirlo no cambia nada."""
    with transaction():
        # El bloqueo de la fila pone en orden los resultados simultáneos del mismo pedido.
        order = fetch_one('SELECT * FROM orders WHERE id = %s FOR UPDATE', (order_id,))
        known = fetch_one('SELECT status FROM payment_transactions WHERE id = %s', (payment_id,))
        if known and STAGE[status] <= STAGE[known['status']]:
            return
        run('INSERT INTO payment_transactions (id,order_id,status,amount_in_cents,currency,payment_method) VALUES (%s,%s,%s,%s,%s,%s) '
            'ON DUPLICATE KEY UPDATE status=%s',
            (payment_id, order_id, status, order['amount_in_cents'], order['currency'], method, status))
        if status == 'APPROVED':
            inventory = 'DESCONTADO' if discount_stock(order_id) else 'FALTANTE'
            if inventory == 'FALTANTE':
                current_app.logger.error('Pedido %s pagado sin unidades suficientes. Requiere atención.', order['reference'])
            run('UPDATE orders SET status=%s, inventory=%s, paid_transaction_id=%s WHERE id=%s',
                ('PAGADO', inventory, payment_id, order_id))
            remove_from_cart(order)
            return
        if order['inventory'] == 'DESCONTADO':  # Anulación de un pedido ya pagado.
            run('UPDATE products p JOIN (SELECT product_id, SUM(qty) AS qty FROM order_items WHERE order_id = %s '
                'AND product_id IS NOT NULL GROUP BY product_id) i ON i.product_id = p.id SET p.stock = p.stock + i.qty', (order_id,))
            run("UPDATE orders SET inventory='DEVUELTO' WHERE id=%s", (order_id,))
        run('UPDATE orders SET status=%s WHERE id=%s', (ORDER_STATUS[status], order_id))


def discount_stock(order_id):
    """Descuenta todo el pedido o nada. Devuelve False si falta alguna unidad."""
    items = fetch_all('SELECT product_id, SUM(qty) AS qty FROM order_items WHERE order_id = %s '
                      'GROUP BY product_id ORDER BY product_id', (order_id,))
    for item in items:
        product = item['product_id'] and fetch_one('SELECT stock FROM products WHERE id = %s FOR UPDATE', (item['product_id'],))
        if not product or product['stock'] < item['qty']:
            return False
    for item in items:
        run('UPDATE products SET stock = stock - %s WHERE id = %s', (item['qty'], item['product_id']))
    return True


def remove_from_cart(order):
    """Quita lo comprado y conserva lo que el cliente haya agregado después."""
    for item in fetch_all('SELECT product_id, size, qty FROM order_items WHERE order_id = %s', (order['id'],)):
        key = (order['user_id'], item['product_id'], item['size'])
        run('DELETE FROM cart_items WHERE user_id=%s AND product_id=%s AND size=%s AND qty <= %s', (*key, item['qty']))
        run('UPDATE cart_items SET qty = qty - %s WHERE user_id=%s AND product_id=%s AND size=%s', (item['qty'], *key))
