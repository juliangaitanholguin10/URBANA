"""Pago con Wompi: salida a su página, regreso, avisos y revisión periódica.

Quien decide si un pedido está pagado es un aviso firmado o la consulta del
servidor a Wompi. Lo que diga el navegador al volver nunca cuenta.
"""
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, redirect, request

from . import inventario, wompi
from .db import fetch_all, fetch_one
from .orders import abrir_pago, actualizar, own_order, registrar, with_items
from .security import ApiError, current_user, json_body

bp = Blueprint('pagos', __name__)
COOKIE = 'urbana_pago'
RECORDAR = 2 * 60 * 60
SEGUIMIENTO = timedelta(days=3)


@bp.post('/api/orders/<reference>/checkout')
def ir_a_pagar(reference):
    if not current_app.config['WOMPI_PUBLIC_KEY']:
        raise ApiError('Los pagos en línea todavía no están disponibles.', 503)
    key = json_body().get('key')
    order, ready = abrir_pago(own_order(reference, key)['id'], pasarela=True)
    # Si ya se pagó o fue reemplazado, su página lo explica.
    response = jsonify(url=wompi.url_pago(order) if ready else f'/pedido/{reference}' + (f'/{key}' if key else ''))
    # Wompi nunca recibe la clave del pedido: al volver, esta cookie recuerda cuál era.
    response.set_cookie(COOKIE, f"{reference}/{key or ''}", max_age=RECORDAR, path='/pago', httponly=True, samesite='Lax',
                        secure=current_app.config['SECURE_COOKIES'])
    return response


@bp.get('/pago/regreso')
def regreso():
    reference, _, key = request.cookies.get(COOKIE, '').partition('/')
    try:
        order = own_order(reference, key)
    except ApiError:
        if current_user():
            return redirect('/cuenta')
        raise ApiError('No sabemos cuál era tu pedido. Ábrelo desde el enlace que guardaste. Si pagaste, el pago se registra igual.', 404)
    actualizar(order, espera=2)
    return redirect(f"/pedido/{order['reference']}" + (f'/{key}' if key else ''))


@bp.post('/api/orders/<reference>/estado')
def estado(reference):
    key = json_body().get('key')
    order = own_order(reference, key)
    if order['status'] == 'PENDIENTE':
        actualizar(order)
        order = own_order(reference, key)
    found = with_items([order])[0]
    return jsonify(status=found['status'], paying=found['paying'])


@bp.post('/api/webhooks/wompi')
def aviso():
    """Responde 200 a todo aviso auténtico, aunque no cambie nada: con otra respuesta Wompi lo repite."""
    secret, event = current_app.config['WOMPI_EVENTS_SECRET'], request.get_json(force=True, silent=True)
    if not secret:
        raise ApiError('Ruta no encontrada.', 404)
    if not isinstance(event, dict) or not wompi.es_autentico(event, secret):
        g.motivo = 'firma inválida'
        raise ApiError('El aviso no es auténtico.', 400)
    if event.get('event') == 'transaction.updated' and event.get('environment') == current_app.config['WOMPI_ENV']:
        registrar(event['data']['transaction'])
    return jsonify(ok=True)


def conciliar():
    """Consulta los pagos de los últimos días, cada vez más espaciado. Corrige avisos perdidos y clientes que cerraron la ventana."""
    now = inventario.ahora()
    orders = fetch_all(
        'SELECT * FROM orders WHERE checkout_at > %s AND (payment_checked_at IS NULL OR payment_checked_at <= '
        'DATE_SUB(%s, INTERVAL GREATEST(240, TIMESTAMPDIFF(SECOND, checkout_at, %s) DIV 12) SECOND)) '
        'ORDER BY payment_checked_at LIMIT 200', (now - SEGUIMIENTO, now, now))
    for done, order in enumerate(orders):
        if not actualizar(order, espera=0):
            return done, False  # Wompi no responde: el resto espera a la próxima vuelta.
    return len(orders), True


def sin_revisar():
    """Hay clientes que salieron a pagar hace rato y nadie ha consultado el resultado: la tarea periódica no corre o Wompi no responde."""
    now, limit = inventario.ahora(), timedelta(minutes=15)
    return bool(fetch_one("SELECT id FROM orders WHERE status = 'PENDIENTE' AND checkout_at BETWEEN %s AND %s "
                          'AND (payment_checked_at IS NULL OR payment_checked_at < %s) LIMIT 1', (now - timedelta(hours=1), now - limit, now - limit)))
