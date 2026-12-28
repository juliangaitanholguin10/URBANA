-- checkout_at: última vez que el cliente salió a pagar. payment_checked_at: última consulta a la pasarela.
ALTER TABLE orders
  ADD COLUMN checkout_at DATETIME(6) NULL,
  ADD COLUMN payment_checked_at DATETIME(6) NULL,
  ADD KEY ix_orders_checkout (checkout_at);
-- issue: dinero recibido que el dueño debe resolver: FALTANTE, DUPLICADO, REEMPLAZADO o MONTO.
ALTER TABLE payment_transactions
  ADD COLUMN issue VARCHAR(12) NULL,
  ADD COLUMN resolved_at DATETIME(6) NULL,
  ADD COLUMN resolved_note VARCHAR(300) NOT NULL DEFAULT '',
  ADD KEY ix_transactions_issue (issue, resolved_at);
UPDATE payment_transactions t JOIN orders o ON o.paid_transaction_id = t.id SET t.issue = 'FALTANTE' WHERE o.inventory = 'FALTANTE';
