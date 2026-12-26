import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Prefijos que Wompi da a las llaves de cada ambiente.
WOMPI_PREFIXES = {
    'sandbox': {'WOMPI_PUBLIC_KEY': 'pub_test_', 'WOMPI_INTEGRITY_SECRET': 'test_integrity_', 'WOMPI_EVENTS_SECRET': 'test_events_'},
    'production': {'WOMPI_PUBLIC_KEY': 'pub_prod_', 'WOMPI_INTEGRITY_SECRET': 'prod_integrity_', 'WOMPI_EVENTS_SECRET': 'prod_events_'},
}


def load_config():
    env = lambda key, default='': (os.environ.get(key) or default).strip()
    config = {
        'MYSQL_HOST': env('MYSQL_HOST', '127.0.0.1'),
        'MYSQL_PORT': int(env('MYSQL_PORT', '3306')),
        'MYSQL_USER': env('MYSQL_USER', 'urbana'),
        'MYSQL_PASSWORD': os.environ.get('MYSQL_PASSWORD', ''),
        'MYSQL_DATABASE': env('MYSQL_DATABASE', 'urbana'),
        'OWNER_NAME': env('URBANA_OWNER_NAME', 'Dueño URBANA'),
        'OWNER_EMAIL': env('URBANA_OWNER_EMAIL'),
        'OWNER_PASSWORD': env('URBANA_OWNER_PASSWORD'),
        'PORT': int(env('PORT', '4173')),
        'SECURE_COOKIES': env('URBANA_ENV') == 'production',
        'PUBLIC_URL': env('PUBLIC_URL').rstrip('/'),
        'UPLOAD_DIR': ROOT / 'uploads',
        'WOMPI_ENV': env('WOMPI_ENV', 'sandbox'),
        'WOMPI_PUBLIC_KEY': env('WOMPI_PUBLIC_KEY'),
        'WOMPI_INTEGRITY_SECRET': env('WOMPI_INTEGRITY_SECRET'),
        'WOMPI_EVENTS_SECRET': env('WOMPI_EVENTS_SECRET'),
        'WHATSAPP_NUMBER': ''.join(c for c in env('WHATSAPP_NUMBER') if c.isdigit()),
        'WHATSAPP_MESSAGE': env('WHATSAPP_MESSAGE'),
    }
    check_wompi(config)
    return config


def check_wompi(config):
    """Impide mezclar llaves de Sandbox y producción."""
    prefixes = WOMPI_PREFIXES.get(config['WOMPI_ENV'])
    if not prefixes:
        raise RuntimeError('WOMPI_ENV debe ser "sandbox" o "production".')
    for key, prefix in prefixes.items():
        if config[key] and not config[key].startswith(prefix):
            raise RuntimeError(f'{key} no corresponde al ambiente {config["WOMPI_ENV"]}: debe empezar por {prefix}')
