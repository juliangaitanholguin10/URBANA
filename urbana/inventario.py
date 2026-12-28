"""Única fuente de cuánto queda de cada talla y si se puede vender.

    disponible = unidades contadas - reservas vigentes de otros

Una reserva es un pedido RESERVADO cuyo reserved_until no ha pasado. Al vencer
deja de contar por sí sola: no hay tarea que la libere.

Dentro de una transacción el orden de bloqueo es carrito, pedidos y tallas.
"""
import re
from datetime import datetime, timedelta, timezone

from flask import current_app

from .db import fetch_all, run
from .security import ApiError

RESERVA = timedelta(minutes=15)
# Con la reserva inicial suma una hora: PSE y Nequi pueden tardar en confirmar.
EN_PROCESO = timedelta(minutes=45)
# Wompi da 3 minutos para reintentar un pago rechazado con la misma referencia.
REINTENTO = timedelta(minutes=5)
MAXIMO_EN_DROP = 2
MAXIMO_POR_PEDIDO = 10
# Amplio porque muchos celulares comparten una misma IP.
RESERVAS_POR_CONEXION = 20
DESFASE_MAXIMO = 30
RESERVADO = ('SELECT i.variant_id, SUM(i.qty) AS qty FROM orders o JOIN order_items i ON i.order_id = o.id '
             "WHERE o.inventory = 'RESERVADO' AND o.reserved_until > %s")
BOGOTA = timezone(timedelta(hours=-5))  # Colombia no usa horario de verano y Windows no trae zonas horarias.


class SinUnidades(ApiError):
    def __init__(self, message):
        super().__init__(message, 409)


class DemasiadasUnidades(ApiError):
    def __init__(self, total):
        super().__init__(f'Cada pedido lleva máximo {MAXIMO_POR_PEDIDO} unidades y tu carrito tiene {total}. '
                         f"Quita {total - MAXIMO_POR_PEDIDO} para continuar.", 409)


class DemasiadasReservas(ApiError):
    def __init__(self):
        super().__init__('Hay muchos pedidos sin pagar desde tu conexión. Inténtalo en 15 minutos o usa otra red.', 429)


class VentaCerrada(ApiError):
    def __init__(self, message):
        super().__init__(message, 409)


