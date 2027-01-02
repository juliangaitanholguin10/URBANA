"""Correos de pedidos y reclamos: qué dicen, cuándo salen y qué pasa si el proveedor falla."""
import smtplib

import pytest

from smtp_falso import SmtpFalso
from test_compra import buy, guest  # noqa: F401
from test_politicas import save
from test_reclamos import send
from test_wompi import TOTAL, notify, order  # noqa: F401
from urbana import correo
from urbana.config import load_config

DUENO = 'avisos@tienda.test'


@pytest.fixture
def buzon(app):
    falso = SmtpFalso()
    app.config.update(SMTP_HOST='127.0.0.1', SMTP_PORT=falso.puerto, SMTP_USER='', SMTP_PASSWORD='', MAIL_FROM='ventas@tienda.test', MAIL_NOTIFY=DUENO,
                      PUBLIC_URL='https://tienda.test')
    yield falso
    falso.cerrar()


def deliver(app):
    with app.app_context():
        return correo.enviar()


def body(mail):
    return mail.get_content()


def test_paid_order_is_confirmed_once(app, owner, order, wompi, buzon):  # noqa: F811
    owner.post('/panel/envio', data={'price': '0', 'free_from': '', 'delivery_time': 'de 2 a 5 días hábiles.'})
    save(owner, 'cambios', 'Texto')
    payment = wompi.pagar(order['reference'], TOTAL)
    notify(app, payment), notify(app, payment)
    assert deliver(app) == (2, 0) and deliver(app) == (0, 0)
    mail, = buzon.para('ana@correo.test')
    text = body(mail)
    assert mail['Subject'] == f"Confirmamos tu compra, pedido {order['reference']}" and mail['Reply-To'] == DUENO
    for expected in ('- 1 x Silueta de lana, talla M: $329.000', 'Envío: gratis', 'Total pagado: $329.000', 'Medio de pago: tarjeta',
                     'Plazo de entrega: de 2 a 5 días hábiles, desde', 'https://tienda.test/politicas/cambios', f"https://tienda.test/reclamos?pedido={order['reference']}"):
        assert expected in text, expected
    # La clave del enlace privado no viaja por correo, y el aviso del dueño no lleva datos del cliente.
    assert order['url'].split('/')[-1] not in text and '\n\n\n' not in text
    notice, = buzon.para(DUENO)
    assert 'Pedido pagado' in notice['Subject'] and 'ana@' not in body(notice)


def test_sold_out_and_wrong_amount(app, order, wompi, count, buzon):  # noqa: F811
    wrong = wompi.pagar(order['reference'], 100)
    notify(app, wrong)
    deliver(app)
    assert not buzon.para('ana@correo.test') and 'Pago por resolver' in buzon.para(DUENO)[0]['Subject']
    count('p1', 'M', 0)
    notify(app, wompi.pagar(order['reference'], TOTAL))
    deliver(app)
    mail, = buzon.para('ana@correo.test')
    assert 'Recibimos tu pago' in mail['Subject'] and 'se agotó' in body(mail)


def test_declined_and_simulated_say_nothing(app, order, wompi, buzon, sql):  # noqa: F811
    notify(app, wompi.pagar(order['reference'], TOTAL, 'DECLINED'))
    assert not sql('SELECT id FROM emails')


def test_without_provider_nothing_is_queued(app, order, wompi, sql):  # noqa: F811
    notify(app, wompi.pagar(order['reference'], TOTAL))
    assert sql('SELECT status FROM orders')[0]['status'] == 'PAGADO' and not sql('SELECT id FROM emails')


def test_broken_text_does_not_lose_the_payment(app, order, wompi, buzon, sql, monkeypatch):  # noqa: F811
    monkeypatch.setitem(app.jinja_env.filters, 'pesos', lambda value: 1 / 0)
    notify(app, wompi.pagar(order['reference'], TOTAL))
    assert sql('SELECT status FROM orders')[0]['status'] == 'PAGADO'


def test_claims(app, owner, buzon):
    reference = send(app.test_client(), nombre='Compra en http://malo.test').location.split('/')[2]
    owner.post(f'/panel/reclamos/{reference}', data={'estado': 'RESUELTO', 'respuesta': 'Te la cambiamos <gratis> & ya.'})
    assert deliver(app) == (3, 0)
    received, answer = buzon.para('ana@correo.test')
    # Cualquiera puede escribir un correo ajeno: el acuse no repite nada de lo que puso.
    assert reference in body(received) and 'malo.test' not in body(received) and 'rota' not in body(received)
    assert 'Te la cambiamos <gratis> & ya.' in body(answer) and 'ahora está resuelto' in body(answer)
    for number in range(8):
        send(app.test_client(), mensaje=f'Otro {number}')
    deliver(app)
    assert len(buzon.para('ana@correo.test')) == 6 and len(buzon.para(DUENO)) == 9


