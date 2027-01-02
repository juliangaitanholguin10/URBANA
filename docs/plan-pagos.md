# Plan de pagos reales

Estado: **P1 a P5 construidas** y probadas contra un Wompi de mentira. Faltan P6 (Sandbox) y P7 (salida). Tarifas consultadas el 27/12/2026.

## 1. Recomendación

**Wompi, con su página de pago (Web Checkout) y el Plan Avanzado Agregador.**

- Es casi la opción más barata: $34 más que la mejor en un pedido de $189.000.
- Una sola tarifa cubre tarjetas, PSE, Nequi, Daviplata, Botón Bancolombia y cuotas.
- El repositorio ya tuvo una integración con Wompi (commit `ef58051`). Sus firmas y varias pruebas sirven de base, no el resto (sección 4).

**Condición:** necesitas una cuenta Bancolombia o Nequi a tu nombre. Si tu cuenta es Davivienda o DaviPlata, Davipay cuesta casi lo mismo y conviene evaluarla antes de empezar.

## 2. Comparación

Comisión por venta aprobada. La cuenta incluye IVA del 19 % sobre la comisión y no incluye retenciones.

| Pasarela | Tarifa en línea, más IVA | Pedido de $189.000 | Pedido de $329.000 | Recibes el dinero |
| --- | --- | --- | --- | --- |
| Davipay (antes ePayco) | 2,64 % + $690 | $6.759 | $11.157 | Día siguiente |
| **Wompi** | 2,65 % + $700 | **$6.793** | **$11.208** | Siguiente día hábil |
| Mercado Pago, a 14 días | 2,79 % + $800 | $7.227 | $11.875 | 14 días |
| Bold, Visa y Mastercard | 2,99 % + $900 | $7.796 | $12.777 | Día siguiente, en cuenta Bold |
| Mercado Pago, inmediato | 3,29 % + $800 | $8.352 | $13.833 | Inmediato |

Diferencias que no salen en la tabla:

- **Davipay:** la tarifa exige cuenta Davivienda o DaviPlata. PSE por debajo de $60.000 cuesta $2.200. Las tarjetas internacionales suman 0,8 %.
- **Wompi:** no cobra más por tarjetas internacionales. El código QR cuesta 1 %.
- **Bold:** PSE y billeteras cuestan 2,89 % + $900. Las tarjetas internacionales suman 1 %. Con otro banco sube a 3,59 % + $900.
- **Mercado Pago:** no pude abrir su página de tarifas. Las cifras salen del buscador y hay que confirmarlas en tu cuenta.
- **PayU:** queda fuera porque su página de tarifas no abrió y las cifras de terceros no coinciden entre sí.

No revisé la documentación técnica de Davipay ni de Mercado Pago para esta integración.

## 3. Cómo pagará el cliente

```
Compra ──> pedido apartado 15 min ──> página de Wompi ──> /pago/regreso?id=... ──> /pedido/<ref>/<clave>
                                            │                     │
                                            │                     └─ la tienda consulta a Wompi (llave privada)
                                            └─ aviso firmado ──> POST /api/webhooks/wompi
```

Quien decide si un pedido está pagado es el aviso firmado o la consulta del servidor. Nunca el navegador.

| Lo que ve el cliente | Cuándo |
| --- | --- |
| "Ir a pagar", con los minutos que quedan | Pedido apartado |
| "Estamos confirmando tu pago". La página se actualiza sola | Wompi responde `PENDING`, común en PSE y Nequi |
| "Compra confirmada" | `APPROVED` |
| "El pago fue rechazado", con el carrito intacto | `DECLINED` o `ERROR` |

**Por qué la página de Wompi y no su ventana dentro de la tienda:** la ventana carga código ajeno en una página cuya dirección lleva la clave privada del pedido. Por lo mismo, la dirección de regreso no lleva esa clave: una cookie propia y breve recuerda a qué pedido volver.

## 4. Qué cambió desde la integración anterior

Copiar el código retirado no funcionaría:

1. **La consulta de un pago ahora exige llave privada.** El código anterior consultaba sin ella y hoy recibiría 404. Además, su README decía que esa llave no se usaba.
2. **Descontaba de `products.stock`.** Ahora las unidades están por talla y con reservas.
3. **Exigía cuenta.** Ahora se compra como invitado.

Y el código actual asume un pago simulado e instantáneo. Tres reglas son incorrectas con dinero real:

