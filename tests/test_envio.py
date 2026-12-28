"""Costo de envío: tarifa fija y gratis desde un monto."""
import pytest

from test_compra import M, buy, guest, key_of  # noqa: F401
from test_wompi import checkout, notify, state

PIECE = 329000


def save(owner, price, free_from=''):
    return owner.post('/panel/envio', data={'price': price, 'free_from': free_from})


def test_shipping_reaches_every_total(guest, owner, sql):  # noqa: F811
    assert save(owner, '12000', str(PIECE * 2)).status_code == 303
    cart = guest.get('/api/cart?html=1').json
    assert (cart['subtotal'], cart['shipping'], cart['total'], cart['missingForFree']) == (PIECE, 12000, PIECE + 12000, PIECE)
    assert 'Agrega $329.000 para tener envío gratis' in cart['html']
    for page in ('/carrito', '/compra'):
        assert '$341.000' in guest.get(page).text, page
    slug = sql("SELECT slug FROM products WHERE id = 'p1'")[0]['slug']
    assert 'Cuesta $12.000. Gratis desde $658.000 en prendas.' in guest.get(f'/prenda/{slug}').text
    order = buy(guest).json
    assert (order['subtotal'], order['shipping'], order['total']) == (PIECE, 12000, PIECE + 12000)
    # Cambiar la tarifa no cambia un pedido ya hecho.
    save(owner, '50000')
    page = guest.get(order['url']).text
    assert '$341.000' in page and '$12.000' in page
    assert 'Envío: $12.000' in owner.get('/panel/pedidos').text


def test_free_exactly_from_the_amount(guest, owner):  # noqa: F811
    save(owner, '12000', str(PIECE))
    order = buy(guest).json
    assert (order['shipping'], order['total']) == (0, PIECE) and 'Gratis' in guest.get(order['url']).text
    save(owner, '12000', str(PIECE + 1))
    assert guest.get('/api/cart').json['shipping'] == 12000
    save(owner, '0')
    assert guest.get('/api/cart').json['shipping'] == 0


def test_empty_cart_pays_no_shipping(app, owner):
    save(owner, '12000')
    cart = app.test_client().get('/api/cart').json
    assert cart['total'] == 0 and cart['shipping'] is None


@pytest.mark.parametrize('price,free_from', [('', ''), ('12.000', ''), ('-1', ''), ('abc', ''), ('1e4', ''), ('12000', '300.000'), ('12000', '0'), ('9999999', '')])
def test_invalid_rates_are_not_saved(owner, sql, price, free_from):
    response = save(owner, price, free_from)
    assert response.status_code == 400 and 'role="alert"' in response.text
    assert not sql('SELECT id FROM shipping_rate')


def test_real_payments_wait_for_the_rate(app, guest, owner, wompi, sql):  # noqa: F811
    sql('DELETE FROM shipping_rate')
    assert buy(guest).status_code == 503 and 'todavía no están disponibles' in guest.get('/compra').text
    assert 'Falta definir el costo de envío' in owner.get('/panel').text
    save(owner, '12000')
    assert 'Falta definir' not in owner.get('/panel').text
    order = buy(guest).json
    assert f'amount-in-cents={(PIECE + 12000) * 100}&' in checkout(guest, order).json['url']
    # Pagar solo las prendas no alcanza.
    notify(app, wompi.pagar(order['reference'], PIECE * 100))
    assert state(sql, order['reference'])[0] == 'PENDIENTE'
    notify(app, wompi.pagar(order['reference'], (PIECE + 12000) * 100))
    assert state(sql, order['reference'])[0] == 'PAGADO'
