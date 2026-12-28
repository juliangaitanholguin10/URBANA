import logging

from urbana import create_app

app = create_app()

if __name__ == '__main__':
    host, port = app.config['HOST'], app.config['PORT']
    if app.config['DEVELOPMENT']:
        print(f'URBANA disponible en http://localhost:{port}', flush=True)
        # Su registro escribe la dirección completa, y la de un pedido lleva su clave. La tienda escribe el suyo sin ella.
        logging.getLogger('werkzeug').setLevel(logging.WARNING)
        app.run(host=host, port=port)
    else:
        from urbana.servidor import crear_servidor
        server = crear_servidor(app, host, port)
        print(f'URBANA en producción, escuchando en {host}:{port}', flush=True)
        server.run()