| Caso | Hoy | Con dinero real |
| --- | --- | --- |
| Aprueban el pago y ya no hay unidades | Responde "no se hizo ningún cobro" | El dinero ya entró: queda `PAGADO` y `FALTANTE`, con aviso al dueño |
| Aprueban el pago de un pedido reemplazado | Lo rechaza | Se acepta si hay unidades; si no, `FALTANTE` |
| Llega un segundo pago aprobado del mismo pedido | No está previsto | Se registra y avisa que hay que devolverlo |

## 5. Reglas del pago

- **Vencimiento:** Wompi permite fijar hasta cuándo se puede *iniciar* el pago. Se fija en el fin de la reserva. Un pago iniciado a tiempo puede aprobarse después.
- **Pago en proceso:** al conocer un `PENDING`, la reserva se alarga hasta 60 minutos en total. Mientras tanto no se puede crear otro pedido con ese carrito, para no cobrar dos veces.
- **Aviso perdido:** Wompi reintenta solo tres veces: a los 30 minutos, 3 horas y 24 horas. No basta. La tienda también consulta al volver el cliente, mientras mira su pedido, y con una tarea cada 5 minutos.
- **Firma:** se calcula con los campos que indica cada aviso, y se rechaza si no cubre id, estado y monto. Referencia, monto y moneda deben coincidir con el pedido, y el ambiente con el configurado. El correo y los datos del cliente no se envían a Wompi en la dirección: los escribe allá.
- **Efectivo en corresponsales:** se desactiva. Puede pagarse horas después y no cabe en una reserva corta.
- **Registro:** pedido y resultado, sin datos del pagador ni llaves.

## 6. Devoluciones

Wompi solo anula por su API los pagos con tarjeta, y la red puede negarlo. PSE, Nequi y los demás se devuelven con una transferencia tuya.

Por eso el panel no promete devolver dinero con un botón. Muestra qué pedidos lo necesitan, con qué medio se pagaron y su número de transacción, y deja marcar **Resuelto** con una nota. Una anulación hecha en Wompi llega como aviso y regresa las unidades sola.

## 7. Lo que falta decidir o entregar

| Qué | Por qué bloquea | Quién |
| --- | --- | --- |
| **Valores del envío** | Decidido: tarifa fija y gratis desde un monto. Sin escribirlos en el panel no se puede cobrar | Tú, en `/panel/envio` |
| **Cuenta en Wompi** | Da las llaves. Pide RUT en PDF original y cuenta Bancolombia o Nequi | Tú; yo no puedo crearla ni ver tus llaves |
| **Cuándo llega el primer dinero** | Un artículo de ayuda de Wompi habla de 30 días para personas naturales. Confírmalo antes de abrir | Tú, con Wompi |
| **Dominio con HTTPS** | Wompi debe poder enviar sus avisos | Tú, con la [guía](produccion.md) |
| **Políticas publicadas** | Envíos, cambios, retracto, reversión del pago y datos personales. Pide a un asesor que las revise | Las páginas y los borradores están hechos. Tú los completas y publicas en `/panel/politicas` |
| **IVA y factura electrónica** | Depende de tu régimen. Define si se envía el IVA a Wompi | Tu contador |

La tienda envía correos cuando configuras un proveedor (ver [la guía](produccion.md)). Sin él, el cliente depende de su enlace y del comprobante de Wompi, y tú debes revisar el panel.

Al redactar las políticas aparecieron tres obligaciones. Las tres están construidas; la segunda necesita tu proveedor de correo y el plazo de entrega. Confírmalas con el asesor:

- **Autorización de datos.** Hecha: la compra y el registro la piden y guardan la prueba desde que publicas la política de datos (Ley 1581 de 2012, artículos 9 y 12; Decreto 1377 de 2013, artículo 8).
- **Acuse de recibo del pedido.** Debe enviarse a más tardar al día siguiente, con el plazo de entrega y la forma de pago (Ley 1480 de 2011, artículo 50, literal d). Sale al confirmarse el pago.
- **Radicado de reclamos.** Hecho en `/reclamos` y `/panel/reclamos`. Cada petición o queja necesita número, fecha, hora y seguimiento (artículo 50, literal g, modificado por la Ley 2439 de 2024).

## 8. Tareas

