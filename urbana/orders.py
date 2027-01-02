import hashlib
import hmac
import re
import secrets
import threading
from datetime import timedelta

from flask import Blueprint, current_app, jsonify

from . import correo, envio, inventario, politicas, wompi
from .cart import cart_lines, find_cart, lock_cart
from .db import en_fila, fetch_all, fetch_one, retry_deadlock, run, transaction
from .security import EMAIL, ApiError, client_ip, current_user, json_body, login_required, text, token_hash

bp = Blueprint('orders', __name__, url_prefix='/api')
CURRENCY = 'COP'
ORDER_STATUS = {'APPROVED': 'PAGADO', 'DECLINED': 'RECHAZADO', 'VOIDED': 'ANULADO', 'ERROR': 'ERROR'}
# Un pago solo avanza: un aviso repetido o atrasado no lo cambia.
STAGE = {'PENDING': 0, 'DECLINED': 1, 'ERROR': 1, 'APPROVED': 2, 'VOIDED': 3}
# Estados en los que todavía puede llegar un pago con la misma referencia.
ABIERTOS = ('PENDIENTE', 'RECHAZADO', 'ERROR')
EN_CURSO = "status IN ('PENDING','APPROVED') AND resolved_at IS NULL"
VIGENCIA = timedelta(hours=24)
MINIMO_PARA_PAGAR = timedelta(minutes=5)
# Si Wompi se demora, quienes esperan su resultado no deben ocupar todos los hilos de la tienda.
CONSULTAS = threading.BoundedSemaphore(4)
PAUSA = timedelta(seconds=30)
REQUEST_KEY = re.compile(r'[A-Za-z0-9_-]{16,64}')


def order_json(order, items, payments, owner=False):
    data = {
        'reference': order['reference'], 'status': order['status'],
        # Hay un pago sin resultado final, o uno que la tienda debe revisar.
        'paying': order['status'] == 'PENDIENTE' and any(p['status'] in ('PENDING', 'APPROVED') and not p['resolved_at'] for p in payments),
        'missing': order['inventory'] == 'FALTANTE',
        'simulated': (order['paid_transaction_id'] or '').startswith('SIM-'), 'total': order['amount_in_cents'] // 100,
        'subtotal': (order['amount_in_cents'] - (order['shipping_in_cents'] or 0)) // 100,
        'shipping': None if order['shipping_in_cents'] is None else order['shipping_in_cents'] // 100,
        'createdAt': f"{order['created_at']:%Y-%m-%dT%H:%M:%SZ}",
        'reservedUntil': f"{order['reserved_until']:%Y-%m-%dT%H:%M:%SZ}" if order['inventory'] == 'RESERVADO' else None,
        'items': [{'name': i['name'], 'image': i['image'], 'size': i['size'], 'qty': i['qty'],
                   'price': i['unit_price'], 'subtotal': i['unit_price'] * i['qty'],
                   'missing': i['qty'] - i['taken'] if order['inventory'] == 'FALTANTE' else 0} for i in items],
    }
    if owner:
        data.update(inventory=order['inventory'], payments=payments, customer={
            'email': order['email'], 'name': order['ship_name'], 'phone': order['ship_phone'],
            'address': order['ship_address'], 'city': order['ship_city']})
    return data


def pagos_abiertos():
    """Con dinero real hace falta la tarifa de envío: sin ella cada pedido se cobraría de menos."""
    return current_app.config['SIMULATED_PAYMENTS'] or bool(current_app.config['WOMPI_PUBLIC_KEY'] and envio.tarifa())


def require_payments():
    if not pagos_abiertos():
        raise ApiError('Los pagos en línea todavía no están disponibles.', 503)


def with_items(orders, owner=False):
    if not orders:
        return []
    marks = ','.join(['%s'] * len(orders))
    items, payments, ids = {}, {}, [o['id'] for o in orders]
    for item in fetch_all(f'SELECT * FROM order_items WHERE order_id IN ({marks}) ORDER BY id', ids):
        items.setdefault(item['order_id'], []).append(item)
    for payment in fetch_all(f'SELECT * FROM payment_transactions WHERE order_id IN ({marks}) ORDER BY created_at, id', ids):
        payments.setdefault(payment['order_id'], []).append(payment)
    return [order_json(order, items.get(order['id'], []), payments.get(order['id'], []), owner) for order in orders]


