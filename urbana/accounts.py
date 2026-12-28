import uuid

from flask import Blueprint, jsonify
from pymysql.err import IntegrityError

from . import politicas
from .cart import fusionar, olvidar_invitado
from .db import fetch_one, run, transaction
from .orders import enlazar_pedido
from .security import (EMAIL, ApiError, count_attempt, current_user, end_other_sessions, end_session, hash_password, json_body, owner_required,
                       password_matches, public_user, start_session, text)

bp = Blueprint('accounts', __name__, url_prefix='/api')


@bp.post('/auth/register')
def register():
    data = json_body()
    name, email, password = text(data.get('name'), 80), text(data.get('email'), 254).lower(), str(data.get('password') or '')
    if not name or not EMAIL.match(email) or len(password) < 8:
        raise ApiError('Ingresa un nombre, correo válido y contraseña de al menos 8 caracteres.')
    accepted = politicas.exigir_autorizacion(data.get('privacy'))
    salt, digest = hash_password(password)
    user = {'id': str(uuid.uuid4()), 'name': name, 'email': email, 'role': 'customer'}
    try:
        with transaction():
            run('INSERT INTO users (id,name,email,salt,password_hash,role) VALUES (%s,%s,%s,%s,%s,%s)',
                (user['id'], name, email, salt, digest, 'customer'))
            politicas.guardar_autorizacion(accepted, 'cuenta', email, user['id'])
    except IntegrityError:
        raise ApiError('Ese correo ya está registrado.', 409)
    # Quien acaba de comprar sin cuenta guarda ese pedido con la clave de su enlace, nunca por el correo.
    enlazar_pedido(user['id'], data.get('reference'), data.get('key'))
    return start_session(user, notices=fusionar(user['id']))


@bp.post('/auth/login')
def login():
    data = json_body()
    email = text(data.get('email'), 254).lower()
    forget_attempts = count_attempt(email)
    account = fetch_one('SELECT * FROM users WHERE email = %s', (email,))
    if not account or not password_matches(str(data.get('password') or ''), account):
        raise ApiError('Correo o contraseña incorrectos.', 401)
    forget_attempts()
    return start_session(account, notices=fusionar(account['id']))


@bp.post('/auth/logout')
def logout():
    olvidar_invitado()
    return end_session()


@bp.patch('/owner/profile')
@owner_required
def owner_profile():
    data, account = json_body(), current_user()
    email, new_password = text(data.get('email'), 254).lower(), str(data.get('password') or '')
    if not EMAIL.match(email):
        raise ApiError('Ingresa un correo válido.')
    if not password_matches(str(data.get('currentPassword') or ''), account):
        raise ApiError('La contraseña actual no coincide.', 401)
    if new_password and len(new_password) < 8:
        raise ApiError('La nueva contraseña debe tener al menos 8 caracteres.')
    salt, digest = hash_password(new_password) if new_password else (account['salt'], account['password_hash'])
    try:
        run('UPDATE users SET email=%s, salt=%s, password_hash=%s WHERE id=%s', (email, salt, digest, account['id']))
    except IntegrityError:
        raise ApiError('Ese correo ya está en uso.', 409)
    if new_password:
        end_other_sessions(account['id'])
    return jsonify(user=public_user({**account, 'email': email}))
