"""Políticas: borradores ocultos, publicación desde el panel y enlaces de la tienda."""
import re

import pytest

from test_compra import buy, guest  # noqa: F401

SLUGS = ('envios', 'cambios', 'datos')


def save(owner, slug, body, publish=True):
    return owner.post(f'/panel/politicas/{slug}', data={'body': body, **({'publicar': '1'} if publish else {})})


@pytest.mark.parametrize('slug', SLUGS)
def test_draft_is_only_for_the_owner(app, owner, customer, slug):
    for client in (app.test_client(), customer):
        assert client.get(f'/politicas/{slug}').status_code == 404
    page = owner.get(f'/politicas/{slug}').text
    assert 'Es un borrador' in page and '[COMPLETAR' in page and '## ' not in page
    # El borrador incluido no se puede publicar sin completarlo, y no se pierde lo escrito.
    body = owner.get(f'/panel/politicas/{slug}').text
    refused = save(owner, slug, 'Mi cambio [COMPLETAR: correo]')
    assert '[COMPLETAR' in body and refused.status_code == 400 and 'Mi cambio' in refused.text
    assert app.test_client().get(f'/politicas/{slug}').status_code == 404


def test_only_the_owner_edits(app, customer):
    for client in (app.test_client(), customer):
        assert client.post('/panel/politicas/envios', data={'body': 'x', 'publicar': '1'}).status_code != 303
    assert app.test_client().get('/politicas/envios').status_code == 404


def test_published_policy_is_linked_and_safe(app, owner, guest):  # noqa: F811
    assert '/politicas/' not in guest.get('/').text and '/politicas/' not in guest.get('/compra').text
    assert '3 políticas están sin publicar' in owner.get('/panel').text
    body = '## Plazo\r\nLlega en 3 días.\r\n\r\n- Uno\r\n- Dos <script>alert(1)</script>\r\n\r\nMira https://www.sic.gov.co'
    assert save(owner, 'envios', body).status_code == 303
    page = guest.get('/politicas/envios').text
    assert '<h2>Plazo</h2>' in page and '<li>Uno</li>' in page and '<script>alert' not in page
    assert 'href="https://www.sic.gov.co"' in page and 'Es un borrador' not in page
    for path in ('/', '/compra'):
        text = guest.get(path).text
        assert '/politicas/envios' in text and '/politicas/datos' not in text, path
    assert '2 políticas están sin publicar' in owner.get('/panel').text
    # Volver a borrador la quita de la tienda y conserva el texto.
    save(owner, 'envios', 'Texto nuevo', publish=False)
    assert guest.get('/politicas/envios').status_code == 404 and '/politicas/' not in guest.get('/').text
    assert 'Texto nuevo' in owner.get('/panel/politicas/envios').text


def test_limits(owner):
    assert owner.get('/politicas/otra').status_code == 404 and owner.get('/panel/politicas/otra').status_code == 404
    assert save(owner, 'envios', '   ').status_code == 400
    assert save(owner, 'envios', 'a' * 15_001).status_code == 400


def version(client, path):
    found = re.search(r'name="privacy" value="(\w+)" required', client.get(path).text)
    return found and found[1]


def test_checkout_keeps_proof(owner, guest, sql):  # noqa: F811
    assert version(guest, '/compra') is None
    save(owner, 'datos', 'Primer texto')
    first = version(guest, '/compra')
    assert first and buy(guest).status_code == 400 and not sql('SELECT id FROM orders')
    # Si la política cambió mientras compraba, debe ver la nueva.
    save(owner, 'datos', 'Segundo texto')
    assert buy(guest, privacy=first).status_code == 409 and buy(guest, privacy='x').status_code == 409
    key = 'k' * 32
    order = buy(guest, privacy=version(guest, '/compra'), requestKey=key)
    assert order.status_code == 201 and buy(guest, privacy=version(guest, '/compra'), requestKey=key).status_code == 200
    # Un reintento no la repite, y la prueba conserva el texto de ese día aunque luego cambie.
    row, = sql('SELECT * FROM consents')
    save(owner, 'datos', 'Tercer texto')
    page = owner.post('/panel/autorizaciones', data={'correo': row['email'].upper()}).text
    assert order.json['reference'] in page and 'para cobrar, entregar' in page
    assert 'Segundo texto' in owner.get(f"/panel/autorizaciones/{row['text_id']}").text


def test_register_keeps_proof(app, owner, sql):
    save(owner, 'datos', 'Texto')
    client, account = app.test_client(), {'name': 'Eva', 'email': 'eva@correo.test', 'password': 'clave-segura'}
    assert client.post('/api/auth/register', json=account).status_code == 400
    assert not sql("SELECT id FROM users WHERE email = 'eva@correo.test'")
    account['privacy'] = version(client, '/crear-cuenta')
    assert client.post('/api/auth/register', json=account).status_code == 200
    # Un correo repetido no deja una autorización de más; iniciar sesión no la pide.
    assert app.test_client().post('/api/auth/register', json=account).status_code == 409
    assert len(sql('SELECT id FROM consents')) == 1 and version(app.test_client(), '/entrar') is None
    assert 'al crear la cuenta' in owner.post('/panel/autorizaciones', data={'correo': 'eva@correo.test'}).text


def test_proof_is_only_for_the_owner(app, owner, customer, sql):
    save(owner, 'datos', 'Texto')
    text_id = sql('SELECT id FROM policy_texts')[0]['id']
    for client in (app.test_client(), customer):
        assert client.post('/panel/autorizaciones', data={'correo': 'ana@correo.test'}).status_code in (302, 403, 404)
        assert client.get(f'/panel/autorizaciones/{text_id}').status_code in (302, 403, 404)
