import re
import secrets

from flask import Blueprint, current_app, jsonify, request

from . import wompi
from .cart import cart_lines
from .db import fetch_all, fetch_one, run, transaction
from .security import ApiError, current_user, json_body, login_required, owner_required, text

bp = Blueprint('orders', __name__, url_prefix='/api')
CURRENCY = 'COP'
ORDER_STATUS = {'APPROVED': 'PAGADO', 'DECLINED': 'RECHAZADO', 'VOIDED': 'ANULADO', 'ERROR': 'ERROR'}
# Una transacción solo avanza: un aviso atrasado no puede deshacer uno posterior.
STAGE = {'PENDING': 0, 'APPROVED': 1, 'DECLINED': 1, 'ERROR': 1, 'VOIDED': 2}


def order_json(order, items, owner=False):
    data = {
        'reference': order['reference'], 'status': order['status'], 'total': order['amount_in_cents'] // 100,
        'createdAt': f"{order['created_at']:%Y-%m-%dT%H:%M:%SZ}",
        'items': [{'name': i['name'], 'image': i['image'], 'size': i['size'], 'qty': i['qty'],
                   'price': i['unit_price'], 'subtotal': i['unit_price'] * i['qty']} for i in items],
    }
    if owner:
        data.update(inventory=order['inventory'], transactionId=order['paid_transaction_id'], customer={
            'email': order['email'], 'name': order['ship_name'], 'phone': order['ship_phone'],
            'address': order['ship_address'], 'city': order['ship_city']})
    return data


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
    config, user, data = current_app.config, current_user(), json_body()
    if not wompi.is_configured(config):
        raise ApiError('Los pagos en línea todavía no están configurados.', 503)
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
    checkout = {
        'publicKey': config['WOMPI_PUBLIC_KEY'], 'currency': CURRENCY, 'amountInCents': amount, 'reference': reference,
        'signature': wompi.integrity_signature(reference, amount, CURRENCY, config['WOMPI_INTEGRITY_SECRET']),
        'email': user['email'], 'redirectUrl': f"{config['PUBLIC_URL']}/?pedido={reference}" if config['PUBLIC_URL'] else None,
    }
    return jsonify(order=with_items([own_order(reference)])[0], checkout=checkout), 201


@bp.get('/orders')
@login_required('Inicia sesión para ver tus pedidos.')
def my_orders():
    return jsonify(with_items(fetch_all('SELECT * FROM orders WHERE user_id = %s ORDER BY id DESC LIMIT 50', (current_user()['id'],))))


@bp.get('/orders/<reference>')
@login_required('Inicia sesión para ver tus pedidos.')
def show_order(reference):
    return jsonify(with_items([own_order(reference)])[0])


@bp.post('/orders/<reference>/verify')
@login_required('Inicia sesión para ver tus pedidos.')
def verify_order(reference):
    """Respaldo del webhook: pregunta el estado a Wompi, nunca confía en el navegador."""
    order = own_order(reference)
    transaction_id = text(json_body().get('transactionId'), 100)
    if order['status'] == 'PENDIENTE' and transaction_id:
        payment = wompi.fetch_transaction(transaction_id, current_app.config['WOMPI_ENV'])
        if payment and payment.get('reference') == reference:
            apply_payment(payment)
    return show_order(reference)


@bp.get('/owner/orders')
@owner_required
def owner_orders():
    return jsonify(with_items(fetch_all('SELECT o.*, u.email FROM orders o JOIN users u ON u.id = o.user_id '
                                        'ORDER BY o.id DESC LIMIT 500'), owner=True))


@bp.post('/webhooks/wompi')
def wompi_webhook():
    secret = current_app.config['WOMPI_EVENTS_SECRET']
    if not secret:
        raise ApiError('El webhook de Wompi no está configurado.', 503)
    event = json_body()
    if not wompi.event_is_authentic(event, secret, request.headers.get('X-Event-Checksum')):
        current_app.logger.warning('Evento de Wompi rechazado: firma inválida.')
        raise ApiError('Firma inválida.', 403)
    result = apply_payment(event['data']['transaction']) if event.get('event') == 'transaction.updated' else 'ignorado'
    # Wompi reintenta si no recibe 200, así que también se confirma lo que no aplica.
    return jsonify(result=result)


def apply_payment(payment):
    """Aplica una transacción ya verificada. Repetirla no cambia nada."""
    log = current_app.logger
    payment_id, status, reference = payment.get('id'), payment.get('status'), payment.get('reference')
    amount, currency = payment.get('amount_in_cents'), payment.get('currency')
    if status not in STAGE or not payment_id or not reference:
        log.warning('Pago de Wompi con datos incompletos o estado desconocido: %s %s', payment_id, status)
        return 'ignorado'
    with transaction():
        # El bloqueo de la fila pone en fila los avisos simultáneos del mismo pedido.
        order = fetch_one('SELECT * FROM orders WHERE reference = %s FOR UPDATE', (str(reference),))
        if not order:
            log.warning('Pago %s para una referencia desconocida: %s', payment_id, reference)
            return 'ignorado'
        if amount != order['amount_in_cents'] or currency != order['currency']:
            log.error('Pago %s no coincide con el pedido %s: %s %s', payment_id, reference, amount, currency)
            return 'ignorado'
        known = fetch_one('SELECT status, order_id FROM payment_transactions WHERE id = %s', (payment_id,))
        if known and (known['order_id'] != order['id'] or STAGE[status] <= STAGE[known['status']]):
            return 'repetido'
        run('INSERT INTO payment_transactions (id,order_id,status,amount_in_cents,currency,payment_method) VALUES (%s,%s,%s,%s,%s,%s) '
            'ON DUPLICATE KEY UPDATE status=%s',
            (payment_id, order['id'], status, amount, currency, text(payment.get('payment_method_type'), 40), status))
        if status == 'PENDING':
            return 'aplicado'
        if status == 'APPROVED':
            if order['paid_transaction_id']:
                log.error('El pedido %s recibió un segundo pago aprobado: %s. Requiere devolución.', reference, payment_id)
                return 'aplicado'
            inventory = 'DESCONTADO' if discount_stock(order['id']) else 'FALTANTE'
            if inventory == 'FALTANTE':
                log.error('Pedido %s pagado sin unidades suficientes. Requiere atención.', reference)
            run('UPDATE orders SET status=%s, inventory=%s, paid_transaction_id=%s WHERE id=%s',
                ('PAGADO', inventory, payment_id, order['id']))
            remove_from_cart(order)
            return 'aplicado'
        if order['paid_transaction_id'] == payment_id:  # Anulación del pago que confirmó el pedido.
            if order['inventory'] == 'DESCONTADO':
                run('UPDATE products p JOIN (SELECT product_id, SUM(qty) AS qty FROM order_items WHERE order_id = %s '
                    'AND product_id IS NOT NULL GROUP BY product_id) i ON i.product_id = p.id SET p.stock = p.stock + i.qty', (order['id'],))
                run("UPDATE orders SET inventory='DEVUELTO' WHERE id=%s", (order['id'],))
            run("UPDATE orders SET status='ANULADO' WHERE id=%s", (order['id'],))
        elif not order['paid_transaction_id']:
            run('UPDATE orders SET status=%s WHERE id=%s', (ORDER_STATUS[status], order['id']))
        return 'aplicado'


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
