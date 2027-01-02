# URBANA

Tienda web de ropa con catálogo, cuentas, carrito, pagos con Wompi o simulados, reseñas y un panel del dueño para el stock y los pedidos.

- **Frontend:** páginas de Flask (`urbana/templates/`) con CSS y JavaScript sin compilación (`public/`)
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

## Pagos

Sin llaves de Wompi, en desarrollo los pagos son simulados. Con las llaves en `.env`, el cliente paga en la página de Wompi. La integración se probó contra un Wompi de mentira; **falta probarla con llaves de prueba reales.**

### Costo de envío

El dueño lo define en `/panel/envio`: una tarifa fija y, si quiere, un monto de compra desde el que es gratis. El monto cuenta solo las prendas. Cada pedido guarda el envío que se le cobró, así que cambiar la tarifa no cambia pedidos ya hechos. Sin tarifa, el envío no se suma y no se puede cobrar con Wompi.

### Pagos con Wompi

- Un pedido queda pagado solo por un aviso firmado de Wompi o porque la tienda le preguntó. Lo que diga el navegador al volver no cuenta.
- Mientras un pago está en proceso, sus unidades siguen apartadas hasta una hora y el cliente no puede hacer otro pedido.
- Un pago rechazado conserva las unidades 5 minutos, porque Wompi deja reintentar con la misma referencia.
- Si el dinero entra y algo no cuadra, el pago nunca se rechaza: aparece en `/panel/pedidos`, en **Por resolver**. Pasa cuando no quedan unidades, hay un segundo pago, el pedido fue reemplazado o el monto no coincide.
- El panel no devuelve dinero. Los pagos con tarjeta se anulan en la cuenta de Wompi; los demás se devuelven con una transferencia.
- `python scripts/conciliar_pagos.py` recupera los avisos perdidos. En producción corre cada 5 minutos.
- Para dejar de cobrar, vacía solo `WOMPI_PUBLIC_KEY` y reinicia: los pagos ya hechos se siguen confirmando.

### Pagos simulados

No usan ninguna pasarela ni cobran dinero. Después del resumen, el cliente elige el resultado del pago y el pedido queda así:

| Resultado | Pedido | Inventario y carrito |
| --- | --- | --- |
| Aprobar | `PAGADO` | Se descuenta el inventario y se vacía lo comprado |
| Rechazar | `RECHAZADO` | Se suelta lo apartado; el carrito sigue igual |
| Anular | `ANULADO` | Se suelta lo apartado, o se devuelve si ya estaba pagado |
| Error | `ERROR` | Se suelta lo apartado; el carrito sigue igual |

Flask calcula el total con los precios de MySQL y valida el stock antes de crear el pedido. El inventario se descuenta una sola vez, en la misma transacción que marca el pedido como pagado. Si falta una prenda, se descuenta lo que sí había y el panel muestra cuántas faltan.

### Tallas y reservas

- Cada talla tiene sus propias unidades (`variants`). `urbana/inventario.py` es el único lugar que calcula cuánto queda.
- Crear un pedido aparta sus unidades 15 minutos. Al vencer vuelven solas; un pago tardío sirve si todavía quedan.
- Una prenda o una talla apartada en un pedido por pagar no se puede eliminar hasta que se libere.
- Un pedido se puede pagar hasta 24 horas después si todavía hay unidades. Un pedido nuevo anula el anterior sin pagar.
- En un drop abierto, cada pedido lleva máximo 2 unidades de la misma prenda.
- Cada pedido lleva máximo 10 unidades en total, y desde una misma conexión puede haber 20 pedidos sin pagar a la vez. Así nadie aparta todo el inventario sin comprar. Se cambian en `urbana/inventario.py`: `MAXIMO_POR_PEDIDO` y `RESERVAS_POR_CONEXION`. La IP se guarda con el pedido y se borra al pagarlo, rechazarlo o anularlo.

### Actualizar una tienda que ya tiene datos

**Haz antes una copia de la base** (`mysqldump`). Las prendas de talla única conservan su stock. Las que tienen varias tallas quedan "por contar" y **no se venden** hasta que el dueño escriba las unidades de cada talla en el panel.

Con `URBANA_ENV=production` los pagos simulados se apagan, porque cualquiera podría marcar su pedido como pagado sin pagar. Para vender al público hacen falta las llaves de producción de Wompi. `python app.py` usa entonces waitress, un servidor de producción, y solo acepta conexiones de la misma máquina: delante va un proxy con HTTPS. La guía completa está en [docs/produccion.md](docs/produccion.md).

## Panel del dueño

Entra con la cuenta del dueño y abre `/panel`. Desde ahí se manejan prendas, unidades por talla, colecciones, drops, looks, guías de medidas, envío, políticas, pedidos y reclamos. Las fechas de los drops se escriben en hora de Bogotá.

