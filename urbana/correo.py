"""Correos de la tienda. Se anotan en la base y una tarea los envía: si el proveedor falla, el pedido no se pierde y el correo se reintenta."""
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from flask import current_app

from . import envio, inventario, politicas
from .db import fetch_all, fetch_one, run
from .security import EMAIL

# Ocho intentos que se van separando: el último sale un día después, cuando ya se renovó el límite diario del proveedor.
INTENTOS = 8
ESPERA = timedelta(minutes=12)
CONSERVAR = timedelta(days=30)
ESPERA_RED = 15
# Cualquiera puede escribir un correo ajeno en un reclamo: no se le llena el buzón a nadie.
RADICADOS_POR_DIA = 5
MEDIOS = {'CARD': 'tarjeta', 'NEQUI': 'Nequi', 'PSE': 'PSE', 'DAVIPLATA': 'Daviplata', 'BANCOLOMBIA_TRANSFER': 'Botón Bancolombia', 'BANCOLOMBIA_QR': 'QR Bancolombia'}


def encolar(kind, recipient, **data):
    """Anota un correo. La primera línea de la plantilla es el asunto. Un error al escribirlo no puede tumbar un pago."""
    config = current_app.config
    if not config['SMTP_HOST'] or not EMAIL.match(recipient or ''):
        return
    try:
        # Son texto plano: las líneas que solo tienen una instrucción no dejan renglones vacíos.
        texts = current_app.jinja_env.overlay(trim_blocks=True, lstrip_blocks=True)
        subject, body = texts.get_template(f'correo/{kind}.txt').render(tienda=config['PUBLIC_URL'], **data).split('\n', 1)
    except Exception:
        current_app.logger.exception('No se pudo escribir el correo %s', kind)
        return
    now = inventario.ahora()
    run('INSERT INTO emails (kind, recipient, subject, body, next_at, created_at) VALUES (%s, %s, %s, %s, %s, %s)',
        (kind, recipient, subject.strip()[:200], body.strip() + '\n', now, now))


def avisar(kind, **data):
    """Un aviso para el dueño, sin datos del cliente: los ve en el panel."""
    encolar(kind, current_app.config['MAIL_NOTIFY'], **data)


def pedido_pagado(order, method, issue):
    items = fetch_all('SELECT * FROM order_items WHERE order_id = %s ORDER BY id', (order['id'],))
    rate = envio.tarifa()
    encolar('pedido', order['email'], pedido=order, prendas=items, medio=MEDIOS.get(method, 'Wompi'), falta=issue == 'FALTANTE',
            plazo=rate and rate['delivery_time'], cambios='cambios' in dict(politicas.publicas()))


def reclamo_recibido(claim):
    recent = fetch_one("SELECT COUNT(*) AS n FROM emails WHERE recipient = %s AND kind = 'reclamo' AND created_at > %s",
                       (claim['email'], inventario.ahora() - timedelta(days=1)))['n']
    if recent < RADICADOS_POR_DIA:
        encolar('reclamo', claim['email'], reclamo=claim)
    avisar('aviso_reclamo', reclamo=claim)


def conectar():
    config = current_app.config
    host, port, context = config['SMTP_HOST'], config['SMTP_PORT'], ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=ESPERA_RED, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=ESPERA_RED)
    try:
        # Sin cifrado solo dentro de la misma máquina: la contraseña y los pedidos nunca viajan a la vista.
        if port != 465 and host not in ('localhost', '127.0.0.1'):
            server.starttls(context=context)
        if config['SMTP_USER']:
            server.login(config['SMTP_USER'], config['SMTP_PASSWORD'])
    except BaseException:
        server.close()
        raise
    return server


def mensaje(recipient, subject, body):
    sender, notify = current_app.config['MAIL_FROM'], current_app.config['MAIL_NOTIFY']
    message = EmailMessage()
    message['From'], message['To'], message['Subject'] = formataddr(('URBANA', sender)), recipient, subject
    message['Reply-To'], message['Date'], message['Message-ID'] = notify, formatdate(), make_msgid(domain=sender.split('@')[-1])
    message['Auto-Submitted'] = 'auto-generated'
    message.set_content(body)
    return message


def enviar(maximo=50):
    """Envía los correos pendientes. Devuelve cuántos salieron y cuántos fallaron. Sin conexión lanza el error y no gasta intentos."""
    now, sent, failed = inventario.ahora(), 0, 0
    run('DELETE FROM emails WHERE sent_at < %s', (now - CONSERVAR,))
    rows = fetch_all('SELECT * FROM emails WHERE sent_at IS NULL AND attempts < %s AND next_at <= %s ORDER BY id LIMIT %s', (INTENTOS, now, maximo))
    if not rows:
        return 0, 0
    server = conectar()
    try:
        for row in rows:
            # Se aparta antes de enviarlo: dos tareas a la vez no mandan el mismo correo.
            if not run('UPDATE emails SET attempts = attempts + 1, next_at = %s WHERE id = %s AND attempts = %s AND sent_at IS NULL',
                       (now + ESPERA * 2 ** row['attempts'], row['id'], row['attempts'])).rowcount:
                continue
            try:
                server.send_message(mensaje(row['recipient'], row['subject'], row['body']), to_addrs=[row['recipient']])
            except (smtplib.SMTPException, OSError, ValueError) as error:
                failed += 1
                run('UPDATE emails SET last_error = %s WHERE id = %s', (motivo(error), row['id']))
                current_app.logger.warning('Correo sin enviar: id=%s tipo=%s motivo=%s', row['id'], row['kind'], motivo(error))
                # Se cayó la conexión: los demás esperan la próxima vuelta sin gastar un intento.
                if isinstance(error, smtplib.SMTPServerDisconnected) or not isinstance(error, (smtplib.SMTPException, ValueError)):
                    break
            else:
                sent += 1
                run('UPDATE emails SET sent_at = %s, last_error = NULL WHERE id = %s', (inventario.ahora(), row['id']))
    finally:
        try:
            server.quit()
        except (smtplib.SMTPException, OSError):
            server.close()
    return sent, failed


def motivo(error):
    """Solo la clase y el código: el texto del proveedor puede repetir datos del cliente."""
    code = getattr(error, 'smtp_code', None)
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        code = next(iter(error.recipients.values()))[0]
    return f"{type(error).__name__}{f' {code}' if code else ''}"


def atascados():
    """Correos que se rindieron y correos que deberían haber salido hace rato."""
    now = inventario.ahora()
    return fetch_one('SELECT COALESCE(SUM(attempts >= %s), 0) AS fallidos, COALESCE(SUM(attempts = 0 AND created_at < %s), 0) AS sin_salir '
                     'FROM emails WHERE sent_at IS NULL', (INTENTOS, now - timedelta(minutes=15)))
