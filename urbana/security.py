import hashlib
import hmac
import secrets
import time
from functools import wraps

from flask import current_app, g, jsonify, request

from .db import fetch_one, run

COOKIE = 'urbana_session'
SESSION_SECONDS = 7 * 24 * 60 * 60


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


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current_user():
    if 'user' not in g:
        token = request.cookies.get(COOKIE)
        g.user = token and fetch_one(
            'SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = %s AND s.expires_at > %s',
            (_token_hash(token), int(time.time() * 1000))) or None
    return g.user


def start_session(user):
    token, now = secrets.token_urlsafe(32), int(time.time() * 1000)
    run('DELETE FROM sessions WHERE expires_at < %s', (now,))
    run('INSERT INTO sessions (token_hash,user_id,expires_at) VALUES (%s,%s,%s)',
        (_token_hash(token), user['id'], now + SESSION_SECONDS * 1000))
    response = jsonify(user=public_user(user))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite='Strict',
                        secure=current_app.config['SECURE_COOKIES'])
    return response


def end_session():
    token = request.cookies.get(COOKIE)
    if token:
        run('DELETE FROM sessions WHERE token_hash = %s', (_token_hash(token),))
    response = jsonify(ok=True)
    response.delete_cookie(COOKIE, httponly=True, samesite='Strict')
    return response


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
