# Plan de rediseño de URBANA

Estado: aprobado por el usuario y con revisión técnica hecha. No se ha escrito código de la tienda.
Base revisada: `main` en `71cde74`. Modo: HOLD SCOPE (exactamente lo pedido, sin extras ni recortes).

## 1. Qué cambia para quien compra

Hoy la portada muestra un logo y dos botones de cuenta, sin una sola prenda. La tienda nueva funciona así:

1. **La ropa aparece primero.** La portada abre con el drop o la colección actual y prendas que se pueden comprar.
2. **Cada cosa tiene su enlace.** Prendas, colecciones, drops y looks se comparten por WhatsApp con foto y nombre, y el botón Atrás funciona.
3. **La ficha responde la duda de la talla.** Muestra qué tallas quedan, cuántas unidades hay y cómo mide la prenda.
4. **Se compra sin crear cuenta.** El carrito se conserva al iniciar sesión.
5. **Los drops abren solos** en su fecha y hora de Bogotá.
6. **Nadie paga algo agotado.** La prenda se aparta 15 minutos mientras el cliente termina.

El plan resuelve el problema directamente en lo que depende de la web. No resuelve la calidad de las fotos, las medidas reales ni el cobro (ver sección 12).

## 2. Evidencia del estado actual

| Premisa | Evidencia | Veredicto |
|---|---|---|
| El stock es un número por prenda | `migrations/001_tienda.sql:28` | Confirmada |
| Las tallas son una lista sin unidades | `migrations/001_tienda.sql:27` | Confirmada |
| No hay tablas de colecciones, drops, looks ni medidas | `migrations/001_tienda.sql:20` | Confirmada |
| La ficha es una ventana sin URL | `public/js/catalog.js:74` | Confirmada |
| La primera talla viene elegida, aunque el cliente no la toque | `public/js/catalog.js:91` | Confirmada |
| Agregar al carrito exige cuenta | `urbana/cart.py:67` | Confirmada |
| El dueño solo puede editar el stock; corregir un precio obliga a borrar la prenda | `urbana/products.py:75` | Confirmada |
| Dos personas pueden pagar la última unidad | `urbana/orders.py:129`, `tests/test_pagos.py:91` | Confirmada |
| El pago descuenta una sola vez aunque llegue repetido | `urbana/orders.py:117`, `tests/test_pagos.py:50` | Confirmada por lectura; pruebas no ejecutadas |
| La cookie de sesión es `Strict` | `urbana/security.py:57` | Confirmada |
| El catálogo promete tarjeta y PSE, pero el pago es simulado | `urbana/seed.py:39`, `README.md:58` | Confirmada |
| Clientes reales abandonan por estas causas | Sin analítica ni ventas en el repositorio | Sin verificar |

