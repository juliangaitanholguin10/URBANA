"""Peticiones, quejas y reclamos: radicado, consulta del cliente y respuestas de la tienda."""
import hmac
import re
import secrets
from datetime import timedelta

from flask import Blueprint, abort, redirect, render_template, request
from pymysql.err import IntegrityError

from . import correo, inventario, politicas
from .db import fetch_all, fetch_one, run, transaction
from .security import EMAIL, ApiError, client_ip, count_attempt, current_user, text, token_hash

bp = Blueprint('reclamos', __name__)
TIPOS = {'reclamo': 'Problema con un pedido', 'devolucion': 'Devolución o retracto', 'garantia': 'Garantía de una prenda',
         'queja': 'Queja por la atención', 'peticion': 'Pregunta o petición', 'datos': 'Mis datos personales'}
ESTADOS = {'RECIBIDO': 'Recibido', 'EN_REVISION': 'En revisión', 'RESUELTO': 'Resuelto'}
MENSAJE_MAXIMO = 3000
# Sin letras ni números que se confundan al dictarlos.
LETRAS = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'
CLAVE = re.compile(r'[A-Za-z0-9_-]{32,64}')
# Alto porque muchos celulares comparten una misma IP.
POR_CONEXION = 20


def largo(name):
    """Un texto largo del formulario. Se rechaza si no cabe: recortarlo cambiaría lo que alguien escribió."""
    value = text(request.form.get(name), 4 * MENSAJE_MAXIMO).replace('\r\n', '\n')
    if len(value) > MENSAJE_MAXIMO:
        raise ApiError('El texto es demasiado largo. El máximo es de 3.000 caracteres.')
    return value


def radicar(form, clave):
    """Guarda la solicitud y devuelve la dirección de su enlace privado."""
    kind, name, email = form.get('tipo'), text(form.get('nombre'), 80), text(form.get('correo'), 254).lower()
    message, order = largo('mensaje'), text(form.get('pedido'), 64).upper()
    if kind not in TIPOS:
        raise ApiError('Elige el motivo de tu solicitud.')
    if not name or not EMAIL.match(email):
        raise ApiError('Escribe tu nombre y un correo válido.')
    if not message:
        raise ApiError('Cuéntanos qué pasó.')
    known = fetch_one('SELECT reference, message FROM claims WHERE access_hash = %s', (token_hash(clave),))
    if known and known['message'] == message:
        return f"/reclamos/{known['reference']}/{clave}"
    if known:  # Volvió atrás y escribió otra solicitud en el mismo formulario.
        clave = secrets.token_urlsafe(32)
    accepted, now, ip = politicas.exigir_autorizacion(form.get('privacy')), inventario.ahora(), client_ip()
    since = now - timedelta(hours=1)
    run('UPDATE claims SET ip = NULL WHERE ip IS NOT NULL AND created_at <= %s', (since,))
    if fetch_one('SELECT COUNT(*) AS n FROM claims WHERE ip = %s AND created_at > %s', (ip, since))['n'] >= POR_CONEXION:
        raise ApiError('Recibimos muchas solicitudes desde tu conexión. Espera una hora y vuelve a intentarlo.', 429)
    reference = f"R{inventario.fecha_bogota(now)[6:10]}-{''.join(secrets.choice(LETRAS) for _ in range(8))}"
    try:
        with transaction():
            claim_id = run('INSERT INTO claims (reference,access_hash,kind,name,email,order_reference,message,ip,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                           (reference, token_hash(clave), kind, name, email, order or None, message, ip, now)).lastrowid
            user = current_user()
            politicas.guardar_autorizacion(accepted, 'reclamo', email, user and user['id'], claim_id=claim_id)
            correo.reclamo_recibido({'reference': reference, 'email': email, 'created_at': now})
    except IntegrityError:  # Un doble clic que llegó al mismo tiempo.
        known = fetch_one('SELECT reference FROM claims WHERE access_hash = %s', (token_hash(clave),))
        if not known:
            raise
        reference = known['reference']
    return f'/reclamos/{reference}/{clave}'


def respuestas(claim_id):
    return fetch_all('SELECT * FROM claim_updates WHERE claim_id = %s ORDER BY id', (claim_id,))


def mostrar(claim):
    return render_template('reclamo.html', reclamo=claim, respuestas=respuestas(claim['id']), tipos=TIPOS, estados=ESTADOS)


def responder(claim, status, note):
    if status not in ESTADOS or status == 'RECIBIDO':
        raise ApiError('Elige cómo queda la solicitud.')
    if not note:
        raise ApiError('Escribe la respuesta para el cliente.')
    with transaction():
        run('INSERT INTO claim_updates (claim_id, status, note, created_at) VALUES (%s, %s, %s, %s)', (claim['id'], status, note, inventario.ahora()))
        run('UPDATE claims SET status = %s WHERE id = %s', (status, claim['id']))
        correo.encolar('respuesta', claim['email'], reclamo=claim, estado=ESTADOS[status], nota=note)


@bp.route('/reclamos', methods=['GET', 'POST'])
def formulario():
    error, user, clave = None, current_user(), text(request.form.get('solicitud'), 64)
    if request.method == 'POST':
        try:
            return redirect(radicar(request.form, clave if CLAVE.fullmatch(clave) else secrets.token_urlsafe(32)), 303)
        except ApiError as failure:
            error = failure
    datos = request.form if error else {'pedido': text(request.args.get('pedido'), 64), 'nombre': user['name'] if user else '', 'correo': user['email'] if user else ''}
    return render_template('reclamos.html', datos=datos, tipos=TIPOS, solicitud=clave or secrets.token_urlsafe(32),
                           error=error and error.message), error.status if error else 200


@bp.route('/reclamos/consultar', methods=['GET', 'POST'])
def consultar():
    """Con POST para que el correo no quede en la dirección."""
    error, reference, email = None, text(request.form.get('radicado'), 20).upper(), text(request.form.get('correo'), 254).lower()
    if request.method == 'POST':
        try:
            clear = count_attempt(f'reclamo:{reference}')
            claim = fetch_one('SELECT * FROM claims WHERE reference = %s', (reference,))
            if claim and hmac.compare_digest(claim['email'].encode(), email.encode()):
                clear()
                return mostrar(claim)
            raise ApiError('No encontramos una solicitud con ese radicado y ese correo.', 404)
        except ApiError as failure:
            error = failure
    return render_template('consultar.html', radicado=reference, correo=email, error=error and error.message), error.status if error else 200


@bp.get('/reclamos/<reference>/<clave>')
def ver(reference, clave):
    claim = fetch_one('SELECT * FROM claims WHERE reference = %s AND access_hash = %s', (reference, token_hash(clave)))
    if not claim:
        abort(404)
    return mostrar(claim)
