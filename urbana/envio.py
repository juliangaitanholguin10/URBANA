"""Costo de envío: una tarifa fija, gratis desde un monto de compra. La define el dueño en el panel."""
from .db import fetch_one, run


def tarifa():
    """La tarifa actual, o None si el dueño todavía no la define."""
    return fetch_one('SELECT price, free_from, delivery_time FROM shipping_rate WHERE id = 1')


def calcular(subtotal):
    """Lo que paga una compra y cuánto le falta para el envío gratis. Sin tarifa, el envío es None y no se suma."""
    rate = tarifa() if subtotal else None
    if not rate:
        return {'shipping': None, 'total': subtotal, 'missingForFree': None}
    free = rate['free_from'] is not None and subtotal >= rate['free_from']
    shipping = 0 if free else rate['price']
    missing = rate['free_from'] - subtotal if shipping and rate['free_from'] is not None else None
    return {'shipping': shipping, 'total': subtotal + shipping, 'missingForFree': missing}


def guardar(price, free_from, delivery_time):
    run('INSERT INTO shipping_rate (id, price, free_from, delivery_time) VALUES (1, %s, %s, %s) ON DUPLICATE KEY UPDATE '
        'price = VALUES(price), free_from = VALUES(free_from), delivery_time = VALUES(delivery_time)', (price, free_from, delivery_time))
