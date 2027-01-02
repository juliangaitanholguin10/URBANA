"""Firmas y consultas de Wompi. Documentación: https://docs.wompi.co"""
import hashlib
import hmac
import http.client
import json
import re
import urllib.parse
import urllib.request

from flask import current_app

API = {'test': 'https://sandbox.wompi.co/v1', 'prod': 'https://production.wompi.co/v1'}
CHECKOUT = 'https://checkout.wompi.co/p/'
ESTADOS = {'PENDING', 'APPROVED', 'DECLINED', 'VOIDED', 'ERROR'}
# Sin estos campos firmados, el aviso no demuestra qué pago se aprobó.
FIRMADOS = {'transaction.id', 'transaction.status', 'transaction.amount_in_cents'}
ESPERA = 6


def firma(reference, amount_in_cents, currency, expiration, secret):
    return hashlib.sha256(f'{reference}{amount_in_cents}{currency}{expiration}{secret}'.encode()).hexdigest()


def url_pago(order):
    """Dirección de la página de pago. No lleva datos del cliente ni la clave de su pedido."""
    config = current_app.config
    expiration = f"{order['reserved_until']:%Y-%m-%dT%H:%M:%S}.000Z"
    return config['WOMPI_CHECKOUT'] + '?' + urllib.parse.urlencode({
        'public-key': config['WOMPI_PUBLIC_KEY'], 'currency': order['currency'], 'amount-in-cents': order['amount_in_cents'],
        'reference': order['reference'], 'redirect-url': f"{config['PUBLIC_URL']}/pago/regreso", 'expiration-time': expiration,
        'signature:integrity': firma(order['reference'], order['amount_in_cents'], order['currency'], expiration, config['WOMPI_INTEGRITY_SECRET'])})


def _texto(value):
    # Igual que al concatenar en JavaScript, que es como firma Wompi.
    if value is None:
        return ''
    return str(value).lower() if isinstance(value, bool) else str(value)


def es_autentico(event, secret):
    """Los campos firmados pueden cambiar en cada aviso: se leen del propio aviso."""
    try:
        properties = event['signature']['properties']
        if not FIRMADOS <= set(properties):
            return False
        values = []
        for path in properties:
            value = event['data']
            for key in path.split('.'):
                value = value[key]
            values.append(_texto(value))
        expected = hashlib.sha256(f"{''.join(values)}{event['timestamp']}{secret}".encode()).hexdigest()
        return hmac.compare_digest(expected.encode(), str(event['signature']['checksum']).lower().encode())
    except (KeyError, TypeError, AttributeError, ValueError):
        return False


def leer(transaction):
    """Los datos que usa la tienda, o None si algo falta o no tiene la forma esperada. Los del pagador no se guardan."""
    if not isinstance(transaction, dict):
        return None
    payment = {'id': transaction.get('id'), 'reference': transaction.get('reference'), 'status': transaction.get('status'),
               'amount': transaction.get('amount_in_cents'), 'currency': transaction.get('currency')}
    texts = (payment['id'], payment['reference'], payment['status'], payment['currency'])
    if not all(isinstance(value, str) for value in texts) or not re.fullmatch(r'[\w-]{1,100}', payment['id']) or payment['status'] not in ESTADOS:
        return None
    if type(payment['amount']) is not int or payment['amount'] < 0 or not re.fullmatch('[A-Z]{3}', payment['currency']):
        return None
    return {**payment, 'method': str(transaction.get('payment_method_type') or '')[:40]}


def buscar(reference):
    """Pagos hechos con esa referencia, o None si Wompi no respondió."""
    config = current_app.config
    request = urllib.request.Request(f"{config['WOMPI_API']}/transactions?{urllib.parse.urlencode({'reference': reference})}", headers={
        'Authorization': f"Bearer {config['WOMPI_PRIVATE_KEY']}", 'Accept': 'application/json', 'User-Agent': 'tienda/1.0'})
    try:
        with urllib.request.urlopen(request, timeout=ESPERA) as response:
            found = json.load(response)['data']
        if not isinstance(found, list):
            raise ValueError('data no es una lista')
        return found
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
        # Un 404 es ambiguo: Wompi también lo usa cuando la llave no sirve.
        current_app.logger.warning('Wompi no respondió la consulta: %s %s', type(error).__name__, getattr(error, 'code', ''))
        return None
