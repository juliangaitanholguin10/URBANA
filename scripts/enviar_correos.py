"""Envía los correos pendientes. Prográmalo cada minuto: python scripts/enviar_correos.py
Con --prueba manda un correo de prueba a MAIL_NOTIFY."""
import smtplib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from urbana import correo, create_app  # noqa: E402

app = create_app()
with app.app_context():
    if not app.config['SMTP_HOST']:
        raise SystemExit('Falta SMTP_HOST en el archivo .env.')
    try:
        if '--prueba' in sys.argv:
            address = app.config['MAIL_NOTIFY']
            with correo.conectar() as server:
                server.send_message(correo.mensaje(address, 'Prueba de URBANA', 'Si lees esto, la tienda ya puede enviar correos.\n'), to_addrs=[address])
            print('El proveedor aceptó el correo de prueba. Revisa el buzón de MAIL_NOTIFY, también en no deseados.')
            raise SystemExit
        sent, failed = correo.enviar()
    except (smtplib.SMTPException, OSError) as error:
        raise SystemExit(f'El proveedor de correo no aceptó la conexión ({correo.motivo(error)}). Revisa los datos SMTP_ del archivo .env. Se intenta de nuevo en la próxima vuelta.')
print(f'Correos enviados: {sent}. Con error: {failed}.')
