"""Firmas y consultas de Wompi. Documentación: https://docs.wompi.co"""
import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request

API_URLS = {'sandbox': 'https://sandbox.wompi.co/v1', 'production': 'https://production.wompi.co/v1'}
# Sin estos campos firmados, el evento no demuestra qué pago se aprobó.
REQUIRED_SIGNED = {'transaction.id', 'transaction.status', 'transaction.amount_in_cents'}


def is_configured(config):
    return all(config[key] for key in ('WOMPI_PUBLIC_KEY', 'WOMPI_INTEGRITY_SECRET', 'WOMPI_EVENTS_SECRET'))


def integrity_signature(reference, amount_in_cents, currency, secret):
    return hashlib.sha256(f'{reference}{amount_in_cents}{currency}{secret}'.encode()).hexdigest()


def _as_text(value):
    # Igual que al concatenar en JavaScript, que es como firma Wompi.
    if value is None:
        return ''
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def event_is_authentic(event, secret, header_checksum=None):
    try:
        properties, timestamp = event['signature']['properties'], event['timestamp']
        received = str(header_checksum or event['signature']['checksum'])
        if not REQUIRED_SIGNED <= set(properties):
            return False
        values = []
        for path in properties:
            value = event['data']
            for key in path.split('.'):
                value = value[key]
            values.append(_as_text(value))
    except (KeyError, TypeError, AttributeError):
        return False
    expected = hashlib.sha256(f"{''.join(values)}{timestamp}{secret}".encode()).hexdigest()
    return hmac.compare_digest(expected.encode(), received.lower().encode())


def fetch_transaction(transaction_id, environment):
    """Consulta la transacción directamente en Wompi. Devuelve None si no existe o no responde."""
    url = f'{API_URLS[environment]}/transactions/{urllib.parse.quote(transaction_id, safe="")}'
    try:
        with urllib.request.urlopen(url, timeout=8) as response:
            return json.load(response).get('data')
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None
