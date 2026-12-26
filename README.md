# URBANA

Tienda web de ropa con catálogo, cuentas, carrito, pagos simulados, reseñas y un panel del dueño para el stock y los pedidos.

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

## Pagos simulados

La compra no usa ninguna pasarela ni cobra dinero. Después del resumen, el cliente elige el resultado del pago y el pedido queda así:

| Resultado | Pedido | Inventario y carrito |
| --- | --- | --- |
| Aprobar | `PAGADO` | Se descuenta el inventario y se vacía lo comprado |
| Rechazar | `RECHAZADO` | Sin cambios |
| Anular | `ANULADO` | Sin cambios |
| Error | `ERROR` | Sin cambios |

Flask calcula el total con los precios de MySQL y valida el stock antes de crear el pedido. El inventario se descuenta una sola vez, en la misma transacción que marca el pedido como pagado. Si dos clientes pagan la última unidad, el segundo pedido queda `PAGADO` con un aviso en el panel.

Con `URBANA_ENV=production` los pagos simulados se apagan, porque cualquiera podría marcar su pedido como pagado sin pagar. Para vender al público hay que conectar antes una pasarela real. Usa también HTTPS y un servidor WSGI como gunicorn o waitress (`app:app`).

La integración con Wompi que se retiró queda en el historial de Git, en el commit `ef58051`.

## WhatsApp

Escribe el número en `WHATSAPP_NUMBER`, con indicativo y solo dígitos. El botón flotante aparece cuando el número está configurado. `WHATSAPP_MESSAGE` es el texto inicial del chat.

## Pruebas

Usan una base aparte que **se borra en cada ejecución**. Créala como `urbana_test` y da permisos al mismo usuario.

```bash
pip install -r requirements-dev.txt
python -m pytest
```
