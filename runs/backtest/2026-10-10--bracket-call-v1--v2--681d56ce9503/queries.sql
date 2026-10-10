-- Open the database read-only: sqlite3 -readonly <database>
.parameter init
.parameter set :run_id '681d56ce9503'
.parameter set :trial_number 0
SELECT id, status, data_fingerprint, summary FROM backtest_run WHERE id=:run_id;
SELECT number, split, state, params AS params_json, metrics FROM backtest_trial WHERE run_id=:run_id ORDER BY split, number;
SELECT t.* FROM backtest_trade AS t JOIN backtest_trial AS p ON p.id=t.trial_id WHERE p.run_id=:run_id AND p.number=:trial_number ORDER BY t.event_id, t.leg;
