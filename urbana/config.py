import os
import re
from pathlib import Path
from urllib.parse import urlparse

from .wompi import API, CHECKOUT

ROOT = Path(__file__).resolve().parent.parent


def direccion_publica(url, production):
    parts = urlparse(url)
    local = not production and parts.scheme == 'http' and parts.hostname in ('localhost', '127.0.0.1')
    if not (parts.scheme == 'https' or local) or not parts.hostname or parts.path or parts.query:
        raise SystemExit('PUBLIC_URL debe ser la dirección de la tienda, como https://tutienda.com.')


def mail_config(env, production):
    """Datos del proveedor de correo. Sin SMTP_HOST la tienda funciona igual, pero no envía correos."""
    values = {name: env(name) for name in ('SMTP_HOST', 'SMTP_USER', 'SMTP_PASSWORD', 'MAIL_FROM', 'MAIL_NOTIFY')}
    port = env('SMTP_PORT', '587')
    if values['SMTP_HOST']:
        needed = {'MAIL_FROM': values['MAIL_FROM'], 'MAIL_NOTIFY': values['MAIL_NOTIFY'], 'PUBLIC_URL': env('PUBLIC_URL')}
        if values['SMTP_USER'] or values['SMTP_PASSWORD']:
            needed.update(SMTP_USER=values['SMTP_USER'], SMTP_PASSWORD=values['SMTP_PASSWORD'])
        missing = [name for name, value in needed.items() if not value]
        if missing:
            raise SystemExit(f"Para enviar correos falta {', '.join(missing)} en el archivo .env.")
        for name in ('MAIL_FROM', 'MAIL_NOTIFY'):
            if not re.fullmatch(r'[^\s@<>,]+@[^\s@<>,]+\.[^\s@<>,]+', values[name]):
                raise SystemExit(f'{name} debe ser solo una dirección de correo, como ventas@tutienda.com.')
        if not port.isdigit():
            raise SystemExit('SMTP_PORT debe ser un número. Lo normal es 587.')
        direccion_publica(env('PUBLIC_URL').rstrip('/'), production)
    return {**values, 'SMTP_PORT': int(port) if port.isdigit() else 587}


def wompi_config(env, production):
    """Llaves de Wompi. Sin la pública no se abren pagos nuevos, pero se siguen confirmando los que ya se hicieron."""
    mode = 'prod' if production else 'test'
    prefixes = {'WOMPI_PUBLIC_KEY': f'pub_{mode}_', 'WOMPI_PRIVATE_KEY': f'prv_{mode}_',
                'WOMPI_INTEGRITY_SECRET': f'{mode}_integrity_', 'WOMPI_EVENTS_SECRET': f'{mode}_events_'}
    values = {name: env(name) for name in prefixes}
    for name, prefix in prefixes.items():
        if values[name] and not values[name].startswith(prefix):
            raise SystemExit(f'{name} debe empezar por {prefix} cuando URBANA_ENV es {"production" if production else "development"}.')
    url = env('PUBLIC_URL').rstrip('/')
    if values['WOMPI_PUBLIC_KEY']:
        missing = [name for name, value in {**values, 'PUBLIC_URL': url}.items() if not value]
        if missing:
            raise SystemExit(f"Para cobrar con Wompi falta {', '.join(missing)} en el archivo .env.")
        direccion_publica(url, production)
    return {**values, 'PUBLIC_URL': url, 'WOMPI_ENV': mode, 'WOMPI_API': API[mode], 'WOMPI_CHECKOUT': CHECKOUT}


def load_config():
    env = lambda key, default='': (os.environ.get(key) or default).strip()
    mode = env('URBANA_ENV', 'development')
    if mode not in ('development', 'production'):
        # Un error al escribirlo dejaría una tienda pública con pagos simulados.
        raise SystemExit(f'URBANA_ENV debe ser development o production, no "{mode}".')
    production = mode == 'production'
    wompi = wompi_config(env, production)
    return {
        **wompi,
        **mail_config(env, production),
        'MYSQL_HOST': env('MYSQL_HOST', '127.0.0.1'),
        'MYSQL_PORT': int(env('MYSQL_PORT', '3306')),
        'MYSQL_USER': env('MYSQL_USER', 'urbana'),
        'MYSQL_PASSWORD': os.environ.get('MYSQL_PASSWORD', ''),
        'MYSQL_DATABASE': env('MYSQL_DATABASE', 'urbana'),
        'OWNER_NAME': env('URBANA_OWNER_NAME', 'Dueño URBANA'),
        'OWNER_EMAIL': env('URBANA_OWNER_EMAIL'),
        'OWNER_PASSWORD': env('URBANA_OWNER_PASSWORD'),
        # En producción solo entra el proxy de la misma máquina, que es quien pone HTTPS.
        'HOST': env('HOST', '127.0.0.1' if production else '0.0.0.0'),
        'PORT': int(env('PORT', '4173')),
        'SECURE_COOKIES': production,
        # En una tienda pública cualquiera podría marcar su pedido como pagado sin pagar.
        'SIMULATED_PAYMENTS': not production and not any(value for name, value in wompi.items() if name.endswith(('_KEY', '_SECRET'))),
        # Cuántos proxies propios hay delante. Sin proxy debe ser 0: si no, cualquiera podría inventar su IP.
        'TRUSTED_PROXIES': int(env('TRUSTED_PROXIES', '0')),
        'DEVELOPMENT': not production,
        'UPLOAD_DIR': ROOT / 'uploads',
        'WHATSAPP_NUMBER': ''.join(c for c in env('WHATSAPP_NUMBER') if c.isdigit()),
        'WHATSAPP_MESSAGE': env('WHATSAPP_MESSAGE'),
    }
