-- inventory suma dos estados: RESERVADO (apartado hasta reserved_until) y LIBERADO (no se pagó).
ALTER TABLE orders
  MODIFY COLUMN user_id VARCHAR(36) NULL,
  ADD COLUMN cart_id VARCHAR(36) NULL,
  ADD COLUMN email VARCHAR(254) NOT NULL DEFAULT '',
  ADD COLUMN access_hash CHAR(64) NULL,
  ADD COLUMN request_key VARCHAR(64) NULL,
  ADD COLUMN reserved_until DATETIME(6) NULL,
  ADD UNIQUE KEY uq_orders_request (cart_id, request_key),
  ADD KEY ix_orders_reserved (inventory, reserved_until),
  ADD CONSTRAINT fk_orders_cart FOREIGN KEY (cart_id) REFERENCES carts (id) ON DELETE SET NULL;
