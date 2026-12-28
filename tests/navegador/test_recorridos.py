"""Recorridos completos en un navegador real. Usa el Edge instalado; URBANA_NAVEGADOR=chrome usa Chrome."""
import os
import re
import threading
from datetime import timedelta

import pytest
from playwright.sync_api import Error, expect, sync_playwright
from werkzeug.serving import make_server

from conftest import OWNER, photo
from urbana.inventario import ahora

MOBILE, TABLET, DESKTOP = {'width': 360, 'height': 760}, {'width': 768, 'height': 1024}, {'width': 1440, 'height': 900}
ACCOUNT = {'name': 'Ana', 'email': 'ana@correo.test', 'password': 'clave-segura'}


@pytest.fixture(scope='session')
def browser():
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=os.environ.get('URBANA_NAVEGADOR', 'msedge'))
        except Error as error:
            pytest.skip(f'No se pudo abrir el navegador: {error.message.splitlines()[0]}')
        yield browser
        browser.close()


@pytest.fixture
def store(app, sql):
    """La tienda encendida, con una colección publicada."""
    sql("UPDATE collections SET published = 1 WHERE id = 'col-street'")
    sql("INSERT INTO collection_products (collection_id, product_id, position) VALUES ('col-street','p1',1), ('col-street','p2',2)")
    server = make_server('127.0.0.1', 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://localhost:{server.server_port}'
    server.shutdown()


@pytest.fixture
def visit(browser, store):
    """Abre un navegador limpio. Al final comprueba que ninguna página haya fallado por dentro."""
    contexts, failures = [], []

    def open_page(size=DESKTOP, login=None):
        context = browser.new_context(base_url=store, viewport=size, locale='es-CO', has_touch=size is MOBILE)
        context.set_default_timeout(8000)
        contexts.append(context)
        # Las fotos de ejemplo están en otro sitio: las pruebas no dependen de internet.
        context.route(lambda url: not url.startswith(store) and '/falso/' not in url, lambda route: route.fulfill(body=photo('PNG', (8, 10)), content_type='image/png'))
        context.on('weberror', lambda error: failures.append(f'{error.page.url if error.page else None}: {error.error}'))
        if login:
            assert context.request.post('/api/auth/login', data=login).ok
        return context.new_page()
    yield open_page
    for context in contexts:
        context.close()
    assert not failures, "\n".join(failures)


def choose(page, size):
    page.locator('label.talla').filter(has_text=re.compile(rf'^\s*{size}\s')).click()


def test_guest_buys_on_a_phone(visit, sql):
    page = visit(MOBILE)
    page.goto('/')
    page.get_by_role('link', name='Ver colección').click()
    page.get_by_role('link', name='Silueta de lana').click()
    page.get_by_role('button', name='Agregar al carrito').click()
    expect(page.get_by_text('Elige una talla.')).to_be_visible()
    choose(page, 'M')
    page.get_by_role('button', name='Agregar al carrito').click()
    panel = page.get_by_role('dialog', name='Carrito')
    expect(panel.get_by_text('Agregada al carrito.')).to_be_visible()
    panel.get_by_role('button', name='Agregar una unidad').click()
    expect(panel.locator('.cantidad > span')).to_contain_text('2')
    panel.locator('[data-talla]').select_option(label='L')
    expect(panel.get_by_text('Talla cambiada.')).to_be_visible()
    panel.get_by_role('button', name='Eliminar').click()
    expect(panel.get_by_text('Tu carrito está vacío.')).to_be_visible()
    panel.get_by_role('button', name='Deshacer').click()
    expect(panel.locator('.linea')).to_have_attribute('data-unidades', '2')
    panel.get_by_role('link', name='Continuar con la compra').click()
    for label, value in (('Correo', 'ana@correo.test'), ('Nombre completo', 'Ana Ruiz'), ('Teléfono', '3000000000'), ('Dirección', 'Calle 1'), ('Ciudad', 'Bogotá')):
        page.get_by_label(label).fill(value)
    page.get_by_role('button', name='Continuar al pago').dblclick()
    expect(page.get_by_role('heading', name='Falta el pago')).to_be_visible()
    # Un doble clic hizo un solo pedido.
    assert sql('SELECT COUNT(*) AS n FROM orders')[0]['n'] == 1
    page.get_by_role('button', name='Aprobar pago').click()
    expect(page.get_by_role('heading', name='Compra confirmada')).to_be_visible()
    expect(page.locator('[data-cuenta]')).to_be_hidden()
    page.get_by_label('Contraseña').fill('clave-segura')
    page.get_by_role('button', name='Crear cuenta').click()
    page.get_by_role('link', name='Ver todos tus pedidos').click()
    expect(page.get_by_text('2 × Silueta de lana, talla L')).to_be_visible()


def test_paying_on_wompi(app, wompi, store, visit, sql):
    app.config['PUBLIC_URL'] = store
    page = visit(MOBILE)
    assert page.context.request.post('/api/cart', data={'productId': 'p1', 'size': 'M'}).ok
    page.goto('/compra')
    for label, value in {'Correo': 'ana@correo.test', 'Nombre completo': 'Ana Ruiz', 'Teléfono': '3000000000', 'Dirección': 'Calle 1', 'Ciudad': 'Bogotá'}.items():
        page.get_by_label(label).fill(value)
    page.get_by_role('button', name='Continuar al pago').click()
    page.get_by_role('button', name='Ir a pagar').click()
    expect(page.get_by_role('heading', name='Wompi de mentira')).to_be_visible()
    assert '/pedido/' not in page.url
    page.get_by_role('link', name='PENDING').click()
    expect(page.get_by_role('heading', name='Estamos confirmando tu pago')).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    # El banco aprueba y la página se entera sola.
    wompi.pagos[0]['status'] = 'APPROVED'
    expect(page.get_by_role('heading', name='Compra confirmada')).to_be_visible(timeout=20000)
    expect(page.locator('[data-cuenta]')).to_be_hidden()


def test_login_joins_two_carts(visit, customer, sql):
    customer.post('/api/cart', json={'productId': 'p1', 'size': 'M', 'qty': 3})
    page = visit()
    page.goto('/prenda/silueta-de-lana')
    choose(page, 'M')
    page.get_by_role('button', name='Agregar al carrito').click()
    panel = page.get_by_role('dialog', name='Carrito')
    panel.get_by_role('button', name='Agregar una unidad').click()
    expect(panel.locator('.linea')).to_have_attribute('data-unidades', '2')
    page.goto('/entrar?volver=/prendas')
    page.get_by_label('Correo').fill(ACCOUNT['email'])
    page.get_by_label('Contraseña').fill(ACCOUNT['password'])
    page.get_by_role('button', name='Iniciar sesión').click()
    expect(page.get_by_text('tu carrito quedó con 4 porque no puedes llevar más')).to_be_visible()
    expect(page.locator('[data-cuenta]')).to_have_text('4')
    page.goto('/cuenta')
    page.get_by_role('button', name='Cerrar sesión').click()
    page.wait_for_url('**/')
    expect(page.locator('[data-cuenta]')).to_be_hidden()


def test_buying_from_a_look(visit, sql):
    sql("INSERT INTO looks (id,slug,title,image,image_alt,published) VALUES ('l','noche','Noche','/uploads/x.png','Persona con abrigo',1)")
    sql("INSERT INTO look_products (look_id,product_id,position) VALUES ('l','p4',1), ('l','p1',2)")
    page = visit(TABLET)
    page.goto('/lookbook')
    page.get_by_role('link', name='Noche').click()
    piece = page.locator('.look-prenda', has_text='Silueta de lana')
    choose(piece, 'L')
    piece.get_by_role('button', name='Agregar al carrito').click()
    expect(page.locator('#panel-carrito .linea')).to_have_attribute('data-nombre', 'Silueta de lana, talla L')


def test_drop_opens_with_the_page_open(visit, sql):
    page = visit(MOBILE)
    # El celular bloqueado detiene este reloj: la cuenta no puede depender de él.
    page.add_init_script('performance.now = () => 0')
    page.goto('/')
    sql("INSERT INTO collections (id,slug,name,published,opens_at) VALUES ('d','drop','Drop',1,%s)", (ahora() + timedelta(seconds=4),))
    sql("INSERT INTO collection_products (collection_id,product_id) VALUES ('d','p1')")
    page.goto('/prenda/silueta-de-lana')
    expect(page.get_by_role('button', name='Próximamente')).to_be_disabled()
    expect(page.get_by_text('Faltan 00:00:0')).to_be_visible()
    # Nadie recarga: la página se actualiza sola a la hora.
    expect(page.get_by_role('button', name='Agregar al carrito')).to_be_enabled(timeout=15000)


def test_keyboard_only(visit):
    page = visit()
    page.goto('/prenda/silueta-de-lana')
    page.keyboard.press('Tab')
    expect(page.get_by_role('link', name='Ir al contenido')).to_be_focused()
    page.keyboard.press('Enter')
    for _ in range(12):
        page.keyboard.press('Tab')
        if page.evaluate("document.activeElement.type === 'radio'"):
            break
    page.keyboard.press('Space')
    page.keyboard.press('ArrowRight')
    page.keyboard.press('Enter')
    panel = page.get_by_role('dialog', name='Carrito')
    expect(panel.get_by_text('Agregada al carrito.')).to_be_visible()
    assert page.evaluate("document.querySelector('#panel-carrito').contains(document.activeElement)")
    page.keyboard.press('Escape')
    expect(panel).to_be_hidden()
    # El foco vuelve a la ficha, no al comienzo de la página.
    assert page.evaluate("document.querySelector('[data-comprar]').contains(document.activeElement)")


def test_session_survives_a_link_from_another_site(visit, customer, store):
    page = visit(login={'email': ACCOUNT['email'], 'password': ACCOUNT['password']})
    page.context.route('http://otra.test/', lambda route: route.fulfill(body=f'<a href="{store}/cuenta">Ver</a>', content_type='text/html'))
    page.goto('http://otra.test/')
    page.get_by_role('link', name='Ver').click()
    expect(page.get_by_role('heading', name='Tu cuenta')).to_be_visible()


def test_back_button_shows_the_real_cart(visit):
    page = visit()
    page.goto('/prenda/silueta-de-lana')
    choose(page, 'M')
    page.get_by_role('button', name='Agregar al carrito').click()
    expect(page.locator('#panel-carrito .linea')).to_be_visible()
    page.goto('/carrito')
    page.locator('main').get_by_role('button', name='Eliminar').click()
    expect(page.locator('main').get_by_text('Tu carrito está vacío.')).to_be_visible()
    page.go_back()
    expect(page.locator('[data-cuenta]')).to_be_hidden()
    page.goto('/prendas')
    page.locator('[name=talla]').select_option('M')
    page.wait_for_url('**/prendas?talla=M')
    page.go_back()
    expect(page.locator('[name=talla]')).to_have_value('')


def test_cart_page_offers_undo(visit):
    page = visit(MOBILE)
    page.context.request.post('/api/cart', data={'productId': 'p1', 'size': 'M', 'qty': 2})
    page.goto('/carrito')
    cart = page.locator('main')
    cart.get_by_role('button', name='Eliminar').click()
    cart.get_by_role('button', name='Deshacer').click()
    expect(cart.locator('.linea')).to_have_attribute('data-unidades', '2')
    expect(cart.get_by_text('Volvió a tu carrito.')).to_be_visible()


def test_owner_publishes_a_piece(visit, tmp_path_factory):
    picture = tmp_path_factory.mktemp('fotos') / 'foto.jpg'
    picture.write_bytes(photo())
    page = visit(login=OWNER)
    page.goto('/panel/prendas/nueva')
    page.get_by_label('Nombre').fill('Jean baggy')
    page.get_by_label('Precio en pesos').fill('150000')
    page.locator('input[type=file]').set_input_files(picture)
    page.locator('[name=tallas_nuevas]').fill('30, 32')
    page.locator('[name=published]').check()
    page.get_by_role('button', name='Guardar prenda').click()
    expect(page.get_by_text('Cambios guardados.')).to_be_visible()
    page.goto('/panel/unidades')
    page.locator('input[name^=stock-]').first.fill('5')
    page.get_by_role('button', name='Guardar unidades').click()
    expect(page.get_by_text('Cambios guardados.')).to_be_visible()
    page.goto('/prenda/jean-baggy')
    expect(page.locator('.talla', has_text='30')).to_contain_text('Disponible')
    expect(page.locator('.talla', has_text='32')).to_contain_text('Próximamente')


PAGES = ['/', '/prendas', '/colecciones', '/coleccion/street', '/buscar', '/buscar?q=lana', '/prenda/silueta-de-lana', '/drops', '/drop/drop',
         '/lookbook', '/look/noche', '/carrito', '/compra', '/cuenta', '/no-existe', '/panel', '/panel/unidades', '/panel/prendas/p1', '/panel/colecciones',
         '/panel/colecciones/d', '/panel/looks', '/panel/looks/l', '/panel/medidas', '/panel/medidas/nueva', '/panel/envio', '/panel/pedidos']
# Los enlaces dentro de una frase no necesitan medir 44 px; los botones y campos sí.
PROBLEMS = '''() => {
  const found = [], shown = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().width > 1;
  if (document.documentElement.scrollWidth > innerWidth) found.push('se desborda a lo ancho');
  if (document.querySelectorAll('h1').length !== 1) found.push('no tiene un solo título');
  for (const e of document.querySelectorAll('button, .boton, select, input:not([type=hidden]), textarea')) {
    if (!shown(e)) continue;
    const box = (e.closest('label.casilla, label.talla') || e).getBoundingClientRect();
    if (e.type !== 'file' && box.height < 43.5) found.push('control bajo: ' + e.outerHTML.slice(0, 90));
    if (!e.matches('button, .boton') && !e.labels?.length && !e.ariaLabel) found.push('campo sin nombre: ' + e.outerHTML.slice(0, 90));
  }
  for (const e of document.querySelectorAll('img')) if (!e.hasAttribute('alt')) found.push('foto sin alt');
  for (const e of document.querySelectorAll('a, button')) if (shown(e) && !e.innerText.trim() && !e.ariaLabel && !e.querySelector('img[alt]')) found.push('sin nombre: ' + e.outerHTML.slice(0, 90));
  const ids = [...document.querySelectorAll('[id]')].map(e => e.id);
  if (new Set(ids).size !== ids.length) found.push('id repetido');
  return found;
}'''


@pytest.mark.parametrize('size', [MOBILE, TABLET, DESKTOP], ids=['celular', 'tableta', 'computador'])
def test_every_page_fits(visit, sql, size):
    sql("INSERT INTO collections (id,slug,name,published,opens_at) VALUES ('d','drop','Drop',1,%s)", (ahora() + timedelta(days=1),))
    sql("INSERT INTO collection_products (collection_id,product_id) VALUES ('d','p3')")
    sql("INSERT INTO looks (id,slug,title,image,image_alt,published) VALUES ('l','noche','Noche','/uploads/x.png','Persona con abrigo',1)")
    sql("INSERT INTO look_products (look_id,product_id) VALUES ('l','p4'), ('l','p1')")
    page = visit(size, login=OWNER)
    page.context.request.post('/api/cart', data={'productId': 'p1', 'size': 'M'})
    found = {}
    for path in PAGES:
        page.goto(path)
        problems = page.evaluate(PROBLEMS)
        if problems:
            found[path] = problems
    assert found == {}
