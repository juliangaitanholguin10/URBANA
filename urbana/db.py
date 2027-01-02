import re
from contextlib import contextmanager
from functools import wraps

import pymysql
from flask import current_app, g

from .config import ROOT

MIGRATIONS = ROOT / 'migrations'
DEADLOCK, LOCK_TIMEOUT, DUPLICATE_COLUMN = 1213, 1205, 1060


def connect(config):
    return pymysql.connect(
        host=config['MYSQL_HOST'], port=config['MYSQL_PORT'], user=config['MYSQL_USER'],
        password=config['MYSQL_PASSWORD'], database=config['MYSQL_DATABASE'],
        charset='utf8mb4', cursorclass=pymysql.cursors.DictCursor, autocommit=True,
        connect_timeout=5, init_command="SET time_zone = '+00:00'")


def get_db():
    if 'db' not in g:
        g.db = connect(current_app.config)
    return g.db


def close_db(_error=None):
    connection = g.pop('db', None)
    if connection:
        connection.close()


def run(sql, params=()):
    """Ejecuta una escritura y devuelve el cursor."""
    cursor = get_db().cursor()
    cursor.execute(sql, params)
    return cursor


def fetch_all(sql, params=()):
    return run(sql, params).fetchall()


def fetch_one(sql, params=()):
    return run(sql, params).fetchone()


@contextmanager
def transaction():
    db = get_db()
    # Cada lectura ve lo último confirmado: tras bloquear una talla, la suma de reservas está al día.
    run('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
    db.begin()
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def retry_deadlock(view):
    """Repite hasta dos veces una operación que MySQL deshizo por un bloqueo cruzado."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        for last in (False, False, True):
            try:
                return view(*args, **kwargs)
            except pymysql.err.OperationalError as error:
                if error.args[0] != DEADLOCK or last:
                    raise
    return wrapped


@contextmanager
def exclusive(connection):
    """Evita que varios procesos preparen la base al mismo tiempo."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK('urbana_preparar', 30) AS ok")
        if not cursor.fetchone()['ok']:
            raise RuntimeError('Otro proceso sigue preparando la base de datos.')
        try:
            yield
        finally:
            cursor.execute("SELECT RELEASE_LOCK('urbana_preparar')")


@contextmanager
def en_fila(name):
    """Una solicitud a la vez para el mismo nombre, también entre procesos. MySQL admite nombres de hasta 64 caracteres."""
    if not fetch_one('SELECT GET_LOCK(%s, 10) AS ok', (name,))['ok']:
        raise pymysql.err.OperationalError(LOCK_TIMEOUT, 'Otra solicitud de la misma conexión no terminó a tiempo.')
    try:
        yield
    finally:
        run('SELECT RELEASE_LOCK(%s)', (name,))


def migrate(connection):
    """Aplica las migraciones pendientes y devuelve sus nombres."""
    applied = []
    with connection.cursor() as cursor:
        cursor.execute('CREATE TABLE IF NOT EXISTS schema_migrations ('
                       'name VARCHAR(120) NOT NULL PRIMARY KEY, '
                       'applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        cursor.execute('SELECT name FROM schema_migrations')
        done = {row['name'] for row in cursor.fetchall()}
        for path in sorted(MIGRATIONS.glob('*.sql')):
            if path.name in done:
                continue
            sql = re.sub(r'^\s*--.*$', '', path.read_text(encoding='utf-8'), flags=re.M)
            for statement in filter(None, (part.strip() for part in sql.split(';'))):
                try:
                    cursor.execute(statement)
                except pymysql.err.OperationalError as error:
                    # Un ALTER se aplica entero o nada: si la columna existe, solo faltó anotar el archivo.
                    if error.args[0] != DUPLICATE_COLUMN:
                        raise
            cursor.execute('INSERT INTO schema_migrations (name) VALUES (%s)', (path.name,))
            applied.append(path.name)
    return applied