- [x] **P1 — Reglas del pago.** Corregir los tres casos de la sección 4, varios pagos por pedido, reserva alargada y bloqueo del pedido nuevo. *Archivos:* `urbana/orders.py`, `urbana/inventario.py`, migración 012. *Se comprueba:* cada caso con pruebas, incluidos dos avisos a la vez.
- [x] **P2 — Conexión con Wompi.** Firmas, consulta con llave privada, aviso y regreso. *Archivos:* `urbana/wompi.py`, `urbana/config.py`, `.env.example`. *Se comprueba:* con los ejemplos oficiales de firma, avisos falsos, repetidos y en desorden, y Wompi caído.
- [x] **P3 — Páginas.** Ir a pagar, pago en proceso y regreso, para invitado y cuenta. *Archivos:* `urbana/tienda.py`, `pedido.html`, `compra.html`. *Se comprueba:* recorridos en navegador, celular y teclado.
- [x] **P4 — Envío en el total.** Tarifa fija y gratis desde un monto, editables en el panel. *Se comprueba:* carrito, compra, pedido y monto firmado coinciden.
- [x] **P5 — Panel y conciliación.** Pedidos por resolver, medio de pago, y la tarea cada 5 minutos. *Archivos:* `urbana/panel.py`, `scripts/conciliar_pagos.py`. *Se comprueba:* un aviso perdido se corrige solo.
- [ ] **P6 — Pruebas en Sandbox.** Con tus llaves de prueba en `.env`: tarjeta, Nequi y PSE, aprobados y rechazados. *Se comprueba:* el panel de Wompi y el de URBANA muestran lo mismo.
- [ ] **P7 — Salida.** Llaves de producción, una compra real pequeña y su anulación, y guía de incidentes.

P6 y P7 esperan tu cuenta de Wompi.

**Resuelto con la documentación oficial:** los pagos [se buscan por referencia](https://app.swaggerhub.com/apis-docs/waybox/wompi/1.2.0) con la llave privada, y un pago rechazado [se puede reintentar 3 minutos](https://docs.wompi.co/docs/colombia/reintento-de-pago/) con la misma referencia. Por eso un rechazo conserva las unidades 5 minutos.

**Por confirmar en Sandbox:** la firma de un aviso real (el ejemplo publicado no corresponde a sus propios datos), que la búsqueda incluya los pagos en proceso, y cómo se desactiva el efectivo.

## 9. Riesgos

| Riesgo | Respuesta |
| --- | --- |
| Cobrar sin tener unidades | Reserva alargada mientras el pago está en proceso, y aviso `FALTANTE` si aun así ocurre |
| Cobrar dos veces | Un solo pedido por pagar; un segundo pago se detecta y se avisa |
| Aviso falso de pago aprobado | Firma, monto, moneda, referencia y ambiente |
| Mezclar pruebas y producción | La tienda no arranca si las llaves son de otro ambiente |
| Wompi no responde | El pedido queda "confirmando" y se consulta de nuevo; nunca se da por rechazado |
| Volver atrás | Vaciar las llaves apaga los pagos nuevos; los avisos de pagos ya hechos se siguen recibiendo mientras quede la clave de eventos |

## 10. Fuera de este plan

Guardar tarjetas, pagos por cuotas propios, contraentrega, varias pasarelas a la vez, devoluciones automáticas y estados de envío.

## Fuentes

- Wompi: [planes y tarifas](https://wompi.com/es/co/planes-tarifas/), [Plan Avanzado Agregador](https://wompi.com/es/co/planes-tarifas/plan-avanzado-agregador), [checkout](https://docs.wompi.co/docs/colombia/widget-checkout-web/), [eventos](https://docs.wompi.co/docs/colombia/eventos/), [transacciones](https://docs.wompi.co/docs/colombia/transacciones/), [datos de prueba](https://docs.wompi.co/docs/colombia/datos-de-prueba-en-sandbox/), [reversiones](https://soporte.wompi.co/hc/es-419/articles/360046916653--C%C3%B3mo-se-gestiona-la-reversi%C3%B3n-de-una-transacci%C3%B3n-con-Tarjeta-de-cr%C3%A9dito), [crear cuenta](https://wompi.com/es/co/ayuda/como-crear-cuenta)
- [Tarifas de Davipay](https://www.davipay.com/tarifas/)
- Bold: [tarifas](https://bold.co/tarifas), [avisos](https://developers.bold.co/webhook)
- [Comisiones de Mercado Pago](https://www.mercadopago.com.co/ayuda/costo-recibir-pagos_1774) (leídas en el buscador)