- Una colección o un look solo aparece en la tienda si está publicado. Una talla "por contar" no se vende hasta escribir sus unidades.
- Las políticas de envíos, cambios y datos personales vienen como borradores en `urbana/politicas/`. Se completan y publican en `/panel/politicas`. No se pueden publicar mientras tengan datos marcados con `[COMPLETAR]`, y los clientes no las ven hasta entonces. Son un punto de partida: un asesor debe revisarlas.
- Con la política de datos personales publicada, la compra y el registro exigen autorizar el uso de los datos. Se guarda la frase, la fecha y el texto exacto de la política que vio el cliente. La prueba se busca por correo en `/panel/autorizaciones`. Sin esa política publicada no se pide ni se guarda nada.
- Los clientes envían peticiones y reclamos en `/reclamos`, sin cuenta. Reciben un radicado con fecha y hora, y consultan la respuesta con el radicado y su correo. Se responden en `/panel/reclamos`. Los correos dependen del proveedor: ver [Correos](#correos).
- Las fotos aceptan JPG, PNG o WebP de máximo 3 MB, hasta 6 por envío. Se guardan en WebP de 400, 800 y 1600 px, sin los datos de la cámara. Un celular descarga la de 800. Si usas un proxy, permite envíos de 20 MB.
- Quitar una foto de una prenda no borra el archivo, porque los pedidos anteriores la muestran.

## Correos

Con los datos `SMTP_` y `MAIL_` en `.env`, la tienda confirma los pedidos pagados, entrega el radicado de los reclamos, envía tus respuestas y te avisa de pedidos y reclamos nuevos. Sirve cualquier proveedor con SMTP. Los pagos simulados no envían nada.

- Cada correo se anota en la base y sale con `python scripts/enviar_correos.py`, que debe correr cada minuto. `--prueba` te manda uno a `MAIL_NOTIFY`.
- Si el proveedor no responde, los correos esperan. Si rechaza una dirección, se reintenta 8 veces durante un día y luego aparece en `/panel/correos`.
- Los correos enviados se borran de la base a los 30 días.

## Comprar sin cuenta

- El carrito de invitado vive 30 días desde su último cambio. Al iniciar sesión se une al de la cuenta, sin pasar de lo disponible, y la tienda avisa qué no cupo.
- Cada pedido tiene un enlace privado, `/pedido/<referencia>/<clave>`. Quien compra sin cuenta debe guardarlo: la confirmación por correo no lo incluye. En la base solo queda el hash de la clave.
- Un pedido se guarda en una cuenta con su clave, nunca por el correo.
- La clave viaja en la dirección. Configura tu servidor web para que no escriba las rutas `/pedido/` en sus registros.

## Operación

`GET /salud` responde 200 con `"estado": "ok"` si la tienda puede vender y 503 si MySQL no responde. `"revisar"` significa que el reloj de la tienda y el de MySQL se separaron más de 30 segundos: los drops pueden abrir a destiempo.

El registro sale por la terminal, una línea por solicitud, más una por cada reserva y cada pago:

```
2026-12-27 19:50:58,120 INFO [9f3ac210] Reserva creada: pedido=URB-18C5E6B572025A2ECDFB unidades=2
2026-12-27 19:50:58,124 INFO [9f3ac210] POST /api/orders 201 85 ms
```

El código entre corchetes identifica la solicitud. Es el mismo que ve el cliente cuando algo falla. El registro no guarda nombres, correos, direcciones ni claves de pedidos.

### Si algo sale mal

| Qué pasa | Qué hacer |
| --- | --- |
| La tienda muestra "Volvemos pronto" | Abre `/salud`. Si dice `caida`, enciende MySQL; la tienda se recupera sola. Un pedido a medias no queda guardado. |
| Un cliente trae un código de error | Búscalo en el registro: ahí está la causa completa. |
| El panel avisa de pagos por resolver | Abre `/panel/pedidos`: cada uno dice qué pasó y cómo devolver el dinero. Escribe cómo lo resolviste para quitar el aviso. |
| El panel avisa de pagos sin consultar | Corre `python scripts/conciliar_pagos.py`. Si dice que Wompi no respondió, revisa la llave privada y el estado de Wompi. |
| El registro muestra `firma inválida` | Si se repite, `WOMPI_EVENTS_SECRET` no es el de tu cuenta de Wompi. |
| Un drop tiene mal la hora | Corrígela en `/panel/colecciones`. Las prendas dejan de venderse hasta la nueva hora. Revisa en `/panel/pedidos` si alguien alcanzó a comprar. |
| El reloj no coincide | Sincroniza la hora del servidor antes del próximo drop. |
| La tienda no arranca tras actualizar | Lee el último error de la terminal. Corrige la causa y vuelve a arrancar: las migraciones continúan donde quedaron. Si no se puede, vuelve atrás. |

### Publicar una versión nueva y volver atrás

1. Copia la base con `mysqldump` y guarda la carpeta `uploads/`.
2. Detén la tienda, actualiza el código y las dependencias, y arráncala.
3. Revisa `/salud`, la portada, una prenda, el carrito y una compra.
4. Si falla, detén la tienda, restaura la copia y vuelve a la versión anterior. Se pierden los pedidos hechos después de la copia.

## WhatsApp

Escribe el número en `WHATSAPP_NUMBER`, con indicativo y solo dígitos. El enlace aparece al pie de la tienda cuando el número está configurado. `WHATSAPP_MESSAGE` es el texto inicial del chat.

## Pruebas

Usan una base aparte que **se borra en cada ejecución**. Créala como `urbana_test` y da permisos al mismo usuario.

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Para ir más rápido, ejecuta cada archivo a la vez con su propia base en `MYSQL_TEST_DATABASE` (el nombre debe terminar en `_test`).

`tests/navegador/` recorre la tienda en un navegador real. Usa el Edge instalado en Windows; con `URBANA_NAVEGADOR=chrome` usa Chrome. Si no encuentra el navegador, esas pruebas se omiten y pytest lo dice.

Con la tienda en desarrollo, `/estilos` muestra el sistema visual nuevo.
