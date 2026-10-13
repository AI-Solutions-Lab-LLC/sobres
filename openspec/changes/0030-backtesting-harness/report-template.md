# {{strategy_title}} v{{strategy_version}} — Backtest {{window_start}} to {{window_end}}

**{{verdict}}** · {{baseline_or_search}} · Run `{{run_id}}` · Report `{{revision}}`

> Research only. Historical or hypothetical results do not establish future profitability.
> {{data_mode_and_bias_statement}}

Template version: 1. All `{{placeholders}}` must be rendered; unavailable values display
`Unavailable — reason`, never a blank, zero substitute, NaN or fabricated result. This file
is a template, not a real backtest. Sections 1–13 have fixed order. The SQLite run is the
source of truth; this Markdown report and its linked appendices are saved copies.

## 1. Experiment and provenance

| Field | Value |
|---|---|
| Strategy / immutable version / TOML hash | {{strategy_identity}} |
| Experiment / manifest / data snapshot hash | {{experiment_identity}} |
| Code SHA / sobres / Python / numpy / scipy / Optuna | {{versions}} |
| Template / report revision / generated UTC | {{report_metadata}} |
| Evaluation / warm-up windows | {{windows}} |
| Selection / locked holdout quarters | {{split_quarters}} |
| Target population / historical frame source | {{population}} |
| Data mode / survivorship / availability limitations | {{data_mode}} |
| Sampling design / events per quarter / sample seed | {{sampling_config}} |
| Search / total attempts / unique evaluations / optimizer seed | {{search_config}} |
| Objective / constraints / fixed fees and fills | {{objective_config}} |
| Quote freshness / execution assumptions | {{execution_config}} |
| Initial cash / sleeve / name cap / allocation | {{portfolio_config}} |
| Budget estimated / actual calls / cache hits / CPU | {{costs}} |
| Monitor / endpoint / cap / look schedule / shared alpha | {{monitor_config}} |
| Analytical hash / Markdown hash record | {{hashes}} |
| SQLite lookup | `sobres db info` — {{safe_database_hint}} |

The Markdown hash is in the artifact record/index, not recursively embedded in its own bytes.
All currency figures name the currency; all returns state decimal or percent consistently.

## 2. Answer and evidence limits

{{plain_language_answer_to_did_it_make_money}}

- Baseline net event mean: {{baseline_mean_with_n}}; sampled-portfolio net dollars: {{baseline_pnl}}.
- Chosen candidate versus baseline: {{paired_comparison_and_sample_sizes}}.
- Held-out result: {{not_opened_or_descriptive_result}}.
- Conditions preventing stronger evidence: {{each_failed_or_unavailable_condition}}.
- What this sample represents: {{population_scope}}.
- What it cannot establish: {{representativeness_and_inference_limits}}.

A two-quarter test is exploratory even if thousands of events or bootstrap draws are used.
No current-mode report labels a biased historical cohort as representative of the whole market.

Monitor outcome: {{complete_or_stopped_state_and_reason}}. Last completed look/quarter:
{{last_look}}. Remaining quarters/candidates: {{remaining}}. Estimated avoided requests:
{{avoided_requests_estimate}}. An early stop still produces this report and all collected
records; stopped/partial candidate scores cannot compete with complete trials.

## 3. Sample, representation and missingness

| Quarter × sector × cap band | Frame N | Drawn n | Inclusion probability / weight | Eligible | Filled | Resolved | Missing/breached | Weighted coverage |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| {{stratum}} | {{N}} | {{n}} | {{pi_and_weight}} | {{eligible}} | {{filled}} | {{resolved}} | {{missing}} | {{coverage}} |

{{frame_vs_sample_vs_resolved_marginal_comparison}}

Unique issuers: {{issuers}}. Raw event n: {{raw_n}}. Leg rows: {{legs}}. Complete quarters:
{{G}}. Weight-effective n: {{n_weight}}. Dependence-adjusted planning n: {{n_eff}}.
Purged events: {{purged_count}}. Partial quarters: {{partial_quarters}}.

| Exclusion or failure reason | Selection count / weight | Holdout count / weight |
|---|---|---|
| {{reason}} | {{selection_count_weight}} | {{not_opened_or_count_weight}} |

{{coverage_imbalance_flags_and_no_replacement_statement}}

[Full sampling frame, selected IDs, weights and exclusions](sample.md).
Holdout outcome-derived coverage remains `Not opened` until the lock is consumed.

## 4. As-is baseline

| Parameter | Value | Searchable or fixed |
|---|---|---|
| {{parameter_name}} | {{parameter_value}} | {{role}} |

