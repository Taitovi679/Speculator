PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS facts(event_id TEXT PRIMARY KEY, source TEXT NOT NULL, entity TEXT NOT NULL,
 kind TEXT NOT NULL, region TEXT, observed_at TEXT NOT NULL, available_at TEXT NOT NULL,
 payload TEXT NOT NULL, supersedes TEXT REFERENCES facts(event_id));
CREATE INDEX IF NOT EXISTS facts_time ON facts(entity,available_at,observed_at);
CREATE TRIGGER IF NOT EXISTS immutable_update BEFORE UPDATE ON facts BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_delete BEFORE DELETE ON facts BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, as_of TEXT NOT NULL, computed_at TEXT NOT NULL,
 config_version TEXT NOT NULL, algorithm_version TEXT NOT NULL, config_hash TEXT NOT NULL, seed INTEGER);
CREATE TABLE IF NOT EXISTS decisions(run_id TEXT REFERENCES runs, lot TEXT, region TEXT, profile TEXT,
 strategy TEXT, inputs_json TEXT NOT NULL, result_json TEXT NOT NULL,
 PRIMARY KEY(run_id,lot,region,profile,strategy));
CREATE TABLE IF NOT EXISTS ledger(run_id TEXT REFERENCES runs, portfolio TEXT, stress TEXT, path INTEGER,
 seq INTEGER, lot TEXT, event_at TEXT, kind TEXT, cash_delta_kopecks INTEGER, minutes INTEGER,
 PRIMARY KEY(run_id,portfolio,stress,path,seq));
