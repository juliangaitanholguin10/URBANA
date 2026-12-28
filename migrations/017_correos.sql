-- Correos por enviar. Se anotan junto con el pedido o el reclamo y los envía scripts/enviar_correos.py.
CREATE TABLE IF NOT EXISTS emails (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  kind VARCHAR(30) NOT NULL,
  recipient VARCHAR(254) NOT NULL,
  subject VARCHAR(200) NOT NULL,
  body TEXT NOT NULL,
  attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
  next_at DATETIME(6) NOT NULL,
  last_error VARCHAR(100) NULL,
  created_at DATETIME(6) NOT NULL,
  sent_at DATETIME(6) NULL,
  KEY ix_emails_pending (sent_at, next_at),
  KEY ix_emails_recipient (recipient, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
-- Plazo que se le promete al cliente antes de pagar y en su confirmación.
ALTER TABLE shipping_rate ADD COLUMN delivery_time VARCHAR(80) NULL;
