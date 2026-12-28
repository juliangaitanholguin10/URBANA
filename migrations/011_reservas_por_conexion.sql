-- Conexión desde la que se apartó el pedido. Se borra cuando el pedido se paga, se rechaza o se anula.
ALTER TABLE orders ADD COLUMN reserved_ip VARCHAR(45) NULL;
