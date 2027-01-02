import io
import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from dotenv import load_dotenv
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from urbana import create_app  # noqa: E402
from wompi_falso import LLAVES, WompiFalso  # noqa: E402
from urbana.config import ROOT, load_config  # noqa: E402
from urbana.db import MIGRATIONS, connect  # noqa: E402

OWNER = {'email': 'dueno@urbana.test', 'password': 'clave-del-dueno'}
DATABASE = os.environ.get('MYSQL_TEST_DATABASE', 'urbana_test')
if not DATABASE.endswith('_test'):
    raise RuntimeError('Las pruebas borran las tablas: MYSQL_TEST_DATABASE debe terminar en _test.')


def photo(kind='JPEG', size=(1000, 1250), **extra):
    data = io.BytesIO()
    Image.new('RGB', size, (180, 40, 40)).save(data, kind, **extra)
    return data.getvalue()


def drop_tables(config):
    connection = connect(config)
    with connection.cursor() as cursor:
        cursor.execute('SET FOREIGN_KEY_CHECKS = 0')
        cursor.execute('SHOW TABLES')
        for row in cursor.fetchall():
            cursor.execute(f'DROP TABLE `{next(iter(row.values()))}`')
    connection.close()


@pytest.fixture
def settings(tmp_path):
    return {
        'TESTING': True, 'MYSQL_DATABASE': DATABASE, 'UPLOAD_DIR': tmp_path,
        'OWNER_EMAIL': OWNER['email'], 'OWNER_PASSWORD': OWNER['password'],
        'TRUSTED_PROXIES': 0, 'DEVELOPMENT': True, 'SECURE_COOKIES': False, 'SIMULATED_PAYMENTS': True,
        'WHATSAPP_NUMBER': '', 'WHATSAPP_MESSAGE': '', 'SMTP_HOST': '',
        # Las llaves reales de .env nunca llegan a las pruebas.
        'WOMPI_PUBLIC_KEY': '', 'WOMPI_PRIVATE_KEY': '', 'WOMPI_INTEGRITY_SECRET': '', 'WOMPI_EVENTS_SECRET': '', 'WOMPI_API': 'http://127.0.0.1:9',
    }


@pytest.fixture
def empty_db(settings):
    load_dotenv(ROOT / '.env')
    config = {**load_config(), **settings}
    drop_tables(config)
    return config


def clear_rows(config):
    """Vacía las tablas sin volver a crearlas. Devuelve False si hay que empezar de cero."""
    connection = connect(config)
    with connection.cursor() as cursor:
        cursor.execute('SHOW TABLES')
        tables = {next(iter(row.values())) for row in cursor.fetchall()}
        ready = 'schema_migrations' in tables
        if ready:
            cursor.execute('SELECT name FROM schema_migrations')
            ready = {row['name'] for row in cursor.fetchall()} == {path.name for path in MIGRATIONS.glob('*.sql')}
        if ready:
            cursor.execute('SET FOREIGN_KEY_CHECKS = 0')
            for table in tables - {'schema_migrations'}:
                cursor.execute(f'DELETE FROM `{table}`')
            # Vuelve a aplicarse al arrancar: trae las colecciones iniciales.
            cursor.execute("DELETE FROM schema_migrations WHERE name = '006_colecciones.sql'")
    connection.close()
    return ready


@pytest.fixture(scope='session')
def fresh():
    """La primera prueba siempre crea las tablas con las migraciones de ahora."""
    return {'done': False}


@pytest.fixture
def app(settings, fresh):
    load_dotenv(ROOT / '.env')
    config = {**load_config(), **settings}
    if not (fresh['done'] and clear_rows(config)):
        drop_tables(config)
    fresh['done'] = True
    app = create_app(settings)
    app.testing = False  # Los errores inesperados responden 500, como en la tienda real.
    return app


@pytest.fixture
def sql(app):
    connection = connect(app.config)

    def query(statement, params=()):
        with connection.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.fetchall()
    yield query
    connection.close()


@pytest.fixture
def count(sql):
    """Fija las unidades contadas de una talla."""
    return lambda product_id, size, stock: sql('UPDATE variants SET stock = %s WHERE product_id = %s AND size = %s', (stock, product_id, size))


@pytest.fixture
def clock(monkeypatch):
    """Mueve la hora de la tienda sin esperar."""
    from urbana import inventario
    real, shift = inventario.ahora, [timedelta()]
    monkeypatch.setattr(inventario, 'ahora', lambda: real() + shift[0])

    def move(**delta):
        shift[0] += timedelta(**delta)
    return move


@pytest.fixture
def wompi(app):
    """La tienda conectada a un Wompi de mentira en esta máquina."""
    falso = WompiFalso()
    app.config.update(LLAVES, SIMULATED_PAYMENTS=False, WOMPI_ENV='test', PUBLIC_URL='http://localhost',
                      WOMPI_API=f'{falso.url}/v1', WOMPI_CHECKOUT=f'{falso.url}/p/')
    connection = connect(app.config)
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO shipping_rate (id, price) VALUES (1, 0)')
    connection.close()
    yield falso
    falso.server.shutdown()


@pytest.fixture
def owner(app):
    client = app.test_client()
    assert client.post('/api/auth/login', json=OWNER).status_code == 200
    return client


@pytest.fixture
def customer(app):
    client = app.test_client()
    assert client.post('/api/auth/register', json={'name': 'Ana', 'email': 'ana@correo.test', 'password': 'clave-segura'}).status_code == 200
    return client
