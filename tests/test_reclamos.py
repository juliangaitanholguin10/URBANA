"""Peticiones y reclamos: radicado, consulta, respuestas del dueño y límites."""
import re

import pytest

from test_compra import buy, guest, key_of  # noqa: F401
from test_politicas import save, version

CLAIM = {'tipo': 'reclamo', 'nombre': 'Ana', 'correo': 'Ana@Correo.test', 'mensaje': 'Llegó rota.\r\n<b>Mira</b>', 'solicitud': 's' * 43}


def send(client, **extra):
    return client.post('/reclamos', data={**CLAIM, **extra})


@pytest.fixture
def claim(app):
    url = send(app.test_client()).location
    return {'url': url, 'reference': url.split('/')[2]}


def test_claim_from_start_to_end(app, owner, claim):
    client, reference = app.test_client(), claim['reference']
    assert re.fullmatch(r'R\d{4}-[2-9A-Z]{8}', reference)
    page = client.get(claim['url']).text
    assert reference in page and 'Recibido' in page and '&lt;b&gt;Mira' in page and '<b>Mira' not in page
    assert '1 reclamo por resolver' in owner.get('/panel').text and reference in owner.get('/panel/reclamos').text
    path = f'/panel/reclamos/{reference}'
    assert owner.post(path, data={'estado': 'RESUELTO', 'respuesta': ' '}).status_code == 400
    assert owner.post(path, data={'estado': 'OTRO', 'respuesta': 'x'}).status_code == 400
    assert owner.post(path, data={'estado': 'EN_REVISION', 'respuesta': 'Lo revisamos'}).status_code == 303
    assert owner.post(path, data={'estado': 'RESUELTO', 'respuesta': 'Te la cambiamos'}).status_code == 303
    # Con el radicado y el correo, sin importar mayúsculas.
    page = client.post('/reclamos/consultar', data={'radicado': reference.lower(), 'correo': 'ANA@correo.test'}).text
    assert page.index('Lo revisamos') < page.index('Te la cambiamos') and 'Estado: Resuelto' in page
    assert 'por resolver' not in owner.get('/panel').text


def test_claim_is_private(app, customer, claim):
    client, reference = app.test_client(), claim['reference']
    assert client.get(f'/reclamos/{reference}/{"x" * 43}').status_code == 404
    wrong = client.post('/reclamos/consultar', data={'radicado': reference, 'correo': 'otra@correo.test'})
    missing = client.post('/reclamos/consultar', data={'radicado': 'R2026-XXXXXXXX', 'correo': 'otra@correo.test'})
    message = 'No encontramos una solicitud'
    assert wrong.status_code == missing.status_code == 404 and message in wrong.text and message in missing.text
    for visitor in (client, customer):
        assert visitor.get('/panel/reclamos').status_code in (302, 403)
        assert visitor.post(f'/panel/reclamos/{reference}', data={'estado': 'RESUELTO', 'respuesta': 'x'}).status_code in (302, 403)
    for _ in range(12):
        last = client.post('/reclamos/consultar', data={'radicado': reference, 'correo': 'otra@correo.test'})
    assert last.status_code == 429


def test_same_form_twice(app, sql, claim):
    client = app.test_client()
    assert send(client).location == claim['url'] and len(sql('SELECT id FROM claims')) == 1
    # Volver atrás y escribir otra cosa es otra solicitud.
    assert send(client, mensaje='Otra').location.split('/')[2] != claim['reference'] and len(sql('SELECT id FROM claims')) == 2


@pytest.mark.parametrize('extra', [{'tipo': 'otro'}, {'nombre': ' '}, {'correo': 'x'}, {'mensaje': ' '}, {'mensaje': 'a' * 3001}])
def test_invalid_claim_keeps_what_was_written(app, sql, extra):
    answer = send(app.test_client(), **extra)
    assert answer.status_code == 400 and 'role="alert"' in answer.text and not sql('SELECT id FROM claims')
    assert 'mensaje' in extra or 'Llegó rota.' in answer.text


def test_limit_per_connection(app, clock, sql):
    client = app.test_client()
    codes = [send(client, mensaje=f'Caso {n}').status_code for n in range(21)]
    assert codes == [303] * 20 + [429]
    clock(minutes=61)
    assert send(client, mensaje='Después').status_code == 303 and len(sql('SELECT id FROM claims WHERE ip IS NOT NULL')) == 1


def test_owner_sees_if_the_order_matches(app, owner, guest):  # noqa: F811
    order = buy(guest).json
    assert f"/reclamos?pedido={order['reference']}" in guest.get(order['url']).text
    assert order['reference'] in guest.get(f"/reclamos?pedido={order['reference']}").text
    for number, (reference, warning) in enumerate(((order['reference'], 'se hizo con otro correo'), ('URB-NADA', 'No existe un pedido'))):
        url = send(guest, pedido=reference, correo='tercero@correo.test', mensaje=str(number)).location
        assert warning not in guest.get(url).text and warning in owner.get(f"/panel/reclamos/{url.split('/')[2]}").text


def test_claim_keeps_proof_of_consent(app, owner, sql):
    save(owner, 'datos', 'Texto')
    client = app.test_client()
    assert send(client).status_code == 400
    assert send(client, privacy=version(client, '/reclamos')).status_code == 303
    assert 'para atender mi solicitud' in sql('SELECT statement FROM consents WHERE claim_id IS NOT NULL')[0]['statement']
    assert 'solicitud R' in owner.post('/panel/autorizaciones', data={'correo': 'ana@correo.test'}).text


def test_account_from_a_paid_order_asks_for_consent(owner, guest, sql):  # noqa: F811
    order = buy(guest).json
    save(owner, 'datos', 'Texto')
    sql("UPDATE orders SET status = 'PAGADO'")
    accepted = version(guest, order['url'])
    data = {'name': 'Eva', 'email': 'eva@correo.test', 'password': 'clave-segura', 'reference': order['reference'], 'key': key_of(order)}
    assert accepted and guest.post('/api/auth/register', json={**data, 'privacy': accepted}).status_code == 200
