# URBANA

Tienda web de ropa con catálogo, cuentas, carrito, pagos con Wompi, reseñas y un panel del dueño para el stock y los pedidos.

- **Frontend:** HTML, CSS y JavaScript, sin compilación (`public/`)
- **Backend:** Python con Flask (`app.py`, `urbana/`)
- **Base de datos:** MySQL 8.0.16 o posterior (`migrations/`)

## Iniciar

1. Crea la base y su usuario en MySQL:

   ```sql
   CREATE DATABASE urbana CHARACTER SET utf8mb4;
   CREATE USER 'urbana'@'localhost' IDENTIFIED BY 'una-clave-segura';
   GRANT ALL ON urbana.* TO 'urbana'@'localhost';
   ```

2. Instala las dependencias (Python 3.10 o posterior):

   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

   En macOS o Linux, activa el entorno con `source .venv/bin/activate`.

3. Copia `.env.example` como `.env` y escribe los datos de MySQL.
4. Si ya usabas la versión anterior, importa tus datos **antes** de abrir la tienda (ver abajo).
5. Ejecuta `python app.py` y abre `http://localhost:4173`.

Al arrancar se aplican las migraciones pendientes de `migrations/`. En una base nueva también se crean el catálogo inicial y la cuenta del dueño: si no la defines en `.env`, la terminal muestra el correo y una contraseña aleatoria una sola vez.

### Importar los datos de la versión anterior

La versión anterior guardaba todo en `urbana.sqlite`. Con la base de MySQL vacía:

```bash
python scripts/importar_sqlite.py urbana.sqlite
```

Copia cuentas (con sus contraseñas), productos y reseñas sin modificar el archivo original. Las imágenes de `uploads/` siguen funcionando si conservas esa carpeta.

## Wompi

En el panel de Wompi, dentro de Desarrolladores, copia a `.env` los valores de **Sandbox**:

| Variable | Empieza por |
| --- | --- |
| `WOMPI_PUBLIC_KEY` | `pub_test_` |
| `WOMPI_INTEGRITY_SECRET` | `test_integrity_` |
| `WOMPI_EVENTS_SECRET` | `test_events_` |

La llave privada no se usa. Mientras falte alguno de los tres valores, el botón de pago queda desactivado.

Registra en Wompi la URL de eventos `https://tu-dominio/api/webhooks/wompi`. Debe ser pública: en tu computador necesitas un túnel, por ejemplo ngrok o cloudflared. Además del webhook, cuando el cliente termina de pagar el servidor le consulta a Wompi el estado de la transacción.

**Cómo se procesa un pago**

1. Flask calcula el total con los precios de MySQL, valida el stock y crea el pedido `PENDIENTE` con una referencia única.
2. El navegador abre el widget de Wompi con la firma de integridad generada en el servidor.
3. El webhook verifica el checksum y compara referencia, monto y moneda.
4. Si el pago fue aprobado, el pedido pasa a `PAGADO` y se descuenta el inventario en la misma transacción. Un aviso repetido no cambia nada.
5. Si fue rechazado, anulado o falló, el pedido queda `RECHAZADO`, `ANULADO` o `ERROR` y el carrito se conserva. Anular un pago ya aprobado devuelve las unidades.

Si dos clientes pagan la última unidad, el segundo pedido queda `PAGADO` con un aviso en el panel para que el dueño reponga la pieza o devuelva el dinero.

**Pasar a producción:** cambia `WOMPI_ENV=production`, las tres llaves (`pub_prod_`, `prod_integrity_`, `prod_events_`), `PUBLIC_URL` y `URBANA_ENV=production`, y registra la URL de eventos en el ambiente de producción. La aplicación no arranca si las llaves son de otro ambiente. Usa HTTPS y un servidor WSGI como gunicorn o waitress (`app:app`).

## WhatsApp

Escribe el número en `WHATSAPP_NUMBER`, con indicativo y solo dígitos. El botón flotante aparece cuando el número está configurado. `WHATSAPP_MESSAGE` es el texto inicial del chat.

## Pruebas

Usan una base aparte que **se borra en cada ejecución**. Créala como `urbana_test` y da permisos al mismo usuario.

```bash
pip install -r requirements-dev.txt
python -m pytest
```
