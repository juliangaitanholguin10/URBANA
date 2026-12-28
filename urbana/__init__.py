import logging
import secrets
import time
import urllib.parse

from dotenv import load_dotenv
from flask import Flask, current_app, g, has_request_context, jsonify, render_template, request
from flask.logging import default_handler
from flask_compress import Compress
from pymysql.err import InterfaceError, OperationalError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import accounts, cart, inventario, orders, pagos, panel, products, reclamos, tienda
from .config import ROOT, load_config
from .db import close_db, connect, exclusive, migrate
from .security import ApiError, check_origin
from .seed import backfill, seed

HTTP_MESSAGES = {404: 'No encontramos esta página.', 405: 'Ruta no encontrada.', 413: 'La solicitud supera el límite permitido.'}


def create_app(overrides=None):
    load_dotenv(ROOT / '.env')
    # Solo public/ es visible desde el navegador: el código, .env y las bases quedan fuera.
    app = Flask(__name__, static_folder=str(ROOT / 'public'), static_url_path='')
    app.config.update(load_config())
    app.config.update(overrides or {})
    app.config['MAX_CONTENT_LENGTH'] = 4_500_000
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    proxies = app.config['TRUSTED_PROXIES']
    if proxies:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies)
    Compress(app)
    app.teardown_appcontext(close_db)
    app.before_request(start_request)
    app.before_request(check_origin)
    for module in (accounts, products, cart, orders, pagos, tienda, reclamos, panel):
        app.register_blueprint(module.bp)

    prepare_log(app)
    number, message = app.config['WHATSAPP_NUMBER'], app.config['WHATSAPP_MESSAGE']
    app.jinja_env.globals['whatsapp'] = number and f'https://wa.me/{number}' + (f'?text={urllib.parse.quote(message)}' if message else '')

    @app.get('/salud')
    def health():
        """Para el vigilante del servidor: 200 si la tienda puede vender, 503 si no hay base."""
        try:
            drift = inventario.desfase_reloj()
        except (OperationalError, InterfaceError):
            app.logger.exception('MySQL no respondió')
            return jsonify(estado='caida', base='sin respuesta'), 503
        return jsonify(estado='ok' if drift <= inventario.DESFASE_MAXIMO else 'revisar', base='ok', desfase_segundos=drift)

    @app.after_request
    def headers(response):
        log_request(response)
        response.headers['X-Request-ID'] = g.solicitud
        response.headers['X-Content-Type-Options'] = 'nosniff'
        # La dirección de un pedido lleva su clave: ningún otro sitio debe recibirla.
        response.headers['Referrer-Policy'] = 'same-origin'
        if request.path.startswith('/api/') or request.path == '/salud':
            response.headers['Cache-Control'] = 'no-store'
        elif response.mimetype == 'text/html':
            # La página puede llevar el carrito o el panel de alguien: ninguna caché compartida la guarda.
            response.headers['Cache-Control'] = 'private, no-cache'
        return response

    @app.errorhandler(ApiError)
    def api_error(error):
        g.motivo = type(error).__name__
        return failure(error.message, error.status)

    @app.errorhandler(HTTPException)
    def http_error(error):
        return failure(HTTP_MESSAGES.get(error.code, 'No se pudo completar la solicitud.'), error.code)

    @app.errorhandler(OperationalError)
    @app.errorhandler(InterfaceError)
    def database_down(error):
        app.logger.exception('MySQL no respondió')
        return failure('La tienda no está disponible en este momento. Inténtalo en unos minutos.', 503)

    @app.errorhandler(Exception)
    def unexpected(error):
        app.logger.exception('Error inesperado')
        return failure('No se pudo completar la solicitud.', 500)

    prepare_database(app.config)
    return app


class RequestId(logging.Filter):
    def filter(self, record):
        record.solicitud = g.get('solicitud', '-') if has_request_context() else '-'
        return True


REQUEST_ID = RequestId()


def prepare_log(app):
    default_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s [%(solicitud)s] %(message)s'))
    app.logger.addFilter(REQUEST_ID)
    app.logger.setLevel(logging.INFO)


def start_request():
    g.solicitud, g.inicio = secrets.token_hex(4), time.perf_counter()


def log_request(response):
    """Una línea por solicitud con la forma de la ruta y no sus valores: la dirección de un pedido lleva su clave."""
    if response.status_code < 400 and request.endpoint in ('static', 'products.uploaded_file', 'health'):
        return
    current_app.logger.info('%s %s %s %d ms%s', request.method, request.url_rule or 'ruta desconocida', response.status_code,
                            (time.perf_counter() - g.inicio) * 1000, f' {g.motivo}' if g.get('motivo') else '')


def failure(message, status):
    """Las rutas /api/ responden JSON; las páginas, HTML."""
    if status >= 500 and status != 507:
        message += f' Si sigue pasando, danos este código: {g.solicitud}.'
    if request.path.startswith('/api/'):
        return jsonify(error=message), status
    page = {'status': status, 'message': message}
    if status < 500:
        try:
            return render_template('error.html', **page), status
        except (OperationalError, InterfaceError):
            current_app.logger.exception('MySQL no respondió')
    # Sin MySQL la página se dibuja igual, solo que sin las colecciones del menú.
    return render_template('error.html', **page, sin_base=True), status


def prepare_database(config):
    """Aplica las migraciones pendientes y los datos iniciales al arrancar."""
    try:
        connection = connect(config)
    except OperationalError as error:
        raise SystemExit(f'No se pudo conectar con MySQL: {error.args[-1]}. Revisa los datos MYSQL_ del archivo .env.')
    try:
        with exclusive(connection):
            migrate(connection)
            seed(connection, config)
            backfill(connection)
    finally:
        connection.close()
