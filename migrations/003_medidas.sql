-- measurements guarda la tabla completa: {"columns": ["Pecho", ...], "rows": [{"size": "M", "values": [54, ...]}]} en centímetros.
CREATE TABLE IF NOT EXISTS size_guides (
  id VARCHAR(36) NOT NULL PRIMARY KEY,
  name VARCHAR(80) NOT NULL,
  instructions VARCHAR(1000) NOT NULL DEFAULT '',
  measurements JSON NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
