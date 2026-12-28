-- Solicitudes de los clientes. access_hash protege el enlace privado e impide radicar dos veces el mismo envío. ip se borra después de una hora.
CREATE TABLE IF NOT EXISTS claims (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  reference VARCHAR(20) NOT NULL,
  access_hash CHAR(64) NOT NULL,
  kind VARCHAR(20) NOT NULL,
  name VARCHAR(80) NOT NULL,
  email VARCHAR(254) NOT NULL,
  order_reference VARCHAR(64) NULL,
  message TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'RECIBIDO',
  ip VARCHAR(45) NULL,
  created_at DATETIME(6) NOT NULL,
  UNIQUE KEY uq_claims_reference (reference),
  UNIQUE KEY uq_claims_access (access_hash),
  KEY ix_claims_status (status, created_at),
  KEY ix_claims_ip (ip, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
-- Cada respuesta de la tienda, con el estado en que dejó la solicitud.
CREATE TABLE IF NOT EXISTS claim_updates (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  claim_id BIGINT UNSIGNED NOT NULL,
  status VARCHAR(20) NOT NULL,
  note TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL,
  CONSTRAINT fk_claim_updates_claim FOREIGN KEY (claim_id) REFERENCES claims (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
ALTER TABLE consents ADD COLUMN claim_id BIGINT UNSIGNED NULL,
  ADD CONSTRAINT fk_consents_claim FOREIGN KEY (claim_id) REFERENCES claims (id) ON DELETE SET NULL;
