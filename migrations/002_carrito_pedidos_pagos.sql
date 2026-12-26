CREATE TABLE IF NOT EXISTS cart_items (
  user_id VARCHAR(36) NOT NULL,
  product_id VARCHAR(36) NOT NULL,
  size VARCHAR(12) NOT NULL DEFAULT 'Única',
  qty INT UNSIGNED NOT NULL,
  added_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (user_id, product_id, size),
  CONSTRAINT ck_cart_qty CHECK (qty > 0),
  CONSTRAINT fk_cart_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT fk_cart_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- status: PENDIENTE, PAGADO, RECHAZADO, ANULADO o ERROR.
-- inventory: PENDIENTE (sin descontar), DESCONTADO, FALTANTE (pagado sin
-- unidades suficientes, el dueño debe resolverlo) o DEVUELTO (pago anulado).
CREATE TABLE IF NOT EXISTS orders (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  reference VARCHAR(64) NOT NULL,
  user_id VARCHAR(36) NOT NULL,
  status VARCHAR(12) NOT NULL DEFAULT 'PENDIENTE',
  inventory VARCHAR(12) NOT NULL DEFAULT 'PENDIENTE',
  amount_in_cents BIGINT UNSIGNED NOT NULL,
  currency CHAR(3) NOT NULL DEFAULT 'COP',
  paid_transaction_id VARCHAR(100) NULL,
  ship_name VARCHAR(80) NOT NULL,
  ship_phone VARCHAR(20) NOT NULL,
  ship_address VARCHAR(200) NOT NULL,
  ship_city VARCHAR(80) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  UNIQUE KEY uq_orders_reference (reference),
  KEY ix_orders_user (user_id, created_at),
  CONSTRAINT fk_orders_user FOREIGN KEY (user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Nombre, precio e imagen se copian para que el pedido no cambie si el
-- producto se edita o se elimina del catálogo.
CREATE TABLE IF NOT EXISTS order_items (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  order_id BIGINT UNSIGNED NOT NULL,
  product_id VARCHAR(36) NULL,
  name VARCHAR(80) NOT NULL,
  image VARCHAR(2000) NOT NULL,
  size VARCHAR(12) NOT NULL,
  unit_price INT UNSIGNED NOT NULL,
  qty INT UNSIGNED NOT NULL,
  CONSTRAINT fk_items_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE,
  CONSTRAINT fk_items_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS payment_transactions (
  id VARCHAR(100) NOT NULL PRIMARY KEY,
  order_id BIGINT UNSIGNED NOT NULL,
  status VARCHAR(12) NOT NULL,
  amount_in_cents BIGINT UNSIGNED NOT NULL,
  currency CHAR(3) NOT NULL,
  payment_method VARCHAR(40) NOT NULL DEFAULT '',
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  KEY ix_transactions_order (order_id),
  CONSTRAINT fk_transactions_order FOREIGN KEY (order_id) REFERENCES orders (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
