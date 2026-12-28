"""Servidor de producción. Funciona igual en Windows y Linux, detrás de un proxy que pone HTTPS."""
from waitress import create_server

HILOS = 16
MAXIMO_ENVIO = 21_000_000  # El panel acepta 20 MB en fotos; la tienda responde su propio mensaje al pasarse.


def crear_servidor(app, host, port):
    return create_server(
        app, host=host, port=port, threads=HILOS, max_request_body_size=MAXIMO_ENVIO, ident=None,
        # Waitress borra la IP que envía el proxy. Sin ella todos los clientes compartirían los límites de una sola conexión.
        # Con TRUSTED_PROXIES en 0 la tienda no la lee, así que se deja borrar.
        clear_untrusted_proxy_headers=not app.config['TRUSTED_PROXIES'])