def test_provider_down_keeps_every_mail(app, buzon, sql, clock, owner):
    send(app.test_client())
    buzon.acepta_clave, app.config['SMTP_USER'], app.config['SMTP_PASSWORD'] = False, 'x', 'y'
    with pytest.raises(smtplib.SMTPAuthenticationError):
        deliver(app)
    assert {row['attempts'] for row in sql('SELECT attempts FROM emails')} == {0}
    clock(minutes=16)
    assert 'Hay correos sin salir' in owner.get('/panel').text
    buzon.acepta_clave = True
    assert deliver(app) == (2, 0) and 'Hay correos sin salir' not in owner.get('/panel').text


def test_connection_lost_halfway(app, buzon, sql, clock):
    send(app.test_client())
    buzon.corta = True
    assert deliver(app) == (0, 1)
    assert sorted(row['attempts'] for row in sql('SELECT attempts FROM emails')) == [0, 1]
    buzon.corta = False
    clock(minutes=13)
    assert deliver(app) == (2, 0)


def test_bad_address_does_not_stop_the_rest(app, owner, buzon, clock, sql):
    buzon.rechaza.add('ana@correo.test')
    send(app.test_client())
    assert deliver(app) == (1, 1) and deliver(app) == (0, 0)
    for _ in range(correo.INTENTOS):
        clock(hours=13)
        deliver(app)
    assert '1 correo no se pudo entregar' in owner.get('/panel').text
    page = owner.get('/panel/correos').text
    assert 'ana@correo.test' in page and 'SMTPRecipientsRefused 550' in page
    failed, = sql('SELECT id FROM emails WHERE sent_at IS NULL')
    buzon.rechaza.clear()
    owner.post('/panel/correos', data={'correo': failed['id'], 'accion': 'reintentar'})
    assert deliver(app) == (1, 0)
    clock(days=31)
    deliver(app)
    assert not sql('SELECT id FROM emails')


def test_only_the_owner_sees_mails(app, customer):
    for client in (app.test_client(), customer):
        assert client.get('/panel/correos').status_code in (302, 403)


@pytest.mark.parametrize('port', [587, 465])
def test_password_only_travels_encrypted(app, buzon, monkeypatch, port):
    steps = []

    class Server:
        def __init__(self, host, port, timeout, context=None):
            steps.append('ssl' if context else 'plano')

        def starttls(self, context):
            steps.append('starttls' if context.check_hostname else 'sin revisar')

        def login(self, *who):
            steps.append('login')

    monkeypatch.setattr(smtplib, 'SMTP', Server), monkeypatch.setattr(smtplib, 'SMTP_SSL', Server)
    app.config.update(SMTP_HOST='smtp.proveedor.test', SMTP_PORT=port, SMTP_USER='u', SMTP_PASSWORD='c')
    with app.app_context():
        correo.conectar()
    assert steps == (['ssl', 'login'] if port == 465 else ['plano', 'starttls', 'login'])


@pytest.mark.parametrize('extra, fault', [({}, 'MAIL_FROM'), ({'MAIL_FROM': 'Tienda <a@b.co>', 'MAIL_NOTIFY': 'a@b.co', 'PUBLIC_URL': 'https://b.co'}, 'MAIL_FROM'),
                                          ({'MAIL_FROM': 'a@b.co', 'MAIL_NOTIFY': 'a@b.co', 'PUBLIC_URL': 'https://b.co', 'SMTP_USER': 'u'}, 'SMTP_PASSWORD')])
def test_incomplete_setup_does_not_start(monkeypatch, extra, fault):
    for name in ('SMTP_USER', 'SMTP_PASSWORD', 'MAIL_FROM', 'MAIL_NOTIFY', 'PUBLIC_URL', 'SMTP_PORT'):
        monkeypatch.setenv(name, extra.get(name, ''))
    monkeypatch.setenv('SMTP_HOST', 'smtp.proveedor.test')
    with pytest.raises(SystemExit, match=fault):
        load_config()