| Metric / unit | Unweighted event sample | Design-weighted resolved-domain estimate | 95% interval / method | n events / legs / quarters |
|---|---|---|---|---|
| Mean return on debit, % | {{mean}} | {{weighted_mean}} | {{mean_ci}} | {{n}} |
| Sample sd, percentage points | {{sd}} | {{weighted_sd}} | {{sd_method}} | {{n}} |
| p5 / p25 / p50 / p75 / p95, % | {{quantiles}} | {{weighted_quantiles}} | {{quantile_ci}} | {{n}} |
| Win rate, % | {{win_rate}} | {{weighted_win_rate}} | {{iid_wilson_and_cluster_ci}} | {{n}} |
| One-sided mean p-value | {{p_value}} | {{weighted_p_value}} | {{dependence_caveat}} | {{n}} |
| Expected net USD / contract / event / $1,000 debit | {{expected_pnl}} | {{weighted_pnl}} | {{pnl_ci}} | {{n}} |
| Expected shortfall, worst 5% return mass | {{cvar}} | {{weighted_cvar}} | {{cvar_method}} | {{n}} |
| Profit factor / worst event | {{profit_factor}} | {{weighted_profit_factor}} | {{reason_if_unbounded}} | {{n}} |

Unweighted quantiles use type 7; weighted quantiles use inverse weighted empirical CDF.
Resolved-domain estimates are conditional on observed executions. {{missing_outcome_bias}}

| Sampled paper portfolio metric | Value / currency / denominator | Observation count |
|---|---|---|
| Net P&L / return / ending equity / idle cash | {{portfolio_totals}} | {{sessions}} |
| Daily annualized excess Sharpe / Sortino | {{daily_risk}} | {{sessions}} |
| Maximum daily equity drawdown / dates | {{drawdown}} | {{sessions}} |
| Full-debit-loss bound including unresolved positions | {{loss_bound}} | {{unresolved_n}} |
| Hypothetical four-quarter compounded p5/p25/p50/p75/p95 | {{annual_scenarios}} | {{blocks}} |

Survey weights do not scale portfolio cash or create extra executable contracts.

## 5. How much evidence is enough?

Pilot sigma: {{sigma}}. Raw/planning ICC: {{icc}}. Effective cluster size: {{m_star}}.
Assumptions and estimation sample: {{pilot_selection_only}}.

| Detectable edge | Alpha / power | Required events | Required quarters at assumed rate | Selection achieved | Holdout achieved | MDE |
|---|---|---:|---:|---|---|---|
| 2% | .05 / .80 | {{n_02}} | {{G_02}} | {{selection}} | {{not_opened_or_holdout}} | {{mde}} |
| 5% | .05 / .80 | {{n_05}} | {{G_05}} | {{selection}} | {{not_opened_or_holdout}} | {{mde}} |
| 10% | .05 / .80 | {{n_10}} | {{G_10}} | {{selection}} | {{not_opened_or_holdout}} | {{mde}} |

{{rho_0_005_01_02_sensitivity_table}}

{{underpowered_or_unavailable_reasons}}. Counts never combine selection with holdout to
claim independent-test power. Thousands of parameter trials do not increase event n.

## 6. Search and economic comparison

| Rank / trial | All parameter values | State / reason | Score | Events / quarters | Sampled portfolio net USD | Difference versus baseline |
|---|---|---|---:|---|---:|---:|
| {{trial}} | {{params}} | {{state}} | {{objective}} | {{n}} | {{pnl}} | {{difference}} |

{{top_ten_or_baseline_only}}

[Every attempt, including failures, duplicates and all parameters](trials.md).
{{random_vs_tpe_benchmark_or_not_run}}. Search budgets include trial 0. Other fill models
and dividend sensitivity never influence the winner. {{cost_sensitivity_table}}

## 7. Overfitting and dependence diagnostics

| Diagnostic | Value / status | Reference sample | Caveat |
|---|---|---|---|
| Reality check against cash | {{rc}} | {{aligned_matrix_n}} | {{fixed_or_adaptive}} |
| Deflated Sharpe | {{dsr}} | {{quarter_and_candidate_n}} | {{dependence_assumptions}} |
| PBO | {{pbo}} | {{valid_partitions}} | {{purge_and_rank_rules}} |
| Quarter block lengths 1 / 2 / 4 | {{block_sensitivity}} | {{G}} | {{few_cluster_limit}} |
| Repeated-issuer sensitivity | {{issuer_sensitivity}} | {{issuer_n}} | {{cross_quarter_dependence}} |

Adaptive-search diagnostics are descriptive, not a calibration of the full search procedure.

