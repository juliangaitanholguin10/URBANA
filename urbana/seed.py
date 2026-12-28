import json
import re
import secrets
import unicodedata
import uuid

from .security import hash_password

UNSPLASH = 'https://images.unsplash.com/photo-{}?auto=format&fit=crop&w=900&q=85'
INITIAL_PRODUCTS = [
    ('p1', 'Silueta de lana', 'Prendas', 329000, '1591047139829-d91aecb6caea', 'ESENCIAL'),
    ('p2', 'Camisa estructura', 'Prendas', 189000, '1596755094514-f87e34085b2c', 'NUEVO'),
    ('p3', 'Bolso forma', 'Accesorios', 245000, '1584917865442-de89df76afd3', 'EDICIÓN'),
    ('p4', 'Abrigo esencial', 'Prendas', 459000, '1539533018447-63fcce2678e3', 'ESENCIAL'),
]

INITIAL_SIZES = [('S', 2), ('M', 4), ('L', 3), ('XL', 1)]


def seed(connection, config):
    """Crea la cuenta del dueño y el catálogo inicial en una base nueva."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM users WHERE role = 'organizer' LIMIT 1")
        nueva = not cursor.fetchone()
        if nueva:
            email = (config['OWNER_EMAIL'] or 'organizador@urbana.co').lower()
            password = config['OWNER_PASSWORD'] or secrets.token_urlsafe(18)
            salt, digest = hash_password(password)
            cursor.execute('INSERT INTO users (id,name,email,salt,password_hash,role) VALUES (%s,%s,%s,%s,%s,%s)',
                           (str(uuid.uuid4()), config['OWNER_NAME'], email, salt, digest, 'organizer'))
            if not config['OWNER_EMAIL']:
                print(f'Correo inicial del dueño: {email}', flush=True)
            if not config['OWNER_PASSWORD']:
                print(f'Contraseña inicial del dueño (guárdala ahora): {password}', flush=True)
        cursor.execute('SELECT COUNT(*) AS total FROM products')
        # Solo en una base nueva: si el dueño borró las prendas de muestra, no vuelven al reiniciar.
        if nueva and cursor.fetchone()['total'] == 0:
            for pid, name, category, price, photo, badge in INITIAL_PRODUCTS:
                cursor.execute(
                    'INSERT INTO products (id,name,category,price,image,gallery,sizes,stock,description,shipping,payment,badge) '
                    'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    (pid, name, category, price, UNSPLASH.format(photo), '[]', json.dumps([size for size, _ in INITIAL_SIZES]),
                     sum(count for _, count in INITIAL_SIZES),
                     'Silueta contemporánea, seleccionada para acompañarte todos los días.',
                     'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.', '', badge))
                for position, (size, count) in enumerate(INITIAL_SIZES):
                    cursor.execute('INSERT INTO variants (id,product_id,size,position,stock) VALUES (%s,%s,%s,%s,%s)',
                                   (str(uuid.uuid4()), pid, size, position, count))


def slugify(name):
    plain = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', plain).strip('-')[:80] or 'prenda'


def free_slug(cursor, name, table='products'):
    base = slugify(name)
    cursor.execute(f'SELECT slug FROM {table} WHERE slug = %s OR slug LIKE %s', (base, f'{base}-%'))
    taken = {row['slug'] for row in cursor.fetchall()}
    return next(slug for slug in (base, *(f'{base}-{n}' for n in range(2, len(taken) + 3))) if slug not in taken)


def create_variants(cursor, product_id, sizes, stock):
    """Con una sola talla el total es de esa talla. Con varias, cada una queda por contar."""
    sizes = sizes or ['Única']
    for position, size in enumerate(sizes):
        cursor.execute('INSERT INTO variants (id,product_id,size,position,stock) VALUES (%s,%s,%s,%s,%s)',
                       (str(uuid.uuid4()), product_id, size, position, stock if len(sizes) == 1 else None))


def backfill(connection):
    """Completa los datos que venían sin enlace ni tallas. Repetirlo no cambia nada."""
    connection.begin()
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT id, name FROM products WHERE slug IS NULL ORDER BY created_at, id')
            for row in cursor.fetchall():
                cursor.execute('UPDATE products SET slug = %s WHERE id = %s', (free_slug(cursor, row['name']), row['id']))
            cursor.execute('SELECT id, sizes, stock FROM products p WHERE NOT EXISTS (SELECT 1 FROM variants v WHERE v.product_id = p.id)')
            for row in cursor.fetchall():
                create_variants(cursor, row['id'], list(dict.fromkeys(json.loads(row['sizes']))), row['stock'])
            cursor.execute('UPDATE order_items i JOIN variants v ON v.product_id = i.product_id AND v.size = i.size '
                           'SET i.variant_id = v.id WHERE i.variant_id IS NULL')
            cursor.execute("UPDATE orders o JOIN users u ON u.id = o.user_id SET o.email = u.email WHERE o.email = ''")
            # Los carritos anteriores se mueven, no se copian: así no reaparece lo que el cliente ya quitó.
            cursor.execute('SELECT DISTINCT user_id FROM cart_items')
            for row in cursor.fetchall():
                cursor.execute('INSERT INTO carts (id,user_id) VALUES (%s,%s) ON DUPLICATE KEY UPDATE id = id', (str(uuid.uuid4()), row['user_id']))
            cursor.execute('INSERT INTO cart_lines (cart_id,variant_id,qty,added_at) SELECT c.id, v.id, i.qty, i.added_at '
                           'FROM cart_items i JOIN carts c ON c.user_id = i.user_id '
                           'JOIN variants v ON v.product_id = i.product_id AND v.size = i.size '
                           'ON DUPLICATE KEY UPDATE qty = cart_lines.qty')
            cursor.execute('DELETE FROM cart_items')
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
