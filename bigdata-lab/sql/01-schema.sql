USE practicum;
CREATE TABLE IF NOT EXISTS batch_stats (
  city VARCHAR(32) PRIMARY KEY,
  n BIGINT NOT NULL,
  total DECIMAL(12,2) NOT NULL
) CHARACTER SET utf8mb4;
CREATE TABLE IF NOT EXISTS stream_stats (
  run_id VARCHAR(64) NOT NULL,
  window_start DATETIME NOT NULL,
  city VARCHAR(32) NOT NULL,
  n BIGINT NOT NULL,
  PRIMARY KEY(run_id, window_start, city)
) CHARACTER SET utf8mb4;
