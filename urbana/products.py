import base64
import binascii
import json
import re
import uuid
from urllib.parse import urlparse

from flask import Blueprint, current_app, jsonify, send_from_directory

from .db import fetch_all, fetch_one, run
from .security import ApiError, current_user, json_body, login_required, owner_required, text, whole_number

bp = Blueprint('products', __name__)
DATA_URL = re.compile(r'data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)')
UPLOAD_URL = re.compile(r'/uploads/[a-f0-9-]+\.(jpg|png|webp)', re.I)
EXTENSIONS = {'jpeg': 'jpg', 'png': 'png', 'webp': 'webp'}
MAX_IMAGE = 3 * 1024 * 1024


def product_json(row):
    return {**row, 'gallery': json.loads(row['gallery']), 'sizes': json.loads(row['sizes']),
            'created_at': f"{row['created_at']:%Y-%m-%d %H:%M:%S}"}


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


@bp.get('/api/products')
def list_products():
    return jsonify([product_json(row) for row in fetch_all('SELECT * FROM products ORDER BY created_at DESC, id DESC')])


@bp.post('/api/products')
@owner_required
def create_product():
    data = json_body()
    name, image = text(data.get('name'), 80), text(data.get('image'), 2000)
    price, stock = whole_number(data.get('price'), 1), whole_number(data.get('stock'))
    if not name or not is_image_url(image) or price is None or stock is None:
        raise ApiError('Revisa el nombre, la imagen, el precio y las unidades disponibles.')
    as_list = lambda key, limit: [text(item, limit) for item in data[key]] if isinstance(data.get(key), list) else []
    gallery = [item for item in as_list('gallery', 2000) if is_image_url(item)][:12]
    sizes = list(dict.fromkeys(filter(None, as_list('sizes', 12))))[:12]
    product_id = str(uuid.uuid4())
    run('INSERT INTO products (id,name,category,price,image,gallery,sizes,stock,description,shipping,payment,badge) '
        'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        (product_id, name, text(data.get('category'), 40) or 'Prendas', price, image, json.dumps(gallery), json.dumps(sizes), stock,
         text(data.get('description'), 1000), text(data.get('shipping'), 400), text(data.get('payment'), 400),
         text(data.get('badge'), 30) or 'NUEVO'))
    return jsonify(product_json(find_product(product_id))), 201


@bp.patch('/api/products/<product_id>')
@owner_required
def update_stock(product_id):
    stock = whole_number(json_body().get('stock'))
    if stock is None:
        raise ApiError('Las unidades deben ser un número igual o mayor que cero.')
    run('UPDATE products SET stock=%s WHERE id=%s', (stock, product_id))
    return jsonify(product_json(find_product(product_id)))


@bp.delete('/api/products/<product_id>')
@owner_required
def delete_product(product_id):
    run('DELETE FROM products WHERE id=%s', (product_id,))
    return jsonify(ok=True)


@bp.get('/api/products/<product_id>/reviews')
def get_reviews(product_id):
    return jsonify(list_reviews(product_id))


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
    return jsonify(list_reviews(product_id)), 201


@bp.post('/api/uploads')
@owner_required
def upload_image():
    match = DATA_URL.fullmatch(str(json_body().get('dataUrl') or ''))
    if not match:
        raise ApiError('Elige una imagen JPG, PNG o WebP válida.')
    try:
        content = base64.b64decode(match[2], validate=True)
    except binascii.Error:
        raise ApiError('Elige una imagen JPG, PNG o WebP válida.')
    if not content or len(content) > MAX_IMAGE:
        raise ApiError('Cada imagen debe pesar menos de 3 MB.', 413)
    folder = current_app.config['UPLOAD_DIR']
    folder.mkdir(parents=True, exist_ok=True)
    filename = f'{uuid.uuid4()}.{EXTENSIONS[match[1]]}'
    (folder / filename).write_bytes(content)
    return jsonify(url=f'/uploads/{filename}'), 201


@bp.get('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(current_app.config['UPLOAD_DIR'], filename)
