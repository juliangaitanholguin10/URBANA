import urllib.parse

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from pymysql.err import OperationalError
from werkzeug.exceptions import HTTPException

from . import accounts, cart, orders, products, wompi
from .config import ROOT, check_wompi, load_config
from .db import close_db, connect, exclusive, migrate
from .security import ApiError
from .seed import seed

HTTP_MESSAGES = {404: 'No encontramos esta página.', 405: 'Ruta no encontrada.', 413: 'La solicitud supera el límite permitido.'}


def create_app(overrides=None):
    load_dotenv(ROOT / '.env')
    # Solo public/ es visible desde el navegador: el código, .env y las bases quedan fuera.
    app = Flask(__name__, static_folder=str(ROOT / 'public'), static_url_path='')
    app.config.update(load_config())
    app.config.update(overrides or {})
    check_wompi(app.config)
    app.config['MAX_CONTENT_LENGTH'] = 4_500_000
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    app.teardown_appcontext(close_db)
    for module in (accounts, products, cart, orders):
        app.register_blueprint(module.bp)

    @app.get('/')
    def index():
        return app.send_static_file('index.html')

    @app.get('/api/config')
    def public_config():
        number, message = app.config['WHATSAPP_NUMBER'], app.config['WHATSAPP_MESSAGE']
        link = f'https://wa.me/{number}' + (f'?text={urllib.parse.quote(message)}' if message else '') if number else None
        return jsonify(whatsapp=link, payments=wompi.is_configured(app.config), sandbox=app.config['WOMPI_ENV'] == 'sandbox')

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if request.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.errorhandler(ApiError)
    def api_error(error):
        return jsonify(error=error.message), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=HTTP_MESSAGES.get(error.code, 'No se pudo completar la solicitud.')), error.code

    @app.errorhandler(Exception)
    def unexpected(error):
        app.logger.exception('Error inesperado')
        return jsonify(error='No se pudo completar la solicitud.'), 500

    prepare_database(app.config)
    return app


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
    finally:
        connection.close()