| Sequential look / quarter | Capped sleeve return | Success e / running maximum | Futility e / running maximum | Anytime p-bounds / alpha budgets | Action / requests |
|---|---|---|---|---|---|
| {{look}} | {{bounded_endpoint}} | {{success_process}} | {{futility_process}} | {{p_bounds_and_budgets}} | {{continue_or_stop}} |

{{sequential_conditional_hypotheses_and_assumptions_or_unavailable_reason}}

The default alpha .05 is split .025/.025 (e boundaries 40). The capped quarterly sleeve
endpoint is different from the event mean. Capped futility does not prove uncapped losses.
At a data-dependent stop, ordinary fixed-horizon bootstrap intervals/p-values are descriptive;
only the registered sequential bounds support a repeated-look claim. No budget resets on resume.

## 8. Held-out result or not opened

{{holdout_not_opened_or_opened_timestamp_frozen_manifest_and_trial}}

| Measure | Frozen baseline | Frozen selected candidate | Paired difference |
|---|---|---|---|
| {{metric}} | {{baseline}} | {{selected}} | {{paired}} |

Exposure status: {{clean_or_contaminated_with_reason}}. Previous overlapping experiments:
{{exposure_references}}. Default two-quarter results: exploratory confirmation only.

## 9. Stability across the sample

{{by_quarter_leg_sector_cap_tables_with_n_and_missingness}}

Include worst quarter and worst ten events, low-coverage strata, unaffordable candidates and
concentration. Do not show only profitable cells or only the winning seed.

## 10. Black-Scholes forecast calibration

{{same_contract_target_date_mid_vs_frozen_forecast_bias_mae_and_fraction_above_with_n}}

{{excluded_dividend_or_missing_target_cases}}

Early execution P&L is separate from target-date forecast error. The forecast assumes unchanged
spot; this is a calibration exercise, not an executable target-price guarantee.

## 11. Leakage and reproducibility record

| Control | Verified / failed / unavailable / not applicable | Run evidence |
|---|---|---|
| Inputs available at cutoff | {{status}} | {{input_refs}} |
| Entry/exit decision precedes fill | {{status}} | {{ledger_refs}} |
| Historical sampling frame / unchanged sample | {{status}} | {{sample_hash}} |
| Purge / embargo boundaries | {{status}} | {{split_refs}} |
| No holdout outcomes used by optimizer | {{status}} | {{access_refs}} |
| Exposure reservation / crash recovery | {{status}} | {{exposure_refs}} |
| Retained snapshots / analytical replay | {{status}} | {{hash_refs}} |
| Same-run Markdown regeneration | {{status}} | {{artifact_refs}} |

A passing unit-test name is not a substitute for this run's data evidence.

## 12. Data caveats and drill-down

{{provider_entitlement_and_vintage_limits}}
{{survivorship_sampling_nonresponse_missing_quotes_eod_fill_and_retention_limits}}

Artifacts: [sample](sample.md), [trials](trials.md), [trade shards](trades/),
[read-only SQL](queries.sql), [run index](README.md).

CLI inspection (substitute this report's run ID and desired trial):

```bash
sobres backtest runs --format json
sobres backtest trades RUN_ID --trial 0 --format csv
sobres backtest report RUN_ID
sobres db info
sqlite3 -readonly /path/to/sobres.db
```

Inside SQLite, bind identifiers copied from this report (do not interpolate untrusted text):

```sql
.parameter init
.parameter set :run_id 'RUN_ID'
.parameter set :trial_number 0
.headers on
.mode column

SELECT id, strategy_id, status
FROM backtest_run
WHERE id = :run_id;

SELECT id, number, split, state, params_json, n_events, mean_return, objective
FROM backtest_trial
WHERE run_id = :run_id
ORDER BY number, split;

SELECT t.number, t.split, d.event_id, d.contract, d.leg,
       d.entry_date, d.exit_date, d.net_pnl, d.return_on_debit, d.status, d.reason
FROM backtest_trade AS d
JOIN backtest_trial AS t ON t.id = d.trial_id
WHERE t.run_id = :run_id AND t.number = :trial_number
ORDER BY t.split, d.event_id, d.leg, d.id;
```

Dot commands are SQLite-shell setup only; generated `queries.sql` contains only the SELECTs
and parameter comments. Expected run rows: 1. Expected trial/trade rows: {{persisted_counts}}.
Only persisted holdout results can appear here. No new outcomes are fetched by these queries.

## 13. Research disclaimer and next experiment

Research only; not investment advice. {{concise_next_step_based_on_actual_missing_evidence}}

Any changed sample, objective, costs or parameter domain starts a new recorded experiment.
An already-exposed holdout cannot become clean by renaming that experiment.
