-- Unidades que el pedido pagado ya descontó. Es menos que qty cuando se pagó y no alcanzaban.
ALTER TABLE order_items ADD COLUMN taken INT UNSIGNED NOT NULL DEFAULT 0;
UPDATE order_items i JOIN orders o ON o.id = i.order_id SET i.taken = i.qty WHERE o.inventory = 'DESCONTADO';