def ahora():
    """Hora UTC sin zona, como se guarda en MySQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def desfase_reloj():
    """Segundos entre el reloj de la tienda y el de MySQL. Si se separan, una de las dos horas está mal y los drops también."""
    return round(abs((ahora() - fetch_all('SELECT UTC_TIMESTAMP(6) AS hora')[0]['hora']).total_seconds()))


def fecha_bogota(value):
    local = value.replace(tzinfo=timezone.utc).astimezone(BOGOTA)
    return f"{local:%d/%m/%Y} a las {local:%H:%M}"


def desde_bogota(value):
    """Fecha escrita en un campo datetime-local, en hora de Bogotá, a UTC."""
    try:
        return datetime.fromisoformat(value).replace(tzinfo=BOGOTA).astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        raise ApiError('Escribe una fecha y hora válidas.')


def campo_bogota(value):
    return f'{value.replace(tzinfo=timezone.utc).astimezone(BOGOTA):%Y-%m-%dT%H:%M}' if value else ''


def orden_talla(size):
    """Las tallas de letras van de menor a mayor y las de números por su valor."""
    letters = ['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL']
    name, number = size.upper(), re.match(r'\d+(?:[.,]\d+)?', size)
    if name in letters:
        return 0, letters.index(name), name
    return (1, float(number[0].replace(',', '.')), name) if number else (2, 0, name)


def _marks(values):
    return ','.join(['%s'] * len(values))


def consultar(product_ids, cart_id=None, order_id=None):
    """Tallas de cada prenda con sus unidades disponibles.

    cart_id y order_id excluyen la reserva propia, para que nadie se vea agotado por su compra.
    """
    product_ids = list(dict.fromkeys(product_ids))
    if not product_ids:
        return {}
    own, params = '', [ahora()]
    if cart_id:
        own += ' AND (o.cart_id IS NULL OR o.cart_id <> %s)'
        params.append(cart_id)
    if order_id:
        own += ' AND o.id <> %s'
        params.append(order_id)
    rows = fetch_all(
        'SELECT v.id, v.product_id, v.size, v.stock, COALESCE(r.qty, 0) AS reserved FROM variants v '
        f'LEFT JOIN ({RESERVADO}{own} GROUP BY i.variant_id) r ON r.variant_id = v.id '
        f'WHERE v.product_id IN ({_marks(product_ids)}) ORDER BY v.product_id, v.position, v.id', (*params, *product_ids))
    found = {product_id: [] for product_id in product_ids}
    for row in rows:
        counted = row['stock'] is not None
        found[row['product_id']].append({
            'id': row['id'], 'size': row['size'], 'count': row['stock'],
            'available': max(0, row['stock'] - int(row['reserved'])) if counted else 0, 'counted': counted})
    return found


def con_unidades(size=None):
    """Condición SQL y sus datos para dejar solo prendas que se pueden comprar ahora, en general o en una talla."""
    now = ahora()
    sql = (f'p.id IN (SELECT v.product_id FROM variants v LEFT JOIN ({RESERVADO} GROUP BY i.variant_id) r ON r.variant_id = v.id '
           f"WHERE v.stock > COALESCE(r.qty, 0){' AND v.size = %s' if size else ''}) "
           'AND p.id NOT IN (SELECT cp.product_id FROM collection_products cp JOIN collections c ON c.id = cp.collection_id WHERE c.opens_at > %s)')
    return sql, [now, *([size] if size else []), now]


def ventas(product_ids):
    """Por prenda: si está publicada, fecha en que abre su venta (o None) y si está en un drop abierto."""
    product_ids = list(dict.fromkeys(product_ids))
    if not product_ids:
        return {}
    now = ahora()
    found = {row['id']: {'published': bool(row['published']), 'opens_at': None, 'in_drop': False}
             for row in fetch_all(f'SELECT id, published FROM products WHERE id IN ({_marks(product_ids)})', product_ids)}
    # Cuenta también los drops sin publicar: una prenda preparada no debe venderse antes.
    for row in fetch_all('SELECT cp.product_id, c.opens_at, c.closes_at FROM collection_products cp '
                         'JOIN collections c ON c.id = cp.collection_id '
                         f'WHERE c.opens_at IS NOT NULL AND cp.product_id IN ({_marks(product_ids)})', product_ids):
        sale = found[row['product_id']]
        if row['opens_at'] > now:
            sale['opens_at'] = max(sale['opens_at'] or row['opens_at'], row['opens_at'])
        elif row['closes_at'] is None or row['closes_at'] > now:
            sale['in_drop'] = True
    return found


def problemas(lines, cart_id=None, order_id=None):
    """Error por talla de cada línea que no se puede vender ahora. Cada una trae variant_id, product_id, name, size y qty."""
    products = [line['product_id'] for line in lines]
    sales, found, totals = ventas(products), {}, {}
    sizes = {size['id']: size for group in consultar(products, cart_id, order_id).values() for size in group}
    for line in lines:
        totals[line['product_id']] = totals.get(line['product_id'], 0) + line['qty']
    for line in lines:
        error = _problema(line, sales.get(line['product_id']), sizes.get(line['variant_id']), totals[line['product_id']])
        if error:
            found[line['variant_id']] = error
    return found


def _problema(line, sale, size, total):
    piece = f"{line['name']}, talla {line['size']}"
    if not sale or not size or not sale['published']:
        return SinUnidades(f'{piece}: ya no está a la venta.')
    if sale['opens_at']:
        return VentaCerrada(f"{line['name']} sale a la venta el {fecha_bogota(sale['opens_at'])}.")
    if not size['counted']:
        return SinUnidades(f'{piece}: todavía no está a la venta.')
    if not size['available']:
        return SinUnidades(f'{piece}: agotada.')
    if line['qty'] > size['available']:
        return SinUnidades(f"{piece}: {'queda' if size['available'] == 1 else 'quedan'} {size['available']}.")
    if sale['in_drop'] and total > MAXIMO_EN_DROP:
        return VentaCerrada(f"Puedes llevar máximo {MAXIMO_EN_DROP} unidades de {line['name']} en este drop.")
    return None


def bloquear(variant_ids):
    ids = sorted({variant_id for variant_id in variant_ids if variant_id})
    if ids:
        fetch_all(f'SELECT id FROM variants WHERE id IN ({_marks(ids)}) ORDER BY id FOR UPDATE', ids)


def limitar(lines, ip):
    """Frena a quien aparta mercancía sin intención de pagar. Se llama con la conexión en fila."""
    total = sum(line['qty'] for line in lines)
    if total > MAXIMO_POR_PEDIDO:
        raise DemasiadasUnidades(total)
    pending = fetch_all("SELECT COUNT(*) AS n FROM orders WHERE inventory = 'RESERVADO' AND reserved_until > %s AND reserved_ip = %s", (ahora(), ip))
    if pending[0]['n'] >= RESERVAS_POR_CONEXION:
        raise DemasiadasReservas()


def apartar(lines, cart_id, order_id=None):
    """Bloquea las tallas, comprueba que alcancen y devuelve hasta cuándo quedan apartadas."""
    bloquear(line['variant_id'] for line in lines)
    for error in problemas(lines, cart_id, order_id).values():
        raise error
    return ahora() + RESERVA


def alcanza(order_id):
    """Bloquea las tallas del pedido y dice si hay unidades para todo, sin tocar lo que otros tienen apartado."""
    items = fetch_all('SELECT product_id, variant_id, name, size, qty FROM order_items WHERE order_id = %s', (order_id,))
    bloquear(item['variant_id'] for item in items)
    sizes = {size['id']: size for group in consultar([i['product_id'] for i in items if i['product_id']], order_id=order_id).values()
             for size in group}
    return all(item['variant_id'] in sizes and sizes[item['variant_id']]['available'] >= item['qty'] for item in items)


def confirmar(order_id):
    """Descuenta todo el pedido o nada. Una reserva vencida sirve si todavía hay unidades."""
    if not alcanza(order_id):
        return False
    for item in fetch_all('SELECT variant_id, qty FROM order_items WHERE order_id = %s', (order_id,)):
        run('UPDATE variants SET stock = stock - %s WHERE id = %s', (item['qty'], item['variant_id']))
    return True


def devolver(order_id):
    """Regresa las unidades de un pedido pagado que se anuló."""
    items = fetch_all('SELECT i.variant_id, i.name, i.size, i.qty, v.stock FROM order_items i '
                      'LEFT JOIN variants v ON v.id = i.variant_id WHERE i.order_id = %s', (order_id,))
    bloquear(item['variant_id'] for item in items)
    for item in items:
        if item['stock'] is None:
            current_app.logger.warning('Pedido %s anulado: %s talla %s no tiene conteo y no se sumó.', order_id, item['name'], item['size'])
            continue
        run('UPDATE variants SET stock = stock + %s WHERE id = %s', (item['qty'], item['variant_id']))


def contar(variant_id, stock, previous):
    """Guarda el conteo del dueño solo si nadie lo cambió desde que lo vio."""
    changed = run('UPDATE variants SET stock = %s WHERE id = %s AND stock <=> %s', (stock, variant_id, previous)).rowcount
    if changed or fetch_all('SELECT id FROM variants WHERE id = %s AND stock <=> %s', (variant_id, stock)):
        return
    if not fetch_all('SELECT id FROM variants WHERE id = %s', (variant_id,)):
        raise ApiError('No encontramos esa talla.', 404)
    raise ApiError('El inventario cambió mientras lo editabas. Revisa el número actual y guarda de nuevo.', 409)


def apartadas(variant_id):
    """Unidades de una talla en pedidos que todavía están a tiempo de pagarse."""
    return sum(int(row['qty']) for row in fetch_all(f'{RESERVADO} AND i.variant_id = %s GROUP BY i.variant_id', (ahora(), variant_id)))
