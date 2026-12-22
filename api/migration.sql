CREATE TABLE IF NOT EXISTS accounts (username TEXT PRIMARY KEY, digest TEXT, access_role TEXT, revision TEXT);
CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, username TEXT, expires DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS vault (alias TEXT PRIMARY KEY, provider TEXT, ciphertext TEXT, scope TEXT);
CREATE TABLE IF NOT EXISTS crons (workflow_id TEXT PRIMARY KEY, expression TEXT, zone TEXT, due DOUBLE PRECISION, payload TEXT);
CREATE TABLE IF NOT EXISTS catalog (id TEXT PRIMARY KEY, name TEXT, definition TEXT);
CREATE INDEX IF NOT EXISTS runs_recent ON runs(created);
CREATE INDEX IF NOT EXISTS expired_lease ON tasks(status,lease_until);
CREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY);
INSERT INTO migrations VALUES(1) ON CONFLICT DO NOTHING;
