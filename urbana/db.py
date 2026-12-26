import re
from contextlib import contextmanager

import pymysql
from flask import current_app, g

from .config import ROOT

MIGRATIONS = ROOT / 'migrations'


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
    db.begin()
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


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
                cursor.execute(statement)
            cursor.execute('INSERT INTO schema_migrations (name) VALUES (%s)', (path.name,))
            applied.append(path.name)
    return applied