Referencias externas: Baymard recomienda [botones de talla con disponibilidad visible](https://baymard.com/blog/use-buttons-for-size-selection), [medidas fáciles de encontrar](https://baymard.com/blog/apparel-size-information) y [compra sin cuenta](https://baymard.com/blog/make-guest-checkout-prominent). Atribuye a la cuenta obligatoria cerca del [18 % de los abandonos](https://baymard.com/blog/cart-abandonment-rate). Son estudios generales, no datos de URBANA.

## 3. Registro de decisiones

| ID and owner | Contract and evidence | Current | Proposed | Status | Exact approval and scope |
|---|---|---|---|---|---|
| ARQ-1 (Step 0) | Base técnica | Páginas en Flask con Jinja, JavaScript por módulos y sin compilación. Se conservan MySQL, cuentas y motor de pedidos | — | approved | D3: "Páginas en Flask" |
| CAR-1 (Step 0) | Compra sin cuenta | Carrito y compra de invitado, fusión al iniciar sesión, enlace privado del pedido | — | approved | D5: "Comprar sin cuenta" |
| VIS-1 (Sección 11) | Dirección visual | Fondo blanco neutro, texto negro, fotos grandes, dorado solo en el emblema | — | approved | D6: "Galería clara" |
| DROP-1 (Sección 1) | Prendas antes de la fecha | Se ven foto, precio y fecha; el servidor abre la venta a la hora de Bogotá | — | approved | D7: "Mostrar y bloquear" |
| MIG-1 (Sección 9) | Stock inicial por talla | Varias tallas: "por contar" y sin venta. Talla única: pasa sola. Se conserva el total anterior | — | approved | D8: "El dueño cuenta" |
| RES-1 (Sección 4) | Reserva al pagar | 15 minutos desde que se confirman los datos | — | approved | D9: "Apartar 15 minutos" |
| TEC-1 (Secciones 2 a 9) | Base estable | Cookies y origen, límite de inicio de sesión, fotos validadas y por tamaños, pedidos sin duplicar, registros y avisos, pruebas de servidor y navegador | — | approved | D10: "Paquete completo" |
| LIM-1 (Sección 3) | Unidades por prenda en un drop | Máximo 2 por prenda y pedido, sumando tallas, mientras el drop esté abierto | — | approved | ENG-D2: "2 por prenda" |

Approval readiness: PASS para ARQ-1 (D3), CAR-1 (D5), VIS-1 (D6), DROP-1 (D7), MIG-1 (D8), RES-1 (D9), TEC-1 (D10) y LIM-1 (ENG-D2).

## 4. Mapa de la tienda

| Página | Ruta | Qué resuelve |
|---|---|---|
| Portada | `/` | Drop o colección actual, colecciones, prendas nuevas, look destacado |
| Colecciones | `/colecciones`, `/coleccion/<slug>` | Llegar a un estilo en un toque |
| Todas las prendas | `/prendas` | Ver y filtrar todo |
| Drops | `/drops`, `/drop/<slug>` | Próximo, abierto y anteriores |
| Lookbook | `/lookbook`, `/look/<slug>` | Ver el conjunto y comprar cada prenda |
| Ficha | `/prenda/<slug>` | Elegir talla con seguridad |
| Búsqueda | `/buscar?q=` | Encontrar por nombre, categoría o colección |
| Carrito y compra | `/carrito`, `/compra` | Terminar sin perder nada |
| Pedido | `/pedido/<ref>/<clave>` | Pagar y consultar un pedido, con o sin cuenta |
| Cuenta | `/entrar`, `/crear-cuenta`, `/cuenta` | Pedidos y datos |
| Panel | `/panel/...` | Prendas, tallas, colecciones, drops, looks, medidas y pedidos |

**Navegación.** Escritorio: Nuevo, Colecciones, Drops, Lookbook, buscar y carrito. Colecciones despliega la lista con foto. Móvil: menú a pantalla completa con las colecciones primero, más buscar y carrito siempre visibles. Las cinco líneas que la marca ya nombra (baggy, oversized, street, luxe y tenis) son las colecciones iniciales; el dueño asigna las prendas.

**Filtros.** Talla, categoría y disponibilidad, más orden por novedad o precio. Viven en la URL, así que se comparten y sobreviven a Atrás. El filtro de talla solo muestra prendas con unidades en esa talla.

## 5. Las cuatro mejoras

### Ficha de prenda

Orden en móvil: foto, nombre y precio, tallas, botón, medidas, descripción, envío y reseñas.

- Ninguna talla viene elegida. Si falta, el botón lleva a las tallas y lo explica.
- Cada talla dice su estado: disponible, "quedan 2" (tres o menos), agotada o por contar. Nunca depende solo del color.
- "Guía de medidas" está junto a las tallas. Abre una tabla en centímetros de la prenda y un dibujo de cómo medir. Si una prenda no tiene guía, el enlace no aparece.
- El botón queda visible al bajar en móvil.
- Se retira el texto que promete tarjeta y PSE mientras el pago sea simulado.

### Colecciones

Foto de apertura, una frase y las prendas. Dos columnas en móvil y hasta cuatro en escritorio. La tarjeta muestra nombre, precio y tallas con unidades. En escritorio se agrega una talla sin salir de la lista.

### Drops y lookbook

- **Próximo:** fotos, precio, fecha y cuenta regresiva. Sin compra.
- **Abierto:** la misma página pasa a vender. El reloj del navegador solo informa; decide el servidor.
- **Terminado:** al llegar su cierre opcional queda como archivo; lo que sobre se vende como prenda normal.
- **Look:** foto grande y, debajo, cada prenda con su precio y su selector de talla.

### Carrito

- Panel lateral al agregar, más la página `/carrito`. Los dos usan el mismo contenido del servidor.
- Cambiar cantidad, cambiar talla y eliminar con opción de deshacer.
- Si el stock baja, la línea lo dice y ofrece ajustar; no se cambia en silencio.
- Compra en una sola página: contacto, entrega y resumen. Los datos se conservan si hay un error.
- La cuenta se ofrece al final, cuando el pedido ya está hecho.

## 6. Diseño y experiencia (Sección 11)

- **Color:** blanco neutro, negro casi puro, un gris para texto secundario con contraste AA. Dorado solo en el emblema. Rojo y ámbar solo para estados.
- **Letra:** Archivo, servida desde la tienda en lugar de Google Fonts. Ancha en títulos y normal en lectura.
- **Imagen:** proporción única 4:5 en listas. La foto manda; sin vidrio, brillos ni degradados.
- **Movimiento:** la foto de la lista viaja a la ficha y el panel del carrito se desliza. Se retira el selector público de transiciones. Con movimiento reducido, cambio directo.
- **Accesibilidad:** todo con teclado, foco visible, controles de 44 px y anuncios de carrito para lector de pantalla.

| Función | Carga | Vacío | Error | Éxito | Parcial |
|---|---|---|---|---|---|
| Colección | HTML completo; fotos con espacio reservado | "Pronto habrá prendas aquí" y enlace a todas | Página de error con reintento | Lista | Filtro sin resultados: quitar filtro |
| Ficha | HTML completo | Sin reseñas: no ocupa espacio | Prenda retirada: aviso y colección relacionada | Agregada al carrito | Algunas tallas agotadas |
| Drop | HTML completo | Sin drop próximo: anteriores | Hora no válida: el panel impide publicar | Venta abierta | Parte del drop agotada |
| Carrito | Botón ocupado, sin bloquear el panel | Enlace a nuevas prendas | Conserva lo anterior y permite reintentar | Total actualizado | Líneas por ajustar |
| Pago | Botón ocupado | No aplica | Carrito intacto | Pedido y enlace privado | Reserva vencida: volver a apartar |

```
 WhatsApp / Google / portada
        |
        v
 Coleccion --> Ficha --> elige talla --> panel del carrito --> Compra --> Pago --> Pedido
     ^           ^            |                 |                |          |
     |           |       sin talla:        sigue viendo     stock bajo:  vencida:
     +-- Drop ---+       avisa y enfoca    prendas          vuelve al    aparta otra vez
     +-- Look ---+                                          carrito      o avisa agotado
```

Al terminar cada fase se abre la tienda real en móvil y escritorio antes de darla por buena.

## 7. Arquitectura (Sección 1)

```
ANTES                                  DESPUES
index.html (SPA)                       Navegador: HTML + modulos JS pequenos
   | JSON                                 | paginas HTML      | fragmentos y JSON
   v                                      v                   v
Flask: accounts products cart orders   tienda.py panel.py  api: cart, products, accounts, orders
   |                                      \                  /
   v                                    tienda.py    inventario.py  carrito/pedidos
MySQL                                          \       |        /
                                                    MySQL      uploads/ (fotos por tamano)
```

- **`urbana/tienda.py` (nuevo):** páginas de la tienda y sus consultas.
- **`urbana/inventario.py` (nuevo):** única fuente de "cuánto queda y si se puede vender". Lo usan ficha, listas, carrito y pago.
- **`urbana/panel.py` (nuevo):** páginas del dueño. Las fotos se procesan en `products.py`.
- **`cart.py`, `orders.py`, `products.py`, `security.py`:** se adaptan; no se reescriben.
- **Plantillas:** `urbana/templates/`. El carrito se dibuja con una sola plantilla para página y panel.

No se refactoriza la SPA actual porque una página por prenda exige dibujar el HTML en el servidor. El motor de pedidos sí se conserva: ya resuelve bloqueos, repetición de pagos y copias de precio.

### Datos

| Tabla | Campos principales |
|---|---|
| `products` (cambia) | `slug` único, `published`, `size_guide_id`, `care`. `stock` y `sizes` quedan como referencia |
| `variants` | `id`, `product_id`, `size`, `position`, `stock` (vacío significa por contar). Único por prenda y talla |
| `collections` | `slug`, `name`, `description`, `image`, `position`, `published`, `opens_at` y `closes_at` opcional (solo drops, en UTC) |
| `collection_products` | Colección, prenda y posición |
| `size_guides` | Nombre, instrucciones y tabla de medidas como documento |
| `looks`, `look_products` | Foto, texto alternativo, colección y prendas en orden |
| `carts`, `cart_lines` | Clave del invitado cifrada con hash, usuario opcional, talla y cantidad |
| `orders` (cambia) | `user_id` opcional, `email`, `access_hash`, `reserved_until`, `request_key` única por comprador |
| `order_items` (cambia) | `variant_id` opcional; se conserva la copia de nombre, talla y precio |
| `login_attempts` | Correo con hash, IP y hora; se limpia sola |

Una prenda que esté en cualquier drop futuro no se vende, aunque también esté en otra colección.

### Estados del pedido

```
                 confirma datos
 (carrito) ----------------------> PENDIENTE / RESERVADO
                                     |      |         |
                            aprobado |      | rechazo,| pasan 15 min
                                     |      | error,  |
                                     v      v anula   v
                        PAGADO/DESCONTADO  LIBERADO  vencida (se calcula por la hora)
                                     |                 |
                              anula  |                 | paga tarde: hay unidades -> PAGADO
                                     v                 | no hay -> se rechaza sin cobrar
                        ANULADO/DEVUELTO
```

No se permite volver de `PAGADO` a `PENDIENTE` ni descontar dos veces. Lo impiden el bloqueo del pedido y el identificador único de pago, como hoy. `FALTANTE` se conserva para una pasarela futura que confirme un cobro tarde.

### Carga y retorno

- Con 10 veces más visitas, lo primero en sentirse son las fotos; por eso se sirven por tamaños y con caché. Con 100 veces, las conexiones: hoy se abre una a MySQL por solicitud.
- MySQL es el único punto de fallo. Sin base, la tienda muestra una página clara de "volvemos pronto".
- Para volver atrás: versión anterior más la copia de MySQL tomada antes de migrar.

## 8. Flujos de datos y casos límite (Sección 4)

```
AGREGAR   talla+cantidad -> validar -> bloquear variante -> comparar disponible -> guardar -> carrito
  falta talla ------------> 400, enfoca tallas
  talla ajena ------------> 400
  por contar o drop cerrado> 409 con motivo
  sin unidades -----------> 409 "quedan N"
  MySQL no responde ------> 503, carrito intacto

COMPRAR   datos+clave -> validar -> liberar reserva previa propia -> bloquear variantes en orden
          -> disponible = stock - reservas vigentes de otros -> crear pedido -> /pago
  carrito vacio ----------> vuelve al carrito
  misma clave ------------> devuelve el mismo pedido
  falta una unidad -------> 409, no se crea nada

FOTO      archivo -> tamano y tipo real -> abrir con Pillow -> 3 tamanos WebP -> guardar -> URL
  vacio, falso o enorme --> 400 o 413, no queda archivo
  disco lleno ------------> 507, se borran los parciales
```

**Dos personas y una sola unidad.** Regla: en ningún momento las reservas vigentes más lo vendido superan el stock contado.

```
 Ana                       Beto                      Base
 bloquea variante M                                  stock 1, reservas 0
                           espera el bloqueo
 crea pedido, confirma                               stock 1, reservas 1
                           lee reservas ya bloqueado
                           disponible 0 -> 409       regla cumplida
```

El orden inverso es simétrico. La suma de reservas debe leerse **después** del bloqueo y con lectura actual; una lectura del estado inicial de la transacción en MySQL no vería el pedido de Ana. Hay una prueba específica para eso, en los dos órdenes.

| Interacción | Caso | Respuesta |
|---|---|---|
| Agregar | Doble clic | Botón ocupado; una sola solicitud |
| Comprar | Doble clic o reintento | `request_key` devuelve el mismo pedido |
| Volver de pago a carrito | Su propia reserva le haría ver "agotado" | No cuenta contra sí mismo |
| Comprar otra vez | Queda una reserva anterior | Se libera al crear la nueva |
| Iniciar sesión con carrito | Dos carritos | Se suman hasta lo disponible y se avisa qué cambió |
| Llegar desde WhatsApp | Cookie `Strict` no viaja y parece otra persona | Cookie `Lax` más control de origen |
| Drop abre con la página abierta | Botón aún cerrado | Se actualiza a la hora y el servidor confirma |
| Reloj del celular mal | Cuenta regresiva incorrecta | Se calcula con la hora del servidor |
| Prenda retirada del catálogo | Está en un carrito | Línea marcada, no desaparece |
| Dos pestañas del panel | Una pisa el stock vendido | El panel guarda solo si el valor no cambió |

## 9. Errores y seguridad (Secciones 2 y 3)

### Registro de errores

| Código | Falla | Clase | Acción | Qué ve la persona | Prueba |
|---|---|---|---|---|---|
| `inventario.apartar` | Sin unidades | `SinUnidades` | Deshace todo | "Quedan N de esta talla" | Sí |
| `inventario.apartar` | Drop cerrado | `VentaCerrada` | 409 | Fecha de apertura | Sí |
| `inventario.apartar` | Bloqueo cruzado o espera | `OperationalError` 1213, 1205 | Repite 2 veces y luego 503 | "Inténtalo de nuevo" | Sí |
| `orders.create_order` | Pedido repetido | `IntegrityError` | Devuelve el existente | Su pedido | Sí |
| `orders.apply_payment` | Reserva vencida y sin unidades | `SinUnidades` | No cobra | "Se agotó mientras pagabas" | Sí |
| `cart.fusionar` | Ajuste por stock | Resultado, no excepción | Informa las líneas | Qué cambió | Sí |
| `products.procesar_foto` | Archivo falso | `UnidentifiedImageError` | 400 | Formatos válidos | Sí |
| `products.procesar_foto` | Imagen gigante | `DecompressionBombError` | 413 | Tamaño máximo | Sí |
| `products.procesar_foto` | No se puede guardar | `OSError` | 507, borra parciales y registra | "No se guardó la foto" | Sí |
| `accounts.login` | Demasiados intentos | `ApiError` 429 | Espera | Cuándo reintentar | Sí |
| Cualquier página | MySQL caído | `OperationalError` | 503 y registro | Página "volvemos pronto" | Sí |
| Solicitud ajena | Otro origen | `ApiError` 403 | Rechaza y registra | Mensaje breve | Sí |

### Modos de falla

| CODEPATH | FAILURE MODE | RESCUED? | TEST? | USER SEES? | LOGGED? |
|---|---|---|---|---|---|
| Reserva | Última unidad disputada | Sí | Sí | Mensaje claro | Sí |
| Pago | Vencido | Sí | Sí | Mensaje claro | Sí |
| Drop | Intento antes de la hora | Sí | Sí | Fecha | Sí |
| Fusión de carritos | Menos unidades | Sí | Sí | Aviso | Sí |
| Foto | Archivo inválido | Sí | Sí | Mensaje | Sí |
| Migración | Falla a mitad | Sí, se repite | Sí | La tienda no arranca | Sí |

Vacíos críticos: 0.

### Amenazas

| Amenaza | Probabilidad | Impacto | Respuesta |
|---|---|---|---|
| Adivinar contraseñas; hoy no hay límite (`urbana/accounts.py:38`) | Media | Alto | Límite por correo e IP |
| Ver el pedido de otra persona | Media | Alto | Clave aleatoria guardada con hash, página sin indexar y sin enviar referencia a otros sitios |
| Solicitudes desde otro sitio al pasar a `Lax` | Baja | Alto | Control de origen en toda escritura |
| Subir un archivo disfrazado (`urbana/products.py:125` guarda sin abrirlo) | Baja, solo el dueño | Medio | Se abre y se vuelve a generar |
| Código en nombres o reseñas | Media | Alto | Escape automático de Jinja y pruebas con HTML |
| Acaparar un drop con reservas falsas | Media | Medio | Una reserva por comprador; máximo 2 por prenda en cada pedido (LIM-1); máximo 10 unidades por pedido y 20 reservas sin pagar por conexión |

Datos personales: nombre, teléfono, dirección y correo. No se guardan datos bancarios ni se escriben datos personales en los registros.

## 10. Calidad, rendimiento y operación (Secciones 5, 7, 8 y 10)

**Calidad.** La disponibilidad se calcula hoy en el servidor (`urbana/cart.py:34`) y otra vez en la interfaz (`public/js/catalog.js:74`); pasa a un solo lugar. Sin ORM, sin framework de JavaScript y sin capas extra.

**Rendimiento.** Las listas cargan tallas y fotos en consultas agrupadas, no una por prenda. Índices para colección y posición, reservas vigentes y clave de carrito. Las listas se muestran de 24 en 24. Objetivos: contenido principal en menos de 2,5 s con móvil 4G y respuesta del servidor bajo 300 ms. Medido el 27/12/2026 en Edge con un celular simulado, caché vacía y fotos subidas por el panel: 0,7 a 1,2 s con 4G normal y 2,0 a 2,3 s con 4G lenta (1,4 Mbps). Falta medir en un celular real y con el servidor definitivo. Lo más lento será subir fotos, luego apartar en un drop y luego buscar.

**Operación.** Un registro por reserva, pago y error (un drop abre por la hora, sin un evento que registrar), con número de solicitud y sin datos personales. `/salud` revisa MySQL. El panel avisa sobre tallas por contar, pedidos faltantes, drops de las próximas 24 horas y prendas sin guía. El README explica qué hacer con un pedido faltante, un drop mal programado y una migración fallida.

**Largo plazo.** Reversibilidad 4/5. Deuda aceptada: las columnas viejas de stock y tallas se borran en una entrega posterior, cuando la tienda esté estable. Agregar una pasarela no obliga a cambiar el modelo.

## 11. Pruebas y lanzamiento (Secciones 6 y 9)

```
Recorridos (navegador)         Integracion (MySQL)              Unidad
 coleccion>ficha>compra         reserva en ambos ordenes         estado de talla
 invitado>inicia sesion         vence a los 15 min exactos       hora de Bogota a UTC
 look>agregar talla             1 s antes y despues del drop     slugs con tildes
 drop cerrado>abre              pago repetido / tardio           orden de tallas
 todo con teclado y movil       fusion de carritos
                                migracion con datos reales
                                privacidad del pedido
```

- **Para publicar con confianza:** 20 compras simultáneas de la última unidad producen un solo pedido pagado y 19 mensajes claros.
- **Para intentar romperla:** comprar un drop llamando al servidor antes de la hora, y abrir pedidos ajenos cambiando la referencia.
- **Falla provocada:** MySQL se detiene durante la compra; no queda ningún pedido a medias.
- Las pruebas de tiempo usan un reloj controlado. Las actuales se conservan; cambian solo donde una decisión cambió la regla (stock por talla, invitado, reserva).
- **No demuestran:** cobros reales ni comportamiento con tráfico de producción.

```
LANZAR                                       VOLVER ATRAS
copia de MySQL                               falla?
  -> detener la tienda                         | no -> seguir
  -> migraciones pequenas y repetibles         | si -> detener
  -> version nueva                                  -> restaurar copia de MySQL
  -> contar tallas en el panel                      -> version anterior
  -> revisar 5 rutas y una compra                   -> revisar compra
  -> abrir                                   (se pierden pedidos posteriores a la copia)
```

MySQL confirma cada cambio de estructura por separado y el aplicador actual (`urbana/db.py:85`) marca el archivo solo al final. Por eso cada migración nueva lleva un cambio que se pueda repetir. Primeros 5 minutos: `/salud`, portada, ficha, carrito y registro. Primera hora: errores 5xx y reservas vencidas.

## 12. Lo que necesito de ti

| Insumo | Para qué | Cuándo |
|---|---|---|
| Fotos propias de prendas y looks | Hoy hay 4 prendas de ejemplo con fotos de Unsplash (`urbana/seed.py:7`) | Fase 2 |
| Medidas reales por talla | La guía no se inventa | Fase 2 |
| Unidades por talla | Abrir la venta (MIG-1) | Antes de abrir |
| Costo y plazo de envío | Mostrarlo antes de pagar; hoy el total no lo incluye | Fase 3 |
| Confirmar el emblema | Se leen una L y una P, no una U | Fase 1 |

## NOT in scope

Nada de lo pedido se aplazó. Esto no se pidió y queda fuera:

- **Pasarela de pago real.** Con `URBANA_ENV=production` la tienda no puede recibir pedidos (`README.md:58`). **Rehacer la web no basta para vender al público.**
- Envío de correos: el cliente invitado debe guardar el enlace de su pedido.
- Favoritos, avisos de reposición, cupones y recomendaciones.
- Cambios al sistema de reseñas, más allá de su diseño.
- Contratación y configuración del hosting.

## What already exists

| Existente | Uso |
|---|---|
| Motor de pedidos y pagos simulados | Se conserva, por talla y con reserva |
| Cuentas y contraseñas | Se conservan |
| Pruebas | Se conservan y amplían |
| Aplicador de migraciones | Se conserva |
| Emblema, Archivo y textos de estados | Se reutilizan |
| `public/index.html`, `public/js/`, `public/css/` | Se reemplazan al final |

## Dream state delta

```
HOY                          ESTE PLAN                        EN 12 MESES
SPA de demostracion   --->   Tienda completa por talla  --->  Tienda que cobra, avisa
sin enlaces ni tallas        con drops y looks                y repone con datos reales
```

Después de este plan faltan el cobro real, los correos y la analítica.

## Implementation Tasks

Esfuerzos estimados, no medidos. "Claude" es mi tiempo de trabajo, sin contar tus revisiones ni el contenido que falta.

### Fase 1. Base

- [x] **T1 (P1, human: ~2 días / Claude: ~10 min)** — Datos — Crear tablas, tallas y migración "por contar"
  - Surfaced by: MIG-1, `migrations/001_tienda.sql:27`
  - Files: `migrations/003` en adelante, `urbana/seed.py`, `scripts/importar_sqlite.py`
  - Verify: migrar una base con datos, repetirla y comparar totales; relleno repetible dos veces, con tildes, y las pruebas actuales ejecutadas antes de empezar
- [x] **T2 (P1, human: ~3 días / Claude: ~10 min)** — Inventario — Centralizar disponibilidad y reserva de 15 minutos
  - Surfaced by: RES-1, `urbana/orders.py:129`
  - Files: `urbana/inventario.py`, `urbana/orders.py`, `tests/test_pagos.py`
  - Verify: ambos órdenes de compra y 20 compras simultáneas; pestaña vieja, drop al segundo, límite de 2 y contrato REG-1
- [x] **T3 (P1, human: ~1 día / Claude: ~5 min)** — Seguridad — Cookie `Lax`, control de origen y límite de inicio de sesión
  - Surfaced by: TEC-1, `urbana/security.py:57`
  - Files: `urbana/security.py`, `urbana/accounts.py`, `migrations/`
  - Verify: entrar desde un enlace externo conserva la sesión; otro origen recibe 403; límite de intentos detrás de un proxy
- [x] **T4 (P1, human: ~3 días / Claude: ~10 min)** — Diseño — Sistema visual, cabecera, menú móvil, pie y páginas de error
  - Surfaced by: VIS-1, Sección 11
  - Files: `urbana/templates/`, `public/css/`, `public/assets/`
  - Verify: 360, 768 y 1440 px, teclado y contraste AA

### Fase 2. Descubrir

- [x] **T5 (P1, human: ~3 días / Claude: ~10 min)** — Panel — Editar prendas, tallas, colecciones, drops, looks y medidas
  - Surfaced by: `urbana/products.py:75`
  - Files: `urbana/panel.py`, `urbana/products.py`, `urbana/templates/panel/`
  - Verify: crear y publicar una colección completa sin tocar la base
- [x] **T6 (P1, human: ~1 día / Claude: ~5 min)** — Fotos — Validar y generar tamaños
  - Surfaced by: TEC-1, `urbana/products.py:125`
  - Files: `urbana/products.py`, `requirements.txt`
  - Verify: archivo falso, enorme y disco sin permiso
- [x] **T7 (P1, human: ~4 días / Claude: ~12 min)** — Tienda — Portada, colecciones, filtros y búsqueda
  - Surfaced by: pedido, `public/index.html:33`
  - Files: `urbana/tienda.py`, `urbana/templates/`
  - Verify: filtros en la URL, Atrás y vista previa del enlace; 404 en HTML y tres consultas por lista
- [x] **T8 (P1, human: ~3 días / Claude: ~10 min)** — Ficha — Tallas, stock, medidas y reseñas
  - Surfaced by: `public/js/catalog.js:91`
  - Files: `urbana/templates/prenda.html`, `public/js/ficha.js`
  - Verify: sin talla, agotada, por contar, talla única y sin guía

### Fase 3. Comprar

- [x] **T9 (P1, human: ~3 días / Claude: ~10 min)** — Carrito — Invitado, panel lateral, deshacer y fusión
  - Surfaced by: CAR-1, `urbana/cart.py:67`
  - Files: `urbana/cart.py`, `urbana/templates/carrito.html`, `public/js/carrito.js`
  - Verify: iniciar sesión con dos carritos y stock insuficiente; carrito limpio al cerrar sesión y contador al volver con Atrás
- [x] **T10 (P1, human: ~3 días / Claude: ~10 min)** — Compra — Página única, pedido sin duplicar y enlace privado
  - Surfaced by: CAR-1, TEC-1
  - Files: `urbana/orders.py`, `urbana/templates/compra.html`, `public/js/compra.js`
  - Verify: doble envío, reserva vencida y acceso ajeno; `request_key` de otra persona y cuenta que solo enlaza su pedido
- [x] **T11 (P1, human: ~3 días / Claude: ~10 min)** — Drops y lookbook — Páginas, apertura por hora y compra desde el look
  - Surfaced by: DROP-1
  - Files: `urbana/tienda.py`, `urbana/inventario.py`, `urbana/templates/`
  - Verify: un segundo antes y después de la hora

### Fase 4. Abrir

- [x] **T12 (P1, human: ~2 días / Claude: ~8 min)** — Operación — Registros, `/salud`, avisos y guía de incidentes
  - Surfaced by: Sección 8
  - Files: `urbana/__init__.py`, `urbana/panel.py`, `README.md`
  - Verify: detener MySQL y ver página, registro y estado
- [x] **T13 (P1, human: ~3 días / Claude: ~12 min)** — Calidad — Recorridos de navegador y revisión en móvil
  - Surfaced by: Sección 6
  - Files: `tests/`, `requirements-dev.txt`
  - Verify: `python -m pytest`
- [x] **T14 (P1, human: ~2 h / Claude: ~2 min)** — Limpieza — Retirar la SPA anterior
  - Surfaced by: ARQ-1
  - Files: `public/index.html`, `public/js/`, `public/css/`
  - Verify: todas las pruebas y ningún archivo sin uso

Orden: T1, T2 y T3; luego T4; después T5 y T6; luego T7 y T8; después T9, T10 y T11; al final T12, T13 y T14. La tienda actual se retira en la fase 4, así que hasta entonces todo vive en una rama aparte.

**Lo que puede sorprender al construir:** las pruebas necesitan un MySQL encendido con la base `urbana_test`; en este equipo están los programas de MySQL 8.0, pero no se comprobó el servicio ni están instaladas las dependencias de Python.

## Reality rows

REALITY: premise-table finding 11 premisas confirmadas y unverified=1 (causas reales de abandono) migrations/001_tienda.sql:28
REALITY: already-done pass sin colecciones, drops ni tallas con stock en origin/main 71cde74
REALITY: surface-check pass rutas nuevas marcadas como nuevas y rutas actuales leídas urbana/cart.py:68
REALITY: binding-decisions pass sin decisiones previas; rigen D3 a D10 de este plan docs/plan-rediseno-urbana.md:47
REALITY: numbers pass esfuerzos y objetivos marcados como estimados; cifra externa enlazada docs/plan-rediseno-urbana.md:41
REALITY: deferred-asks pass sin issue enlazado y nada de lo pedido se aplazó docs/plan-rediseno-urbana.md:8
REALITY: pr-count pass una entrega en una rama, dividida en fases docs/plan-rediseno-urbana.md:8

## Completion Summary

```
Modo                 HOLD SCOPE
Seccion 1  (Arq)     3 hallazgos: SPA, stock por prenda, reserva
Seccion 2  (Errores) 12 rutas, 0 vacios
Seccion 3  (Seg.)    6 amenazas, 4 de impacto alto, 1 decision abierta
Seccion 4  (Datos)   10 casos, 0 sin respuesta
Seccion 5  (Calidad) 1 hallazgo: disponibilidad duplicada
Seccion 6  (Pruebas) diagrama listo, 0 vacios
Seccion 7  (Rend.)   3 hallazgos: fotos, consultas, conexiones
Seccion 8  (Oper.)   3 vacios cubiertos: registros, estado, avisos
Seccion 9  (Lanzar)  2 riesgos: migracion parcial, pedidos tras la copia
Seccion 10 (Futuro)  reversibilidad 4/5, 1 deuda
Seccion 11 (Diseno)  revisada
Fuera de alcance     5 puntos
Modos de falla       6, 0 criticos
Segunda opinion      no disponible
Lake Score           5/5
Decisiones abiertas  0 (LIM-1 resuelta en la revision tecnica)
TODOS.md             0
```

## Revisión técnica

Objetivo revisado: `docs/plan-rediseno-urbana.md`, aprobado por el usuario ("Apruebo el plan"). Alcance aceptado sin recortes. Las reglas de esta sección mandan sobre las anteriores si se contradicen.

### Decision ledger (revisión técnica)

| ID | Decisión | State | Actual answer | Accepted scope |
|---|---|---|---|---|
| EST-1 | Módulos nuevos del servidor | approved | ENG-D1: "Smaller arrangement" | `inventario.py`, `tienda.py` y `panel.py`; fotos dentro de `products.py` |
| LIM-1 | Unidades por prenda en un drop | approved | ENG-D2: "2 por prenda" | Máximo 2 por prenda y pedido, sumando tallas, mientras el drop esté abierto |
| REG-1 | Contrato de regresión | approved | ENG-D3: "Fijar las dos listas" | Las dos listas de abajo, con prueba contra MySQL |

Approval readiness: PASS para EST-1 (ENG-D1), LIM-1 (ENG-D2) y REG-1 (ENG-D3). Los demás hallazgos son correcciones necesarias para cumplir CAR-1, DROP-1, MIG-1, RES-1 y TEC-1, ya aprobadas.

### Hallazgos y correcciones

**Arquitectura**

1. `[CRITICAL] (confidence: 9/10) urbana/orders.py:123` — El pago solo mira si ya hubo otro pago: `if known and STAGE[status] <= STAGE[known['status']]`. Nunca mira el estado del pedido. Con reservas, una pestaña vieja podría pagar un pedido reemplazado y el cliente quedaría con dos compras. **Corrección:** crear un pedido nuevo anula el anterior sin pagar, y un pedido anulado no acepta pagos.
2. `[CRITICAL] (confidence: 9/10) urbana/orders.py:57` — La suma de reservas necesita datos frescos. Con el aislamiento normal de MySQL, la primera lectura sin bloqueo fija la foto de toda la transacción ([documentación](https://dev.mysql.com/doc/refman/8.0/en/innodb-consistent-read.html)). **Corrección:** las transacciones de compra usan `READ COMMITTED` y bloquean las tallas, en orden de `id`, antes de sumar. El orden de bloqueo es siempre pedidos y luego tallas.
3. `[CRITICAL] (confidence: 8/10) docs/plan-rediseno-urbana.md` — `request_key` única para todos devolvería el pedido de otra persona si se repite su clave. **Corrección:** la clave es única por comprador y el pedido solo se devuelve a su dueño.
4. `[CRITICAL] (confidence: 9/10) urbana/db.py:80` — El aplicador solo ejecuta archivos `.sql`, y crear enlaces con tildes y convertir listas de tallas necesita Python. **Corrección:** un relleno en Python, repetible, corre tras las migraciones bajo el mismo bloqueo. Cubre base existente, base nueva e importación desde SQLite.
5. `[INFORMATIONAL] (confidence: 9/10) urbana/__init__.py:51` — Toda falla responde JSON. **Corrección:** `/api/` conserva JSON; las páginas responden HTML.
6. `[INFORMATIONAL] (confidence: 8/10) urbana/security.py:57` — Detrás de un proxy, todos los clientes tendrían la misma IP y el límite de intentos bloquearía a todos. **Corrección:** la cantidad de proxies de confianza se configura en `.env`; por defecto, ninguno.

**Calidad**

7. `[CRITICAL] (confidence: 10/10) docs/plan-rediseno-urbana.md` — `America/Bogota` no carga en este Windows (`ZoneInfoNotFoundError`, comprobado). **Corrección:** desfase fijo UTC−5; Colombia no usa horario de verano. Una sola función da la hora al servidor y las pruebas la controlan.
8. `[INFORMATIONAL] (confidence: 8/10) docs/plan-rediseno-urbana.md` — "Drop terminado" no tenía definición. **Corrección:** `closes_at` opcional. Al cerrar, lo que quede se vende como prenda normal y sin el límite de 2.
9. `[INFORMATIONAL] (confidence: 8/10) docs/plan-rediseno-urbana.md` — La clave del pedido viaja en la dirección y quedaría escrita en los registros. **Corrección:** se registra la ruta sin sus valores, y el README pide lo mismo al servidor web.
10. `[INFORMATIONAL] (confidence: 8/10) urbana/orders.py:134` — La devolución suma a `products.stock`. Los pedidos anteriores no tienen talla enlazada. **Corrección:** el relleno enlaza por prenda y talla; si la talla sigue "por contar", se avisa en el panel en vez de inventar unidades.

**Rendimiento**

11. `[INFORMATIONAL] (confidence: 8/10) urbana/products.py:48` — `SELECT * FROM products` trae todo el catálogo. **Corrección:** páginas de 24 y tres consultas fijas por lista (prendas, tallas, reservas), sin importar cuántas prendas haya.
12. `[INFORMATIONAL] (confidence: 7/10) docs/plan-rediseno-urbana.md` — Con Atrás, el navegador puede mostrar un carrito viejo. **Corrección:** el contador se actualiza al volver a la página; el HTML personal no se guarda en cachés compartidas.

Dispositions: 12 aceptados (1, 2, 3 y 10 por RES-1, CAR-1 y MIG-1; 4 por MIG-1; 5, 6, 9, 11 y 12 por TEC-1 y ARQ-1; 7 y 8 por DROP-1 y LIM-1). Pendientes: ninguno.

### Dos formas de reservar

| | A. Calcular reservas vigentes | B. Descontar al apartar y devolver al vencer |
|---|---|---|
| Cómo | `disponible = stock − reservas no vencidas` | El stock baja y una tarea lo repone |
| Si algo se cae | Nada que reparar: la hora vence sola | Unidades perdidas hasta que corra la tarea |
| Piezas | Una consulta | Una tarea programada y su vigilancia |

Se elige A. `inventario.py` es el único lugar que calcula disponibilidad y ofrece tres operaciones: consultar, apartar y confirmar. Nadie más escribe el stock, salvo el conteo del panel, que también pasa por ahí.

### Un pedido, paso a paso

```
POST /api/orders (comprador, request_key)
  BEGIN, READ COMMITTED
  1 pedidos del comprador FOR UPDATE -- misma clave? --> devuelve ese pedido
  2 anula el PENDIENTE anterior
  3 tallas del carrito FOR UPDATE, por id
  4 drop abierto? limite de 2? disponible? -- no --> ROLLBACK, 409 con motivo
  5 crea pedido, reserved_until = ahora + 15 min
  COMMIT

POST pago
  BEGIN
  1 pedido FOR UPDATE -- ANULADO? --> 409, no cobra
  2 tallas FOR UPDATE, por id
  3 reserva vigente o aun hay unidades? -- no --> 409, no cobra
  4 descuenta, PAGADO, vacia lo comprado
  COMMIT
```

Si dos envíos crean a la vez el primer pedido de un comprador, el bloqueo de su carrito los pone en fila.

### Privacidad del invitado

- Al iniciar sesión, el carrito pasa a la cuenta y la clave anterior deja de servir.
- Al cerrar sesión, el navegador queda sin carrito.
- Al crear cuenta después de comprar, solo se enlaza el pedido cuya clave tiene ese navegador. **Nunca se enlaza por correo**, porque la tienda no verifica correos y cualquiera podría reclamar pedidos ajenos.
- Los carritos de invitado sin uso se borran a los 30 días.

### Contrato de regresión (REG-1)

| Se conserva | Cambia a propósito |
|---|---|
| El servidor calcula el precio | Se agrega al carrito sin cuenta |
| Un pago repetido no descuenta dos veces | El stock es por talla |
| Rechazo o error no tocan el stock contado | Repetir el envío devuelve el mismo pedido |
| Anular un pago devuelve las unidades | Sin reserva ni unidades, el pago se rechaza sin cobrar |
| Los pedidos ajenos no se ven | Un pedido reemplazado no se puede pagar |
| Borrar una prenda no altera pedidos | |
| Los pagos simulados se apagan en producción | |

### Cobertura

```
CODIGO                                          RECORRIDOS
inventario.py                                   Comprar como invitado
 |- [GAP] ultima unidad, ambos ordenes           |- [GAP] [->E2E] (browser) coleccion a pedido
 |- [GAP] vence a los 15 min exactos             |- [GAP] [->E2E] (browser) doble clic al comprar
 |- [GAP] drop 1 s antes y despues               |- [GAP] pestana vieja paga pedido anulado
 |- [GAP] limite de 2 sumando tallas             |- [GAP] inicia sesion con dos carritos
 `- [GAP] talla por contar                      Llegar desde fuera
orders.py                                        |- [GAP] [->E2E] (browser) enlace externo con sesion
 |- [*** TESTED] pago unico, test_pagos.py:43    `- [GAP] vista previa con foto y nombre
 |- [*** TESTED] seis pagos a la vez, :50       Panel
 |- [*** TESTED] rechazo, error, anulacion, :61  |- [GAP] crear y publicar coleccion
 |- [*** TESTED] privacidad, :103                `- [GAP] stock cambiado en otra pestana
 `- [GAP] request_key de otra persona           Errores
security.py                                      |- [GAP] MySQL caido: pagina y registro
 |- [GAP] otro origen recibe 403                 `- [GAP] 404 en HTML y en /api/ JSON
 `- [GAP] limite de intentos
db.py  `- [GAP] relleno repetido dos veces
products.py  `- [GAP] foto falsa, enorme, disco

COBERTURA ACTUAL DEL PLAN: 4/24. Los 20 vacios quedan como pruebas obligatorias.
```

- Archivos: `tests/test_inventario.py`, `test_tienda.py`, `test_pagos.py`, `test_panel.py` y `tests/navegador/`.
- Las pruebas de navegador usan el Edge ya instalado, sin descargar otro.
- Cada grupo usa su propia base terminada en `_test` y corre a la vez que los demás. Dos grupos sobre la misma base se borrarían las tablas.
- **Antes de T2:** se ejecutan las pruebas actuales y se guarda el resultado. Todavía no se han ejecutado; necesitan `.env` y la base `urbana_test`.

### Fallas en producción

| Recorrido | Falla realista | Prueba | Manejo | Se ve |
|---|---|---|---|---|
| Apartar | Bloqueo cruzado en un drop | Sí | Repite 2 veces y luego 503 | Mensaje claro |
| Pagar | Pestaña vieja | Sí | 409 sin cobrar | "Este pedido fue reemplazado" |
| Relleno | Se corta a la mitad | Sí | Se repite al arrancar | La tienda no abre |
| Drop | Reloj del servidor incorrecto | No | `/salud` compara con la hora de MySQL | Aviso en el panel |
| Foto | Disco lleno | Sí | 507 y limpieza | Mensaje claro |

Vacíos críticos: 0.

### Trabajo en paralelo

| Paso | Módulos | Depende de |
|---|---|---|
| T1, T2 | `migrations/`, `urbana/` | — |
| T3 | `urbana/` | T1 |
| T4 | `templates/`, `css/` | — |
| T5, T6 | `urbana/`, `templates/panel/` | T2, T4 |
| T7, T8, T11 | `urbana/`, `templates/` | T5, T6 |
| T9, T10 | `urbana/`, `templates/`, `js/` | T2, T3, T4 |
| T12 a T14 | Todo | Lo anterior |

Carril A: T1 → T2 → T3. Carril B: T4. Se unen, y desde ahí conviene seguir en orden porque comparten `urbana/` y `templates/`. Mientras tanto la SPA anterior deja de funcionar dentro de la rama; `main` no se toca.

### Considerado y fuera de alcance

- Tarea programada para liberar reservas: no hace falta con la opción A.
- Bloquear pedidos por IP: en Colombia muchos celulares comparten IP y se perderían compras reales. Queda un riesgo conocido: alguien con muchos datos distintos aún puede apartar unidades.
- Fotos de más de 3 MB: se mantiene el límite actual.

### Resumen de la revisión técnica

- Step 0: scope accepted as-is; estructura reducida de 5 a 3 módulos nuevos
- Architecture Review: 6 issues found
- Code Quality Review: 4 issues found
- Test Review: diagram produced, 20 gaps identified, todos con prueba asignada
- Performance Review: 2 issues found
- TODOS.md updates: None
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0
- Outside voice: codex, unavailable (no instalado)
- Parallelization: 2 lanes, luego secuencial
- Lake Score: 1/1

## Reality rows (revisión técnica)

REALITY: premise-table finding pago sin revisar estado y zona horaria ausente confirmados; unverified=1 (pruebas actuales sin ejecutar) urbana/orders.py:123
REALITY: already-done pass nada del plan existe en main 71cde74
REALITY: surface-check pass dependencias resueltas con pip en seco y Edge presente requirements-dev.txt:2
REALITY: binding-decisions pass se respetan D3 a D10 y ENG-D1 a ENG-D3 docs/plan-rediseno-urbana.md:47
REALITY: numbers pass cobertura contada del diagrama; esfuerzos estimados tests/test_pagos.py:43
REALITY: deferred-asks pass sin issue enlazado y nada pedido se aplazó docs/plan-rediseno-urbana.md:8
REALITY: pr-count pass una rama y una entrega docs/plan-rediseno-urbana.md:8

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 1 | ISSUES OPEN | mode: HOLD_SCOPE, 0 critical gaps; su única decisión abierta (LIM-1) quedó resuelta aquí |
| Outside Review | codex | Independent 2nd opinion | 0 | unavailable | Codex no está instalado; no completed external review |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 32 issues (12 hallazgos y 20 vacíos de prueba), todos asignados; 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review, unavailable en ambas revisiones. No se lanzó un subagente de reemplazo.
- **VERDICT:** revisión técnica hecha y sin decisiones pendientes. "ISSUES OPEN" indica hallazgos ya incorporados al plan que se cierran al construir; gstack no la cuenta como CLEAR, así que formalmente: eng review required.

NO UNRESOLVED DECISIONS
