-- stock y sizes quedan solo como referencia: las unidades reales están en variants.
ALTER TABLE products
  ADD COLUMN slug VARCHAR(100) NULL,
  ADD COLUMN published TINYINT(1) NOT NULL DEFAULT 1,
  ADD COLUMN size_guide_id VARCHAR(36) NULL,
  ADD COLUMN care VARCHAR(600) NOT NULL DEFAULT '',
  ADD UNIQUE KEY uq_products_slug (slug),
  ADD CONSTRAINT fk_products_guide FOREIGN KEY (size_guide_id) REFERENCES size_guides (id) ON DELETE SET NULL;