def own_order(reference, key=None):
    """El pedido, solo para su cuenta o para quien tiene la clave de su enlace privado."""
    order, user = fetch_one('SELECT * FROM orders WHERE reference = %s', (reference,)), current_user()
    mine = order and user and order['user_id'] == user['id']
    if not mine and not (order and key and order['access_hash'] and hmac.compare_digest(token_hash(str(key)), order['access_hash'])):
        raise ApiError('No encontramos ese pedido.', 404)
    return order


def access_key(request_key, reference):
    """Clave del enlace privado. Sale de la solicitud, así que repetirla entrega el mismo enlace; en la base solo queda su hash."""
    return hmac.new(request_key.encode(), reference.encode(), hashlib.sha256).hexdigest()


def enlazar_pedido(user_id, reference, key):
    """Guarda en la cuenta un pedido hecho sin ella. Devuelve si lo encontró sin dueño."""
    if not isinstance(reference, str) or not isinstance(key, str):
        return False
    return bool(run('UPDATE orders SET user_id = %s WHERE reference = %s AND access_hash = %s AND user_id IS NULL',
                    (user_id, reference, token_hash(key))).rowcount)


@bp.post('/orders')
def create_order():
    require_payments()
    user, data = current_user(), json_body()
    name, phone = text(data.get('name'), 80), re.sub(r'[\s()-]', '', text(data.get('phone'), 30))
    address, city = text(data.get('address'), 200), text(data.get('city'), 80)
    if not name or not re.fullmatch(r'\+?\d{7,15}', phone) or not address or not city:
        raise ApiError('Completa el nombre, un teléfono válido, la dirección y la ciudad de entrega.')
    email = user['email'] if user else text(data.get('email'), 254).lower()
    if not EMAIL.match(email):
        raise ApiError('Escribe un correo válido.')
    accepted = politicas.exigir_autorizacion(data.get('privacy'))
    key = data.get('requestKey')
    if key is not None and not (isinstance(key, str) and REQUEST_KEY.fullmatch(key)):
        raise ApiError('No pudimos identificar la solicitud. Recarga la página y vuelve a intentarlo.')
    earlier = pago_anterior(user)
    if earlier:
        return jsonify(url=earlier)
    key = key or secrets.token_urlsafe(32)
    reference, created = place_order(user, {'email': email, 'name': name, 'phone': phone, 'address': address, 'city': city}, key, accepted)
    access = access_key(key, reference)
    order = with_items([own_order(reference, access)])[0]
    return jsonify(**order, url=f'/pedido/{reference}/{access}'), 201 if created else 200


def pago_anterior(user):
    """Si el cliente ya salió a pagar otro pedido, confirma primero cómo terminó. Devuelve a dónde ir si se pagó o sigue en proceso."""
    order = fetch_one("SELECT * FROM orders WHERE status = 'PENDIENTE' AND checkout_at IS NOT NULL AND (cart_id = %s OR user_id = %s) ORDER BY id DESC LIMIT 1",
                      (find_cart(), user and user['id']))
    if not order:
        return None
    actualizar(order)
    order = fetch_one('SELECT * FROM orders WHERE id = %s', (order['id'],))
    if order['status'] == 'PAGADO' or (order['reserved_until'] > inventario.ahora() and with_items([order])[0]['paying']):
        return f"/pedido/{order['reference']}" if user and order['user_id'] == user['id'] else '/pago/regreso'
    return None


