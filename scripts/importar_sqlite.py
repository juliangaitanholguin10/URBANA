"""Copia los datos del archivo urbana.sqlite anterior a MySQL. No modifica el archivo.

Uso, antes de abrir la tienda por primera vez con MySQL:
    python scripts/importar_sqlite.py ruta/a/urbana.sqlite
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

from urbana.config import ROOT, load_config  # noqa: E402
from urbana.db import connect, migrate  # noqa: E402
from urbana.seed import backfill  # noqa: E402

TABLES = {
    'users': ('id', 'name', 'email', 'salt', 'password_hash', 'role'),
    'products': ('id', 'name', 'category', 'price', 'image', 'gallery', 'sizes', 'stock', 'description',
                 'shipping', 'payment', 'badge', 'created_at'),
    'reviews': ('id', 'product_id', 'user_id', 'name', 'rating', 'text', 'created_at'),
}


def import_sqlite(path, connection):
    """Copia las tablas en una sola transacción y devuelve cuántas filas pasó de cada una."""
    source = sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode=ro', uri=True)
    migrate(connection)
    copied = {}
    with connection.cursor() as cursor:
        for table in TABLES:
            cursor.execute(f'SELECT COUNT(*) AS total FROM {table}')
            if cursor.fetchone()['total']:
                raise SystemExit(f'La tabla {table} de MySQL ya tiene datos. Usa una base vacía para no mezclar ni pisar información.')
        connection.begin()
        try:
            for table, columns in TABLES.items():
                rows = [list(row) for row in source.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY rowid")]
                if table == 'users':
                    for row in rows:
                        row[2] = row[2].lower()
                if rows:
                    cursor.executemany(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join(['%s'] * len(columns))})", rows)
                copied[table] = len(rows)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    source.close()
    backfill(connection)
    return copied


if __name__ == '__main__':
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
        raise SystemExit(__doc__)
    load_dotenv(ROOT / '.env')
    for table, total in import_sqlite(sys.argv[1], connect(load_config())).items():
        print(f'{table}: {total} filas copiadas')
