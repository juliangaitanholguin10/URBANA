# Publicar la tienda

Esta guía es para un servidor Linux propio (Ubuntu o Debian) con un dominio que ya apunta a él. En otro hosting cambian los comandos, no las piezas:

```
cliente ── HTTPS ──> Caddy (443) ──> python app.py (127.0.0.1:4173) ──> MySQL (127.0.0.1:3306)
```

- **Caddy** pone HTTPS y renueva el certificado solo.
- **La tienda** corre con waitress, comprime las páginas y solo acepta conexiones de la misma máquina.
- **MySQL** nunca se abre a internet.

> **Antes de vender:** con `URBANA_ENV=production` y sin llaves de Wompi no se crean pedidos: los clientes solo pueden ver la tienda y llenar el carrito. No pongas las llaves de producción sin probar antes las de prueba.

## 1. Instalar

Necesitas Python 3.10 o posterior, MySQL 8.0.16 o posterior y [Caddy](https://caddyserver.com/docs/install).

```bash
sudo useradd --system --create-home --home-dir /srv/urbana urbana
# Copia el código en /srv/urbana/tienda y luego:
cd /srv/urbana/tienda
sudo -u urbana python3 -m venv .venv
sudo -u urbana .venv/bin/pip install -r requirements.txt
```

Crea la base y su usuario como explica el [README](../README.md#iniciar).

## 2. Configurar

Copia `.env.example` como `.env` y completa los datos. Estos valores son distintos a los de desarrollo:

| Variable | Valor | Por qué |
| --- | --- | --- |
| `URBANA_ENV` | `production` | Cookies solo por HTTPS y sin pagos simulados. Otro valor impide arrancar. |
| `TRUSTED_PROXIES` | `1` | Caddy está delante. Con `0`, todos los clientes compartirían los límites de una sola conexión. |
| `HOST` | vacío | Solo entra Caddy. Usa `0.0.0.0` únicamente si tu hosting pone su propio proxy en otra máquina. |
| `URBANA_OWNER_EMAIL` y `URBANA_OWNER_PASSWORD` | los tuyos | Si los dejas vacíos, la contraseña queda escrita en el registro del servidor. |

```bash
sudo chown urbana .env && sudo chmod 600 .env
```

## 3. Dejarla encendida

Crea `/etc/systemd/system/urbana.service`:

```ini
[Unit]
Description=Tienda URBANA
After=network-online.target mysql.service
Wants=network-online.target

[Service]
User=urbana
WorkingDirectory=/srv/urbana/tienda
Environment=PYTHONUNBUFFERED=1
ExecStart=/srv/urbana/tienda/.venv/bin/python app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now urbana
journalctl -u urbana -f
```

El registro debe decir `URBANA en producción, escuchando en 127.0.0.1:4173`.

## 4. Poner HTTPS

En `/etc/caddy/Caddyfile`, con tu dominio:

```
tutienda.com {
	request_body {
		max_size 21MB
	}
	reverse_proxy 127.0.0.1:4173
}
```

```bash
sudo systemctl reload caddy
```

Caddy conserva el dominio (`Host`) y envía la IP del cliente sin configurar nada más. Si activas su registro de accesos, excluye las direcciones que empiezan por `/pedido/`: llevan la clave privada del pedido.

Con nginx hay que escribirlo: `proxy_set_header Host $host;`, `X-Forwarded-For $proxy_add_x_forwarded_for;`, `X-Forwarded-Proto $scheme;` y `client_max_body_size 21m;`.

## 5. Cobrar con Wompi

1. En `.env` escribe las cuatro llaves de **producción** y `PUBLIC_URL=https://tutienda.com`. Con una llave de prueba o incompleta, la tienda no arranca y dice cuál es.
2. En tu cuenta de Wompi, en el ambiente de producción, pon como URL de eventos `https://tutienda.com/api/webhooks/wompi`.
3. Desactiva el pago en efectivo en corresponsales: puede llegar horas después de que venza la reserva.
4. Define el costo de envío en `/panel/envio`. Sin él no se puede pagar.
5. Programa la revisión de pagos. Crea `/etc/systemd/system/urbana-pagos.service`:

```ini
[Unit]
Description=Revisar pagos de URBANA

[Service]
Type=oneshot
User=urbana
WorkingDirectory=/srv/urbana/tienda
ExecStart=/srv/urbana/tienda/.venv/bin/python scripts/conciliar_pagos.py
```

Y `/etc/systemd/system/urbana-pagos.timer`:

```ini
[Unit]
Description=Revisar pagos de URBANA cada 5 minutos

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl enable --now urbana-pagos.timer
journalctl -u urbana-pagos -n 20
```

## 6. Enviar correos

1. Crea una cuenta en un proveedor con SMTP y verifica tu dominio con los registros DNS que te indique (SPF y DKIM). Sin eso los correos llegan a no deseados o no salen.
2. Escribe en `.env` los datos `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` y `MAIL_NOTIFY`, y reinicia la tienda.
3. Comprueba que llega: `.venv/bin/python scripts/enviar_correos.py --prueba`.
4. Programa el envío igual que la revisión de pagos: copia los dos archivos de la sección 5 como `urbana-correos.service` y `urbana-correos.timer`, cambia el guion por `scripts/enviar_correos.py` y `OnUnitActiveSec` por `1min`. Agrega `AccuracySec=5s` al timer. Luego:

```bash
sudo systemctl enable --now urbana-correos.timer
journalctl -u urbana-correos -n 20
```

5. Escribe el plazo de entrega en `/panel/envio`: sale antes de pagar y en la confirmación.

## 7. Copias de seguridad

La base y las fotos se copian juntas. Guarda la contraseña de MySQL en `/srv/urbana/.my.cnf` con permisos `600`, no en el comando:

```bash
mysqldump --defaults-extra-file=/srv/urbana/.my.cnf --single-transaction --no-tablespaces urbana | gzip > urbana-$(date +%F).sql.gz
tar czf uploads-$(date +%F).tar.gz uploads
```

Prográmalo cada día, guarda las copias en otra máquina y **prueba a restaurar una** antes de abrir.

## 8. Revisar antes de anunciarla

- Una compra real pequeña queda pagada en el panel, y al anularla en Wompi sus unidades vuelven.
- La compra real llega confirmada al correo del cliente, y a ti el aviso.
- Las tres políticas están revisadas por un asesor y publicadas en `/panel/politicas`.
- `https://tutienda.com/salud` dice `"estado":"ok"`.
- `http://` lleva solo a `https://`.
- Desde otra máquina, `http://IP-DEL-SERVIDOR:4173` no responde.
- Puedes iniciar sesión, subir una foto en el panel y agregar una prenda al carrito.
- Un vigilante externo consulta `/salud` cada minuto y te avisa si no responde 200.

Para actualizar, volver atrás o resolver una falla, sigue [Operación](../README.md#operación) en el README.
