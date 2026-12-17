# URBANA

Tienda web ligera con catálogo, cuentas, carrito y un panel del dueño. El inventario, las cuentas y las reseñas se guardan en SQLite; no requiere instalar dependencias externas. El buscador filtra mientras escribes, el carrito permite ajustar cantidades y las imágenes se pueden subir desde el equipo.

## Iniciar

Requiere Node.js 22.5 o posterior, que incluye `node:sqlite`.

```bash
npm start
```

Abre `http://localhost:4173`. La base persistente se crea como `urbana.sqlite` junto a `server.js`; las imágenes locales se guardan en `uploads/`. Esos datos no se suben a GitHub.

## Cuenta inicial del dueño

La primera vez que inicias el servidor, la terminal muestra el correo y una contraseña aleatoria del dueño. Guárdala: solo se genera al crear la base de datos. Entra con esa cuenta y actualiza el correo o contraseña en **Cuenta del dueño**. El servidor verifica la contraseña actual y guarda las credenciales nuevas con hash y salt.

Para personalizar la cuenta inicial antes de crear la base:

```powershell
$env:URBANA_OWNER_EMAIL = "dueno@tu-dominio.com"
$env:URBANA_OWNER_PASSWORD = "Una-clave-segura"
npm start
```

Los datos se mantienen en el archivo SQLite local. Para publicar esta aplicación, despliega `server.js` en un servicio Node con almacenamiento persistente y HTTPS; GitHub Pages por sí solo solo sirve los archivos estáticos y no ejecuta la API ni la base de datos.

