-- schema version 6 with sample rows; produced by scripts/schema_fixture.py
BEGIN TRANSACTION;
CREATE TABLE backtest_run (
	id TEXT NOT NULL, 
	strategy_id TEXT NOT NULL, 
	status TEXT NOT NULL, 
	started_at TEXT NOT NULL, 
	finished_at TEXT, 
	window_start DATE NOT NULL, 
	window_end DATE NOT NULL, 
	selection_seasons TEXT NOT NULL, 
	holdout_seasons TEXT NOT NULL, 
	universe TEXT NOT NULL, 
	flags TEXT NOT NULL, 
	data_fingerprint TEXT NOT NULL, 
	seed INTEGER NOT NULL, 
	optimizer TEXT NOT NULL, 
	objective TEXT NOT NULL, 
	n_trials INTEGER NOT NULL, 
	sobres_version TEXT NOT NULL, 
	git_sha TEXT NOT NULL, 
	report_path TEXT, 
	report_sha256 TEXT, 
	summary TEXT NOT NULL, 
	holdout_opened_at TEXT, 
	holdout_trial_id TEXT, 
	holdout_contaminated BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE backtest_trade (
	id TEXT NOT NULL, 
	trial_id TEXT NOT NULL, 
	event_id TEXT NOT NULL, 
	ticker TEXT NOT NULL, 
	release_date DATE NOT NULL, 
	season TEXT NOT NULL, 
	leg TEXT NOT NULL, 
	contract TEXT NOT NULL, 
	cutoff_date DATE NOT NULL, 
	entry_date DATE, 
	exit_date DATE, 
	entry_price FLOAT, 
	exit_price FLOAT, 
	fees FLOAT NOT NULL, 
	net_pnl FLOAT, 
	return_on_debit FLOAT, 
	exit_rule TEXT, 
	status TEXT NOT NULL, 
	reason TEXT, 
	bs_target_price FLOAT, 
	sector TEXT, 
	debit FLOAT, 
	PRIMARY KEY (id)
);
CREATE TABLE backtest_trial (
	id TEXT NOT NULL, 
	run_id TEXT NOT NULL, 
	number INTEGER NOT NULL, 
	split TEXT NOT NULL, 
	state TEXT NOT NULL, 
	param_1_name TEXT, 
	param_1_value TEXT, 
	param_2_name TEXT, 
	param_2_value TEXT, 
	param_3_name TEXT, 
	param_3_value TEXT, 
	param_4_name TEXT, 
	param_4_value TEXT, 
	param_5_name TEXT, 
	param_5_value TEXT, 
	param_6_name TEXT, 
	param_6_value TEXT, 
	param_7_name TEXT, 
	param_7_value TEXT, 
	param_8_name TEXT, 
	param_8_value TEXT, 
	param_9_name TEXT, 
	param_9_value TEXT, 
	param_10_name TEXT, 
	param_10_value TEXT, 
	params TEXT NOT NULL, 
	n_events INTEGER NOT NULL, 
	n_trades INTEGER NOT NULL, 
	mean_return FLOAT, 
	sd_return FLOAT, 
	p05 FLOAT, 
	p25 FLOAT, 
	p50 FLOAT, 
	p75 FLOAT, 
	p95 FLOAT, 
	ci_low FLOAT, 
	ci_high FLOAT, 
	p_value FLOAT, 
	win_rate FLOAT, 
	sharpe FLOAT, 
	max_drawdown FLOAT, 
	cvar05 FLOAT, 
	expected_pnl FLOAT, 
	objective FLOAT, 
	metrics TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE backtesting_strategies (
	id TEXT NOT NULL, 
	name TEXT NOT NULL, 
	version INTEGER NOT NULL, 
	kind TEXT NOT NULL, 
	instrument TEXT NOT NULL, 
	title TEXT NOT NULL, 
	description TEXT NOT NULL, 
	spec_text TEXT NOT NULL, 
	spec_sha256 TEXT NOT NULL, 
	param_1_name TEXT, 
	param_1_value TEXT, 
	param_2_name TEXT, 
	param_2_value TEXT, 
	param_3_name TEXT, 
	param_3_value TEXT, 
	param_4_name TEXT, 
	param_4_value TEXT, 
	param_5_name TEXT, 
	param_5_value TEXT, 
	param_6_name TEXT, 
	param_6_value TEXT, 
	param_7_name TEXT, 
	param_7_value TEXT, 
	param_8_name TEXT, 
	param_8_value TEXT, 
	param_9_name TEXT, 
	param_9_value TEXT, 
	param_10_name TEXT, 
	param_10_value TEXT, 
	param_space TEXT NOT NULL, 
	created_at TEXT NOT NULL, 
	retired_at TEXT, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_backtesting_strategies_name_version UNIQUE (name, version)
);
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
INSERT INTO "fetch_log" VALUES('71bb5a028df44e25870a6c9beb3f4cf3','yfinance','prices_adj_close','AAPL','2020-01-01','2020-01-31','2026-09-12T10:00:00.000000Z',86400);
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
INSERT INTO "kv" VALUES('greeting','{"hello":"world"}','2026-10-15T02:20:19.841247Z');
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
	iv_at_purchase FLOAT, 
	target_iv FLOAT, 
	iv_note TEXT, 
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
INSERT INTO "schema_version" VALUES(5,'backtesting','2026-09-12T00:00:00.000000Z');
INSERT INTO "schema_version" VALUES(6,'paper-position-ivs','2026-09-12T00:00:00.000000Z');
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
INSERT INTO "series_meta" VALUES('yfinance','prices_adj_close','AAPL','{"currency":"USD"}','2026-10-15T02:20:19.839911Z');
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