@retry_deadlock
def place_order(user, shipping, key, accepted=None):
    """Aparta el carrito en un pedido nuevo. Repetir la misma clave devuelve el pedido ya creado."""
    user_id, request_hash, ip = user and user['id'], token_hash(key), client_ip()
    with en_fila(f'urbana_reserva_{ip}'), transaction():
        if not find_cart():
            raise ApiError('Tu carrito está vacío.')
        cart_id = lock_cart()
        known = fetch_one('SELECT reference FROM orders WHERE cart_id = %s AND request_key = %s', (cart_id, request_hash))
        if known:
            return known['reference'], False
        lines = cart_lines(cart_id)
        if not lines:
            raise ApiError('Tu carrito está vacío.')
        # Un solo pedido por pagar a la vez: el anterior suelta sus unidades y ya no se puede pagar.
        if fetch_one(f"SELECT id FROM orders WHERE status = 'PENDIENTE' AND reserved_until > %s AND (cart_id = %s OR user_id = %s) "
                     f'AND id IN (SELECT order_id FROM payment_transactions WHERE {EN_CURSO}) LIMIT 1', (inventario.ahora(), cart_id, user_id)):
            raise ApiError('Tu pago anterior sigue en proceso. Espera el resultado antes de hacer otro pedido.', 409)
        run("UPDATE orders SET status = IF(status = 'PENDIENTE', 'ANULADO', status), inventory = 'LIBERADO', reserved_ip = NULL "
            "WHERE (status = 'PENDIENTE' OR inventory = 'RESERVADO') AND (cart_id = %s OR user_id = %s)", (cart_id, user_id))
        inventario.limitar(lines, ip)
        reserved_until = inventario.apartar(lines, cart_id)
        cost = envio.calcular(sum(line['price'] * line['qty'] for line in lines))
        reference = f'URB-{secrets.token_hex(10).upper()}'
        order_id = run('INSERT INTO orders (reference,user_id,cart_id,email,access_hash,request_key,inventory,reserved_until,reserved_ip,shipping_in_cents,amount_in_cents,currency,'
                       'ship_name,ship_phone,ship_address,ship_city) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                       (reference, user_id, cart_id, shipping['email'], token_hash(access_key(key, reference)), request_hash, 'RESERVADO', reserved_until, ip,
                        None if cost['shipping'] is None else cost['shipping'] * 100, cost['total'] * 100, CURRENCY,
                        shipping['name'], shipping['phone'], shipping['address'], shipping['city'])).lastrowid
        politicas.guardar_autorizacion(accepted, 'compra', shipping['email'], user_id, order_id)
        for line in lines:
            run('INSERT INTO order_items (order_id,product_id,variant_id,name,image,size,unit_price,qty) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                (order_id, line['product_id'], line['variant_id'], line['name'], line['image'], line['size'], line['price'], line['qty']))
    current_app.logger.info('Reserva creada: pedido=%s unidades=%s', reference, sum(line['qty'] for line in lines))
    return reference, True


@bp.post('/orders/<reference>/account')
@login_required('Inicia sesión para guardar tu pedido.')
def save_in_account(reference):
    if not enlazar_pedido(current_user()['id'], reference, json_body().get('key')):
        raise ApiError('Este pedido ya está guardado en una cuenta.', 409)
    return jsonify(ok=True)


@bp.post('/orders/<reference>/simulated-payment')
def simulate_payment(reference):
    """Aplica al pedido el resultado elegido por el cliente. No cobra ni contacta a un banco."""
    if not current_app.config['SIMULATED_PAYMENTS']:
        raise ApiError('Los pagos simulados están apagados.', 503)
    data = json_body()
    order, status = own_order(reference, data.get('key')), data.get('result')
    if status not in ORDER_STATUS:
        raise ApiError('Elige un resultado válido para el pago simulado.')
    # Un solo identificador por pedido: un doble clic no lo paga dos veces.
    payment_id = f'SIM-{reference}'
    if not fetch_one('SELECT id FROM payment_transactions WHERE id = %s', (payment_id,)):
        order, _ = abrir_pago(order['id'])
        if order['status'] != 'PENDIENTE' and not fetch_one('SELECT id FROM payment_transactions WHERE id = %s', (payment_id,)):
            raise ApiError('Este pedido fue reemplazado por uno más reciente. No se hizo ningún cobro.', 409)
    apply_payment(order['id'], {'id': payment_id, 'status': status, 'method': 'SIMULADO', 'amount': order['amount_in_cents'], 'currency': order['currency']})
    return jsonify(with_items([own_order(reference, data.get('key'))])[0])


def bloquear_pedido(order_id):
    """Mismo orden de bloqueo que al crear el pedido: carrito, pedido y tallas."""
    cart_id = fetch_one('SELECT cart_id FROM orders WHERE id = %s', (order_id,))['cart_id']
    if cart_id:
        run('SELECT id FROM carts WHERE id = %s FOR UPDATE', (cart_id,))
    return fetch_one('SELECT * FROM orders WHERE id = %s FOR UPDATE', (order_id,))


@retry_deadlock
def abrir_pago(order_id, pasarela=False):
    """Deja el pedido listo para pagarse, con sus unidades apartadas. Devuelve el pedido y si se puede pagar ahora."""
    ip = client_ip()
    with en_fila(f'urbana_reserva_{ip}'), transaction():
        order, now = bloquear_pedido(order_id), inventario.ahora()
        if order['status'] != 'PENDIENTE' or fetch_one(f'SELECT id FROM payment_transactions WHERE order_id = %s AND {EN_CURSO}', (order_id,)):
            return order, False
        # Un pedido sin envío se hizo antes de definir la tarifa: cobrarlo sería cobrar de menos.
        if order['created_at'] < now - VIGENCIA or (pasarela and order['shipping_in_cents'] is None):
            raise ApiError('Este pedido venció. Haz uno nuevo desde tu carrito.', 409)
        expired = not order['reserved_until'] or order['reserved_until'] <= now
        if expired or order['reserved_until'] < now + MINIMO_PARA_PAGAR:
            lines = fetch_all('SELECT * FROM order_items WHERE order_id = %s', (order_id,))
            if expired:
                inventario.limitar(lines, ip)
            order['reserved_until'] = inventario.apartar(lines, order['cart_id'], order_id)
            run("UPDATE orders SET inventory = 'RESERVADO', reserved_until = %s, reserved_ip = %s WHERE id = %s", (order['reserved_until'], ip, order_id))
        if pasarela:
            run('UPDATE orders SET checkout_at = %s WHERE id = %s', (now, order_id))
        return order, True


def actualizar(order, espera=10):
    """Pregunta a Wompi por los pagos del pedido, como mucho una vez cada tantos segundos. Devuelve False si no respondió."""
    if not current_app.config['WOMPI_PRIVATE_KEY'] or not order['checkout_at']:
        return True
    now, shared = inventario.ahora(), current_app.extensions
    if shared.get('wompi_pausa', now) > now or not CONSULTAS.acquire(blocking=False):
        return False
    try:
        if not run('UPDATE orders SET payment_checked_at = %s WHERE id = %s AND (payment_checked_at IS NULL OR payment_checked_at <= %s)',
                   (now, order['id'], now - timedelta(seconds=espera))).rowcount:
            return True
        found = wompi.buscar(order['reference'])
    finally:
        CONSULTAS.release()
    if found is None:
        shared['wompi_pausa'] = now + PAUSA
    for transaction_data in found or []:
        registrar(transaction_data)
    return found is not None


def registrar(transaction_data):
    """Aplica un pago informado por Wompi al pedido de su referencia."""
    payment = wompi.leer(transaction_data)
    order = payment and fetch_one('SELECT id FROM orders WHERE reference = %s', (payment['reference'],))
    if not order:
        current_app.logger.warning('Pago de Wompi ignorado: %s', 'sin pedido en esta tienda' if payment else 'datos incompletos')
        return
    apply_payment(order['id'], payment)


def apply_payment(order_id, payment):
    """Registra el resultado de un pago. Repetirlo no cambia nada."""
    reference, issue = save_payment(order_id, payment)
    if reference:
        current_app.logger.info('Pago registrado: pedido=%s resultado=%s', reference, ORDER_STATUS.get(payment['status'], 'EN PROCESO'))
    if issue:
        current_app.logger.warning('Pago por resolver: pedido=%s motivo=%s', reference, issue)


@retry_deadlock
def save_payment(order_id, payment):
    """Devuelve la referencia del pedido y lo que el dueño deba resolver. Sin referencia, ese resultado ya estaba registrado."""
    payment_id, status = payment['id'], payment['status']
    with transaction():
        order, now, issue = bloquear_pedido(order_id), inventario.ahora(), None
        known = fetch_one('SELECT * FROM payment_transactions WHERE id = %s', (payment_id,))
        if known and (known['order_id'] != order_id or STAGE[status] <= STAGE[known['status']]):
            return None, None
        paid_by = order['paid_transaction_id']
        if status == 'APPROVED':
            # El dinero ya entró: nunca se rechaza. Lo que no cuadra queda para que el dueño lo resuelva.
            if (payment['amount'], payment['currency']) != (order['amount_in_cents'], order['currency']):
                issue = 'MONTO'
            elif paid_by:
                issue = 'DUPLICADO'
            else:
                issue = pagar(order, payment_id)
        elif status == 'VOIDED' and paid_by in (None, payment_id):
            inventory = 'LIBERADO'
            if order['inventory'] in ('DESCONTADO', 'FALTANTE'):
                inventario.devolver(order_id)
                inventory = 'DEVUELTO'
            # Sin pago previo, solo se cierra un pedido que seguía abierto.
            if paid_by or order['status'] == 'PENDIENTE':
                run("UPDATE orders SET status='ANULADO', inventory=%s, reserved_ip=NULL WHERE id=%s", (inventory, order_id))
        elif not paid_by and order['status'] in ABIERTOS:
            if status == 'PENDING':
                run("UPDATE orders SET status='PENDIENTE' WHERE id=%s", (order_id,))
                if inventario.alcanza(order_id):
                    run("UPDATE orders SET inventory='RESERVADO', reserved_until=%s WHERE id=%s", (now + inventario.EN_PROCESO, order_id))
            elif status in ('DECLINED', 'ERROR') and order['status'] == 'PENDIENTE' and not fetch_one(
                    f'SELECT id FROM payment_transactions WHERE order_id = %s AND id <> %s AND {EN_CURSO}', (order_id, payment_id)):
                soltar(order, status, now, reintento=payment['method'] != 'SIMULADO')
        run('INSERT INTO payment_transactions (id,order_id,status,amount_in_cents,currency,payment_method,issue) VALUES (%s,%s,%s,%s,%s,%s,%s) '
            'ON DUPLICATE KEY UPDATE status=VALUES(status), payment_method=VALUES(payment_method), issue=COALESCE(VALUES(issue), issue)',
            (payment_id, order_id, status, payment['amount'], payment['currency'], payment['method'], issue))
        if status == 'APPROVED' and payment['method'] != 'SIMULADO':
            if issue not in ('MONTO', 'DUPLICADO'):
                correo.pedido_pagado(order, payment['method'], issue)
            correo.avisar('aviso_pedido', pedido=order, problema=issue)
        if status == 'VOIDED':  # Al anularlo, el dinero vuelve al cliente y ya no hay nada que resolver.
            run("UPDATE payment_transactions SET resolved_at=%s, resolved_note='Pago anulado' WHERE id=%s AND issue IS NOT NULL AND resolved_at IS NULL", (now, payment_id))
        return order['reference'], issue


def pagar(order, payment_id):
    """Marca el pedido como pagado y descuenta las unidades que haya. Devuelve el problema que el dueño deba resolver, si hay."""
    enough = inventario.confirmar(order['id'])
    run("UPDATE orders SET status='PAGADO', inventory=%s, reserved_ip=NULL, paid_transaction_id=%s WHERE id=%s",
        ('DESCONTADO' if enough else 'FALTANTE', payment_id, order['id']))
    # El carrito de invitado pudo pasar a una cuenta mientras se esperaba el bloqueo.
    remove_from_cart(order['id'], order['cart_id'])
    if not enough:
        return 'FALTANTE'
    newer = fetch_one("SELECT id FROM orders WHERE id > %s AND (cart_id = %s OR user_id = %s) AND status IN ('PENDIENTE','PAGADO') LIMIT 1",
                      (order['id'], order['cart_id'], order['user_id']))
    return 'REEMPLAZADO' if newer else None


def soltar(order, status, now, reintento):
    """Un pago rechazado suelta las unidades; si la pasarela permite reintentar, unos minutos después."""
    if reintento and order['inventory'] == 'RESERVADO':
        run('UPDATE orders SET status=%s, reserved_until=LEAST(reserved_until, %s) WHERE id=%s', (ORDER_STATUS[status], now + inventario.REINTENTO, order['id']))
    else:
        run("UPDATE orders SET status=%s, inventory='LIBERADO', reserved_ip=NULL WHERE id=%s", (ORDER_STATUS[status], order['id']))


def remove_from_cart(order_id, cart_id):
    """Quita lo comprado y conserva lo que el cliente haya agregado después."""
    for item in fetch_all('SELECT variant_id, qty FROM order_items WHERE order_id = %s', (order_id,)):
        key = (cart_id, item['variant_id'])
        run('DELETE FROM cart_lines WHERE cart_id=%s AND variant_id=%s AND qty <= %s', (*key, item['qty']))
        run('UPDATE cart_lines SET qty = qty - %s WHERE cart_id=%s AND variant_id=%s', (item['qty'], *key))
