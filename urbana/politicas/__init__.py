"""Políticas de la tienda: el borrador incluido, el texto del dueño y cuáles son públicas."""
import hashlib
from pathlib import Path

from .. import inventario
from ..db import fetch_all, fetch_one, run, transaction
from ..security import ApiError

NOMBRES = {'envios': 'Envíos', 'cambios': 'Cambios y devoluciones', 'datos': 'Datos personales'}
PENDIENTE = '[COMPLETAR'
MAXIMO = 15_000
FRASES = {'compra': 'Autorizo a la tienda a usar mis datos para cobrar, entregar y atender mi pedido',
          'cuenta': 'Autorizo a la tienda a usar mis datos para manejar mi cuenta y mis pedidos',
          'reclamo': 'Autorizo a la tienda a usar mis datos para atender mi solicitud'}


def leer(slug):
    row = fetch_one('SELECT body, published_at FROM policies WHERE slug = %s', (slug,))
    body = row['body'] if row else (Path(__file__).parent / f'{slug}.txt').read_text(encoding='utf-8')
    return {'slug': slug, 'name': NOMBRES[slug], 'body': body, 'published_at': row and row['published_at'], 'faltan': body.count(PENDIENTE)}


def publicas():
    found = {row['slug'] for row in fetch_all('SELECT slug FROM policies WHERE published_at IS NOT NULL')}
    return [(slug, name) for slug, name in NOMBRES.items() if slug in found]


def guardar(slug, body, publicar):
    if not body:
        raise ApiError('Escribe el texto de la política.')
    if len(body) > MAXIMO:
        raise ApiError('El texto es demasiado largo. El máximo es de 15.000 caracteres.')
    if publicar and PENDIENTE in body:
        raise ApiError('Todavía hay datos marcados con [COMPLETAR]. Reemplázalos o quita esa parte antes de publicar.')
    now = inventario.ahora()
    with transaction():
        run('INSERT INTO policies (slug, body, published_at) VALUES (%s, %s, %s) ON DUPLICATE KEY UPDATE body = VALUES(body), published_at = VALUES(published_at)',
            (slug, body, now if publicar else None))
        if slug == 'datos' and publicar:
            run('INSERT IGNORE INTO policy_texts (id, body, created_at) VALUES (%s, %s, %s)', (huella(body), body, now))


def huella(body):
    return hashlib.sha256(body.encode()).hexdigest()


def version_de_datos():
    """Versión publicada de la política de datos, o None: sin ella no hay nada que autorizar."""
    row = fetch_one("SELECT body FROM policies WHERE slug = 'datos' AND published_at IS NOT NULL")
    return row and huella(row['body'])


def exigir_autorizacion(accepted):
    """La versión que aceptó el cliente. Tiene que ser la publicada ahora, para que la prueba diga lo que vio."""
    version = version_de_datos()
    if version and not accepted:
        raise ApiError('Autoriza el uso de tus datos para continuar.')
    if version and accepted != version:
        raise ApiError('La política de datos personales cambió. Recarga la página, revísala y vuelve a intentarlo.', 409)
    return version


def guardar_autorizacion(version, origen, email, user_id, order_id=None, claim_id=None):
    if version:
        run('INSERT INTO consents (email, user_id, order_id, claim_id, statement, text_id, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)',
            (email, user_id, order_id, claim_id, f'{FRASES[origen]}, según la política de datos personales.', version, inventario.ahora()))


def bloques(body):
    """Títulos con "## ", listas con "- " y párrafos separados por una línea vacía."""
    found = []
    for line in [*map(str.strip, body.splitlines()), '']:
        kind = 'titulo' if line.startswith('## ') else 'lista' if line.startswith('- ') else 'parrafo' if line else None
        content = line[3:] if kind == 'titulo' else line[2:] if kind == 'lista' else line
        if kind and kind != 'titulo' and found and found[-1][0] == kind:
            found[-1][1].append(content)
        else:
            found.append((kind, [content]))
    return [block for block in found if block[0]]
