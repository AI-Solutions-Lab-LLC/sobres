-- schema version 4 with sample rows; produced by scripts/schema_fixture.py
BEGIN TRANSACTION;
CREATE TABLE fetch_log (
	id TEXT NOT NULL, 
	provider TEXT NOT NULL, 
	dataset TEXT NOT NULL, 
	symbol TEXT NOT NULL, 
	range_start DATE NOT NULL, 
	range_end DATE NOT NULL, 
	fetched_at TEXT NOT NULL, 
	ttl_seconds INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO "fetch_log" VALUES('322c44623ff8430aaecaeed814b0f4a8','yfinance','prices_adj_close','AAPL','2020-01-01','2020-01-31','2026-09-12T10:00:00.000000Z',86400);
CREATE TABLE goal (
	name TEXT NOT NULL, 
	kind TEXT NOT NULL, 
	params TEXT NOT NULL, 
	created_at TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	PRIMARY KEY (name)
);
CREATE TABLE job (
	id TEXT NOT NULL, 
	command TEXT NOT NULL, 
	params TEXT NOT NULL, 
	state TEXT NOT NULL, 
	progress FLOAT NOT NULL, 
	result TEXT, 
	error TEXT, 
	run_id TEXT, 
	trace_context TEXT, 
	created_at TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	finished_at TEXT, 
	PRIMARY KEY (id)
);
CREATE TABLE job_lease (
	job_id TEXT NOT NULL, 
	owner TEXT NOT NULL, 
	acquired_at TEXT NOT NULL, 
	expires_at TEXT NOT NULL, 
	heartbeat_at TEXT NOT NULL, 
	PRIMARY KEY (job_id)
);
CREATE TABLE kv (
	"key" TEXT NOT NULL, 
	value TEXT, 
	updated_at TEXT NOT NULL, 
	PRIMARY KEY ("key")
);
INSERT INTO "kv" VALUES('greeting','{"hello":"world"}','2026-10-09T01:26:34.344692Z');
CREATE TABLE model_event (
	id TEXT NOT NULL, 
	action TEXT NOT NULL, 
	kind TEXT NOT NULL, 
	name TEXT NOT NULL, 
	version INTEGER NOT NULL, 
	actor TEXT NOT NULL, 
	reason TEXT NOT NULL, 
	detail TEXT NOT NULL, 
	created_at TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE model_version (
	kind TEXT NOT NULL, 
	name TEXT NOT NULL, 
	version INTEGER NOT NULL, 
	spec TEXT NOT NULL, 
	state TEXT NOT NULL, 
	evidence TEXT NOT NULL, 
	created_at TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	CONSTRAINT pk_model_version PRIMARY KEY (kind, name, version)
);
CREATE TABLE observation (
	provider TEXT NOT NULL, 
	dataset TEXT NOT NULL, 
	symbol TEXT NOT NULL, 
	date DATE NOT NULL, 
	value FLOAT, 
	CONSTRAINT pk_observation PRIMARY KEY (provider, dataset, symbol, date)
);
INSERT INTO "observation" VALUES('yfinance','prices_adj_close','AAPL','2020-01-02',100.5);
INSERT INTO "observation" VALUES('yfinance','prices_adj_close','AAPL','2020-01-03',101.0);
CREATE TABLE paper_position (
	id TEXT NOT NULL, 
	security_id TEXT NOT NULL, 
	fiscal_quarter TEXT NOT NULL, 
	contract_id TEXT NOT NULL, 
	contracts INTEGER NOT NULL, 
	entry_session DATE NOT NULL, 
	entry_price FLOAT NOT NULL, 
	exit_deadline DATE NOT NULL, 
	commission FLOAT NOT NULL, 
	exit_session DATE, 
	exit_price FLOAT, 
	state TEXT NOT NULL, 
	actor TEXT NOT NULL, 
	note TEXT NOT NULL, 
	created_at TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE portfolio (
	name TEXT NOT NULL, 
	tickers TEXT NOT NULL, 
	weights TEXT, 
	created_at TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	PRIMARY KEY (name)
);
CREATE TABLE recommendation_pointer (
	security_id TEXT NOT NULL, 
	fiscal_quarter TEXT NOT NULL, 
	revision INTEGER NOT NULL, 
	updated_at TEXT NOT NULL, 
	CONSTRAINT pk_recommendation_pointer PRIMARY KEY (security_id, fiscal_quarter)
);
CREATE TABLE recommendation_revision (
	security_id TEXT NOT NULL, 
	fiscal_quarter TEXT NOT NULL, 
	revision INTEGER NOT NULL, 
	status TEXT NOT NULL, 
	payload TEXT NOT NULL, 
	artifact_id TEXT NOT NULL, 
	checksum TEXT NOT NULL, 
	reason TEXT NOT NULL, 
	expires_at TEXT, 
	created_at TEXT NOT NULL, 
	CONSTRAINT pk_recommendation_revision PRIMARY KEY (security_id, fiscal_quarter, revision)
);
CREATE TABLE run (
	id TEXT NOT NULL, 
	command TEXT NOT NULL, 
	params TEXT NOT NULL, 
	estimators TEXT NOT NULL, 
	window TEXT NOT NULL, 
	result TEXT NOT NULL, 
	summary TEXT NOT NULL, 
	created_at TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE schema_version (
	version INTEGER NOT NULL, 
	name TEXT NOT NULL, 
	applied_at TEXT NOT NULL, 
	PRIMARY KEY (version)
);
INSERT INTO "schema_version" VALUES(1,'initial-cache-and-kv','2026-09-12T00:00:00.000000Z');
INSERT INTO "schema_version" VALUES(2,'application-state','2026-09-12T00:00:00.000000Z');
INSERT INTO "schema_version" VALUES(3,'trading-records','2026-09-12T00:00:00.000000Z');
INSERT INTO "schema_version" VALUES(4,'options-operational','2026-09-12T00:00:00.000000Z');
CREATE TABLE score_threshold (
	score_version INTEGER NOT NULL, 
	threshold FLOAT NOT NULL, 
	actor TEXT NOT NULL, 
	reason TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	PRIMARY KEY (score_version)
);
CREATE TABLE series_meta (
	provider TEXT NOT NULL, 
	dataset TEXT NOT NULL, 
	symbol TEXT NOT NULL, 
	meta TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	CONSTRAINT pk_series_meta PRIMARY KEY (provider, dataset, symbol)
);
INSERT INTO "series_meta" VALUES('yfinance','prices_adj_close','AAPL','{"currency":"USD"}','2026-10-09T01:26:34.344017Z');
CREATE TABLE trade_fill (
	id TEXT NOT NULL, 
	broker_order_id TEXT NOT NULL, 
	order_id TEXT, 
	symbol TEXT NOT NULL, 
	side TEXT NOT NULL, 
	quantity FLOAT NOT NULL, 
	price FLOAT NOT NULL, 
	filled_at TEXT NOT NULL, 
	source TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE trade_intent (
	id TEXT NOT NULL, 
	kind TEXT NOT NULL, 
	broker TEXT NOT NULL, 
	account_id TEXT NOT NULL, 
	environment TEXT NOT NULL, 
	plan_hash TEXT NOT NULL, 
	"plan" TEXT NOT NULL, 
	portfolio TEXT, 
	run_id TEXT, 
	state TEXT NOT NULL, 
	created_at TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE trade_order (
	id TEXT NOT NULL, 
	intent_id TEXT NOT NULL, 
	symbol TEXT NOT NULL, 
	side TEXT NOT NULL, 
	quantity FLOAT NOT NULL, 
	status TEXT NOT NULL, 
	broker_order_id TEXT, 
	filled_quantity FLOAT NOT NULL, 
	filled_avg_price FLOAT, 
	submitted_at TEXT, 
	updated_at TEXT NOT NULL, 
	raw TEXT, 
	PRIMARY KEY (id)
);
CREATE TABLE watchlist (
	name TEXT NOT NULL, 
	symbols TEXT NOT NULL, 
	updated_at TEXT NOT NULL, 
	PRIMARY KEY (name)
);
COMMIT;
