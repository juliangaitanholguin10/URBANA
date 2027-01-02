-- Tarifa de envío en pesos. Hay una sola fila; sin ella el envío está sin definir. free_from vacío: nunca es gratis.
CREATE TABLE IF NOT EXISTS shipping_rate (
  id TINYINT UNSIGNED NOT NULL PRIMARY KEY DEFAULT 1,
  price INT UNSIGNED NOT NULL,
  free_from INT UNSIGNED NULL,
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  CONSTRAINT one_shipping_rate CHECK (id = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
-- Envío cobrado en el pedido, ya incluido en amount_in_cents. Vacío: el pedido se hizo sin tarifa definida.
ALTER TABLE orders ADD COLUMN shipping_in_cents BIGINT UNSIGNED NULL;
