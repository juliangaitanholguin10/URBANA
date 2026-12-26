import json
import secrets
import uuid

from .security import hash_password

UNSPLASH = 'https://images.unsplash.com/photo-{}?auto=format&fit=crop&w=900&q=85'
INITIAL_PRODUCTS = [
    ('p1', 'Silueta de lana', 'Prendas', 329000, '1591047139829-d91aecb6caea', 'ESENCIAL'),
    ('p2', 'Camisa estructura', 'Prendas', 189000, '1596755094514-f87e34085b2c', 'NUEVO'),
    ('p3', 'Bolso forma', 'Accesorios', 245000, '1584917865442-de89df76afd3', 'EDICIÓN'),
    ('p4', 'Abrigo esencial', 'Prendas', 459000, '1539533018447-63fcce2678e3', 'ESENCIAL'),
]


def seed(connection, config):
    """Crea la cuenta del dueño y el catálogo inicial en una base nueva."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM users WHERE role = 'organizer' LIMIT 1")
        if not cursor.fetchone():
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
        if cursor.fetchone()['total'] == 0:
            for pid, name, category, price, photo, badge in INITIAL_PRODUCTS:
                cursor.execute(
                    'INSERT INTO products (id,name,category,price,image,gallery,sizes,stock,description,shipping,payment,badge) '
                    'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    (pid, name, category, price, UNSPLASH.format(photo), '[]', json.dumps(['S', 'M', 'L', 'XL']), 10,
                     'Silueta contemporánea, seleccionada para acompañarte todos los días.',
                     'Envío nacional. Tiempo estimado de 2 a 5 días hábiles.',
                     'Tarjeta débito y crédito, PSE y transferencia.', badge))
