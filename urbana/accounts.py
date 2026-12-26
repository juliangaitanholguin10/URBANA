import re
import uuid

from flask import Blueprint, jsonify
from pymysql.err import IntegrityError

from .db import fetch_one, run
from .security import (ApiError, current_user, end_session, hash_password, json_body, owner_required,
                       password_matches, public_user, start_session, text)

bp = Blueprint('accounts', __name__, url_prefix='/api')
EMAIL = re.compile(r'^\S+@\S+\.\S+$')


@bp.get('/session')
def session():
    user = current_user()
    return jsonify(user=public_user(user) if user else None)


@bp.post('/auth/register')
def register():
    data = json_body()
    name, email, password = text(data.get('name'), 80), text(data.get('email'), 254).lower(), str(data.get('password') or '')
    if not name or not EMAIL.match(email) or len(password) < 8:
        raise ApiError('Ingresa un nombre, correo válido y contraseña de al menos 8 caracteres.')
    salt, digest = hash_password(password)
    user = {'id': str(uuid.uuid4()), 'name': name, 'email': email, 'role': 'customer'}
    try:
        run('INSERT INTO users (id,name,email,salt,password_hash,role) VALUES (%s,%s,%s,%s,%s,%s)',
            (user['id'], name, email, salt, digest, 'customer'))
    except IntegrityError:
        raise ApiError('Ese correo ya está registrado.', 409)
    return start_session(user)


@bp.post('/auth/login')
def login():
    data = json_body()
    account = fetch_one('SELECT * FROM users WHERE email = %s', (text(data.get('email'), 254).lower(),))
    if not account or not password_matches(str(data.get('password') or ''), account):
        raise ApiError('Correo o contraseña incorrectos.', 401)
    return start_session(account)


@bp.post('/auth/logout')
def logout():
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
    return jsonify(user=public_user({**account, 'email': email}))
