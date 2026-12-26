import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from urbana import create_app  # noqa: E402
from urbana.db import connect  # noqa: E402

OWNER = {'email': 'dueno@urbana.test', 'password': 'clave-del-dueno'}
DATABASE = os.environ.get('MYSQL_TEST_DATABASE', 'urbana_test')
if not DATABASE.endswith('_test'):
    raise RuntimeError('Las pruebas borran las tablas: MYSQL_TEST_DATABASE debe terminar en _test.')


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
        'WOMPI_ENV': 'sandbox', 'WOMPI_PUBLIC_KEY': 'pub_test_x', 'WOMPI_INTEGRITY_SECRET': 'test_integrity_x',
        'WOMPI_EVENTS_SECRET': 'test_events_x', 'PUBLIC_URL': '', 'SECURE_COOKIES': False,
        'WHATSAPP_NUMBER': '', 'WHATSAPP_MESSAGE': '',
    }


@pytest.fixture
def empty_db(settings):
    from dotenv import load_dotenv
    from urbana.config import ROOT, load_config
    load_dotenv(ROOT / '.env')
    config = {**load_config(), **settings}
    drop_tables(config)
    return config


@pytest.fixture
def app(empty_db, settings):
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
def owner(app):
    client = app.test_client()
    assert client.post('/api/auth/login', json=OWNER).status_code == 200
    return client


@pytest.fixture
def customer(app):
    client = app.test_client()
    assert client.post('/api/auth/register', json={'name': 'Ana', 'email': 'ana@correo.test', 'password': 'clave-segura'}).status_code == 200
    return client
