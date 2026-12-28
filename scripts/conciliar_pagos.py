"""Consulta en Wompi los pagos sin confirmar. Prográmalo cada 5 minutos: python scripts/conciliar_pagos.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from urbana import create_app  # noqa: E402
from urbana.pagos import conciliar  # noqa: E402

app = create_app()
with app.app_context():
    if not app.config['WOMPI_PRIVATE_KEY']:
        raise SystemExit('Falta WOMPI_PRIVATE_KEY en el archivo .env.')
    checked, answered = conciliar()
print(f'Pedidos revisados: {checked}.')
if not answered:
    raise SystemExit('Wompi no respondió. Se intenta de nuevo en la próxima vuelta.')
