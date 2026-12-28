"""El servidor de producción de verdad: compresión, IP del cliente y arranque."""
import gzip
import threading
import urllib.error
import urllib.request

import pytest

from urbana import create_app
from urbana.config import load_config
from urbana.servidor import crear_servidor


@pytest.fixture
def serve(settings, app):
    servers = []

    def start(**extra):
        store = create_app({**settings, **extra})
        server = crear_servidor(store, '127.0.0.1', 0)
        threading.Thread(target=server.run, daemon=True).start()
        servers.append(server)

        def ask(path, data=None, **headers):
            request = urllib.request.Request(f'http://127.0.0.1:{server.effective_port}{path}', data=data, headers=headers)
            try:
                return urllib.request.urlopen(request, timeout=10)
            except urllib.error.HTTPError as error:
                return error
        return ask
    yield start
    for server in servers:
        server.close()


def test_text_travels_compressed(serve):
    ask = serve()
    for path in ('/', '/css/tienda.css', '/js/tienda.js'):
        plain = ask(path, **{'Accept-Encoding': 'identity'}).read()
        packed = ask(path, **{'Accept-Encoding': 'gzip'})
        body = packed.read()
        assert packed.headers['Content-Encoding'] == 'gzip' and len(body) < len(plain) / 2
        assert len(gzip.decompress(body)) == len(plain)
    # Una foto ya viene comprimida.
    assert ask('/assets/emblema.webp', **{'Accept-Encoding': 'gzip'}).headers['Content-Encoding'] is None
    known = ask('/css/tienda.css', **{'Accept-Encoding': 'gzip'}).headers['ETag']
    assert ask('/css/tienda.css', **{'Accept-Encoding': 'gzip', 'If-None-Match': known}).status == 304
    assert 'waitress' not in str(ask('/').headers).lower()


@pytest.mark.parametrize('proxies, seen', [(1, '203.0.113.9'), (0, '127.0.0.1')])
def test_client_address_behind_a_proxy(serve, sql, proxies, seen):
    ask = serve(TRUSTED_PROXIES=proxies)
    # El primero lo inventó el cliente; el último lo agregó el proxy.
    answer = ask('/api/auth/login', b'{"email": "x@y.test", "password": "no"}', **{'X-Forwarded-For': '9.9.9.9, 203.0.113.9'})
    assert answer.status == 401
    assert [row['ip'] for row in sql('SELECT ip FROM login_attempts')] == [seen]


def test_production_mode(monkeypatch):
    monkeypatch.setenv('URBANA_ENV', 'production')
    monkeypatch.delenv('HOST', raising=False)
    config = load_config()
    assert config['HOST'] == '127.0.0.1' and config['SECURE_COOKIES'] and not config['SIMULATED_PAYMENTS']
    monkeypatch.setenv('URBANA_ENV', 'produccion')
    with pytest.raises(SystemExit, match='development o production'):
        load_config()
