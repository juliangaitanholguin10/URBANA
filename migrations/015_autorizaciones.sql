-- Cada texto publicado de una política, tal como lo vio el cliente. id es el sha256 del texto.
CREATE TABLE IF NOT EXISTS policy_texts (
  id CHAR(64) NOT NULL PRIMARY KEY,
  body TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
INSERT IGNORE INTO policy_texts (id, body) SELECT SHA2(body, 256), body FROM policies WHERE slug = 'datos' AND published_at IS NOT NULL;
-- Prueba de cada autorización de datos. Se conserva aunque se borre la cuenta.
CREATE TABLE IF NOT EXISTS consents (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  email VARCHAR(254) NOT NULL,
  user_id VARCHAR(36) NULL,
  order_id BIGINT UNSIGNED NULL,
  statement VARCHAR(300) NOT NULL,
  text_id CHAR(64) NOT NULL,
  created_at DATETIME(6) NOT NULL,
  KEY ix_consents_email (email),
  CONSTRAINT fk_consents_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_consents_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE SET NULL,
  CONSTRAINT fk_consents_text FOREIGN KEY (text_id) REFERENCES policy_texts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
