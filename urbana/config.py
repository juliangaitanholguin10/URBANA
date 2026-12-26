import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_config():
    env = lambda key, default='': (os.environ.get(key) or default).strip()
    return {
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
        # En una tienda pública cualquiera podría marcar su pedido como pagado sin pagar.
        'SIMULATED_PAYMENTS': env('URBANA_ENV') != 'production',
        'UPLOAD_DIR': ROOT / 'uploads',
        'WHATSAPP_NUMBER': ''.join(c for c in env('WHATSAPP_NUMBER') if c.isdigit()),
        'WHATSAPP_MESSAGE': env('WHATSAPP_MESSAGE'),
    }
