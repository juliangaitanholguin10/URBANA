import hashlib
import hmac
import ipaddress
import re
import secrets
import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlparse

from flask import current_app, g, jsonify, request

from .db import fetch_one, retry_deadlock, run

COOKIE = 'urbana_session'
EMAIL = re.compile(r'^\S+@\S+\.\S+$')
SESSION_SECONDS = 7 * 24 * 60 * 60
ATTEMPT_WINDOW = timedelta(minutes=15)
ATTEMPTS_PER_ACCOUNT = 5
# Más alto porque muchos celulares comparten una misma IP.
ATTEMPTS_PER_IP = 50


class ApiError(Exception):
    """Error con un mensaje que se puede mostrar al cliente."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def hash_password(password, salt=None):
    # Mismo algoritmo del servidor anterior: las cuentas importadas siguen sirviendo.
    salt = salt or secrets.token_hex(16)
    return salt, hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 260000, 32).hex()


def password_matches(password, account):
    return hmac.compare_digest(hash_password(password, account['salt'])[1], account['password_hash'])


def public_user(user):
    return {key: user[key] for key in ('id', 'name', 'email', 'role')}


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip():
    """IP de quien visita. En IPv6 cada casa recibe millones de direcciones: se cuenta la red /64."""
    address = request.remote_addr or ''
    if ':' not in address:
        return address
    try:
        found = ipaddress.IPv6Address(address.split('%')[0])
    except ValueError:
        return address[:45]
    return str(found.ipv4_mapped or ipaddress.IPv6Network((found, 64), strict=False).network_address)


def current_user():
    if 'user' not in g:
        token = request.cookies.get(COOKIE)
        g.user = token and fetch_one(
            'SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = %s AND s.expires_at > %s',
            (token_hash(token), int(time.time() * 1000))) or None
    return g.user


def start_session(user, **extra):
    token, now = secrets.token_urlsafe(32), int(time.time() * 1000)
    run('DELETE FROM sessions WHERE expires_at < %s', (now,))
    run('INSERT INTO sessions (token_hash,user_id,expires_at) VALUES (%s,%s,%s)',
        (token_hash(token), user['id'], now + SESSION_SECONDS * 1000))
    response = jsonify(user=public_user(user), **extra)
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite='Lax',
                        secure=current_app.config['SECURE_COOKIES'])
    return response


def end_session():
    token = request.cookies.get(COOKIE)
    if token:
        run('DELETE FROM sessions WHERE token_hash = %s', (token_hash(token),))
    response = jsonify(ok=True)
    response.delete_cookie(COOKIE, httponly=True, samesite='Lax')
    return response


def end_other_sessions(user_id):
    """Cierra las demás sesiones de la cuenta: quien tenía la contraseña anterior queda fuera."""
    run('DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s', (user_id, token_hash(request.cookies[COOKIE])))


def check_origin():
    """Rechaza cambios pedidos desde otra página web. Complementa a la cookie Lax."""
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return
    origin = request.headers.get('Origin')
    foreign = urlparse(origin).netloc != request.host if origin else request.headers.get('Sec-Fetch-Site', 'none') not in ('same-origin', 'none')
    if foreign:
        raise ApiError('La solicitud vino de otra página. Vuelve a intentarlo desde la tienda.', 403)


@retry_deadlock
def count_attempt(email):
    """Anota un intento de inicio de sesión y frena al que ya falló demasiado. Devuelve cómo borrarlo si acierta."""
    from .inventario import ahora
    now, email_hash, ip = ahora(), token_hash(email), client_ip()
    since = now - ATTEMPT_WINDOW
    run('DELETE FROM login_attempts WHERE created_at <= %s', (since,))
    # Se anota antes de comprobar la clave: varios intentos a la vez también cuentan.
    attempt = run('INSERT INTO login_attempts (email_hash,ip,created_at) VALUES (%s,%s,%s)', (email_hash, ip, now)).lastrowid
    totals = fetch_one('SELECT COUNT(*) AS ip_total, COALESCE(SUM(email_hash = %s), 0) AS account_total '
                       'FROM login_attempts WHERE ip = %s AND created_at > %s', (email_hash, ip, since))
    if totals['account_total'] > ATTEMPTS_PER_ACCOUNT or totals['ip_total'] > ATTEMPTS_PER_IP:
        run('DELETE FROM login_attempts WHERE id = %s', (attempt,))
        raise ApiError('Demasiados intentos. Espera 15 minutos y vuelve a intentarlo.', 429)
    return retry_deadlock(lambda: run('DELETE FROM login_attempts WHERE email_hash = %s AND ip = %s', (email_hash, ip)))


def login_required(message='Inicia sesión para continuar.'):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user():
                raise ApiError(message, 401)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user or user['role'] != 'organizer':
            raise ApiError('Solo el dueño puede gestionar el inventario.', 403)
        return view(*args, **kwargs)
    return wrapped


def json_body():
    data = request.get_json(force=True, silent=True) if request.data else {}
    if not isinstance(data, dict):
        raise ApiError('La solicitud no tiene un formato válido.')
    return data


def text(value, limit=500):
    return str('' if value is None else value).strip()[:limit]


def whole_number(value, minimum=0, maximum=4_000_000_000):
    """Entero dentro del rango, o None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not number.is_integer() or not minimum <= number <= maximum:
        return None
    return int(number)
