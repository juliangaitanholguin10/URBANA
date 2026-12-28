import io
import json
import re
import uuid
from urllib.parse import urlparse

from flask import Blueprint, current_app, jsonify, send_from_directory
from PIL import Image, ImageOps, UnidentifiedImageError

from . import inventario
from .db import fetch_all, fetch_one, run
from .security import ApiError, current_user, json_body, login_required, text, whole_number

bp = Blueprint('products', __name__)
UPLOAD_URL = re.compile(r'/uploads/[a-f0-9-]+\.(jpg|png|webp)', re.I)
MAX_IMAGE = 3 * 1024 * 1024
MAX_PIXELS = 40_000_000
WIDTHS = (400, 800, 1600)
PHOTO = re.compile(r'(/uploads/[a-f0-9-]{36})-1600\.webp')
BAD_PHOTO = 'Elige una imagen JPG, PNG o WebP válida.'


def products_json(rows, owner=False):
    """Prendas con sus tallas. Las unidades salen de variants; products.stock ya no se usa."""
    ids = [row['id'] for row in rows]
    sizes, sales = inventario.consultar(ids), inventario.ventas(ids)
    found = []
    for row in rows:
        opens_at, variants = sales[row['id']]['opens_at'], sizes[row['id']]
        found.append({
            **{key: row[key] for key in ('id', 'slug', 'name', 'category', 'price', 'image', 'description', 'shipping', 'payment', 'badge')},
            'gallery': json.loads(row['gallery']), 'sizes': [size['size'] for size in variants],
            'created_at': f"{row['created_at']:%Y-%m-%d %H:%M:%S}",
            'opensAt': f'{opens_at:%Y-%m-%dT%H:%M:%SZ}' if opens_at else None,
            'stock': 0 if opens_at else sum(size['available'] for size in variants),
            'variants': [{'id': size['id'], 'size': size['size'], 'stock': 0 if opens_at else size['available'], 'counted': size['counted'],
                          **({'count': size['count']} if owner else {})} for size in variants]})
    return found


def find_product(product_id):
    product = fetch_one('SELECT * FROM products WHERE id = %s', (product_id,))
    if not product:
        raise ApiError('No encontramos esta pieza.', 404)
    return product


def list_reviews(product_id):
    rows = fetch_all('SELECT id,name,rating,text,created_at FROM reviews WHERE product_id = %s ORDER BY created_at DESC', (product_id,))
    return [{'id': r['id'], 'name': r['name'], 'rating': r['rating'], 'text': r['text'],
             'date': f"{r['created_at']:%Y-%m-%d %H:%M:%S}"} for r in rows]


def is_image_url(value):
    if UPLOAD_URL.fullmatch(value):
        return True
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)


@bp.post('/api/products/<product_id>/reviews')
@login_required('Inicia sesión para publicar una reseña.')
def add_review(product_id):
    find_product(product_id)
    data, user = json_body(), current_user()
    rating, review = whole_number(data.get('rating'), 1, 5), text(data.get('text'), 400)
    if not review or rating is None:
        raise ApiError('Completa la reseña y selecciona una calificación.')
    name = text(data.get('name') or user['name'], 80)
    run('INSERT INTO reviews (id,product_id,user_id,name,rating,text) VALUES (%s,%s,%s,%s,%s,%s) '
        'ON DUPLICATE KEY UPDATE name=%s, rating=%s, text=%s, created_at=CURRENT_TIMESTAMP(6)',
        (str(uuid.uuid4()), product_id, user['id'], name, rating, review, name, rating, review))
    return jsonify(ok=True), 201


def procesar_foto(content):
    """Vuelve a generar la foto en tres anchos WebP y devuelve la dirección de la más grande."""
    if len(content) > MAX_IMAGE:
        raise ApiError('Cada imagen debe pesar menos de 3 MB.', 413)
    try:
        # Abrir solo lee la cabecera: el tamaño se revisa antes de gastar memoria.
        image = Image.open(io.BytesIO(content), formats=('JPEG', 'PNG', 'WEBP'))
        if image.width * image.height > MAX_PIXELS:
            raise ApiError('La imagen es demasiado grande. Usa una de máximo 40 megapíxeles.', 413)
        profile = image.info.get('icc_profile') if image.mode in ('RGB', 'RGBA', 'P') else None
        image = ImageOps.exif_transpose(image)
        image = image.convert('RGBA' if image.has_transparency_data else 'RGB')
    except Image.DecompressionBombError:
        raise ApiError('La imagen es demasiado grande. Usa una de máximo 40 megapíxeles.', 413)
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ApiError(BAD_PHOTO)
    folder, name = current_app.config['UPLOAD_DIR'], uuid.uuid4()
    url = f'/uploads/{name}-{WIDTHS[-1]}.webp'
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for width in WIDTHS:
            size = (width, max(1, round(image.height * width / image.width)))
            smaller = image.resize(size, Image.Resampling.LANCZOS) if width < image.width else image
            # Sin EXIF: una foto de celular puede traer la ubicación donde se tomó.
            smaller.save(folder / f'{name}-{width}.webp', 'WEBP', quality=82, method=4, icc_profile=profile, exif=b'')
    except (OSError, ValueError):
        borrar_foto(url)
        current_app.logger.exception('No se pudo guardar una foto')
        raise ApiError('No se guardó la foto. Revisa el espacio en disco e inténtalo de nuevo.', 507)
    return url


def borrar_foto(url):
    match = PHOTO.fullmatch(url)
    for width in WIDTHS if match else ():
        try:
            (current_app.config['UPLOAD_DIR'] / f"{match[1].removeprefix('/uploads/')}-{width}.webp").unlink(missing_ok=True)
        except OSError:
            current_app.logger.exception('No se pudo borrar una foto incompleta')


@bp.app_template_filter('srcset')
def srcset(url):
    match = PHOTO.fullmatch(url)
    return ', '.join(f'{match[1]}-{width}.webp {width}w' for width in WIDTHS) if match else ''


@bp.get('/uploads/<path:filename>')
def uploaded_file(filename):
    # Cada foto tiene un nombre único y nunca cambia.
    return send_from_directory(current_app.config['UPLOAD_DIR'], filename, max_age=31_536_000)
