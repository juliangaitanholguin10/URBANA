-- stock NULL significa que nadie ha contado esa talla: se muestra, pero no se vende.
CREATE TABLE IF NOT EXISTS variants (
  id VARCHAR(36) NOT NULL PRIMARY KEY,
  product_id VARCHAR(36) NOT NULL,
  size VARCHAR(12) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  position SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  stock INT UNSIGNED NULL,
  UNIQUE KEY uq_variants_size (product_id, size),
  CONSTRAINT fk_variants_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
