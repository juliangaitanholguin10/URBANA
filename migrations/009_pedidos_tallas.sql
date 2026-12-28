ALTER TABLE order_items
  ADD COLUMN variant_id VARCHAR(36) NULL,
  ADD CONSTRAINT fk_items_variant FOREIGN KEY (variant_id) REFERENCES variants (id) ON DELETE SET NULL;
