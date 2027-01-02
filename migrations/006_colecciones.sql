-- Una colección con opens_at es un drop. Las fechas se guardan en UTC.
CREATE TABLE IF NOT EXISTS collections (
  id VARCHAR(36) NOT NULL PRIMARY KEY,
  slug VARCHAR(100) NOT NULL,
  name VARCHAR(80) NOT NULL,
  description VARCHAR(400) NOT NULL DEFAULT '',
  image VARCHAR(2000) NOT NULL DEFAULT '',
  position SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  published TINYINT(1) NOT NULL DEFAULT 0,
  opens_at DATETIME NULL,
  closes_at DATETIME NULL,
  UNIQUE KEY uq_collections_slug (slug),
  CONSTRAINT ck_collections_dates CHECK (closes_at IS NULL OR closes_at > opens_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS collection_products (
  collection_id VARCHAR(36) NOT NULL,
  product_id VARCHAR(36) NOT NULL,
  position SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (collection_id, product_id),
  KEY ix_collection_products_order (collection_id, position),
  CONSTRAINT fk_cp_collection FOREIGN KEY (collection_id) REFERENCES collections (id) ON DELETE CASCADE,
  CONSTRAINT fk_cp_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS looks (
  id VARCHAR(36) NOT NULL PRIMARY KEY,
  slug VARCHAR(100) NOT NULL,
  title VARCHAR(80) NOT NULL,
  image VARCHAR(2000) NOT NULL,
  image_alt VARCHAR(200) NOT NULL,
  collection_id VARCHAR(36) NULL,
  position SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  published TINYINT(1) NOT NULL DEFAULT 0,
  UNIQUE KEY uq_looks_slug (slug),
  CONSTRAINT fk_looks_collection FOREIGN KEY (collection_id) REFERENCES collections (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS look_products (
  look_id VARCHAR(36) NOT NULL,
  product_id VARCHAR(36) NOT NULL,
  position SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (look_id, product_id),
  CONSTRAINT fk_lp_look FOREIGN KEY (look_id) REFERENCES looks (id) ON DELETE CASCADE,
  CONSTRAINT fk_lp_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Las líneas que la marca ya nombra. Quedan sin publicar hasta que el dueño les asigne prendas.
INSERT IGNORE INTO collections (id, slug, name, position) VALUES
  ('col-baggy', 'baggy', 'Baggy', 1),
  ('col-oversized', 'oversized', 'Oversized', 2),
  ('col-street', 'street', 'Street', 3),
  ('col-luxe', 'luxe', 'Luxe', 4),
  ('col-tenis', 'tenis', 'Tenis', 5);
