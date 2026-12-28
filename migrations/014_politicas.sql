-- Textos de las políticas editados en el panel. Sin fila se usa el borrador de urbana/politicas; published_at vacío: nadie más la ve.
CREATE TABLE IF NOT EXISTS policies (
  slug VARCHAR(20) NOT NULL PRIMARY KEY,
  body TEXT NOT NULL,
  published_at DATETIME(6) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
