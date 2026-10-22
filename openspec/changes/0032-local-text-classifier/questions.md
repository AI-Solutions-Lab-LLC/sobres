# Open owner questions

Until a question is answered, the change uses the default in the last column. An answer that
differs changes the named scenario first.

| # | Question | Why it matters | Default until answered |
|---|---|---|---|
| Q1 | Who hand-labels the 400 risk factors and 400 8-K sections, and is LLM-assisted pre-labelling (owner confirms each) acceptable? | The study's held-out accuracy is only as good as the labels. Pre-labelling is faster but anchors the labeller. | Owners label blind; the LLM labels the same set separately for the kappa comparison (SF19). |
| Q2 | Should `deal_pending` or `earnings_date_changed` ever remove a name from the buy list? | It changes what the strategy trades, and so the backtest. | Advisory only (EV3). Revisit after the EV4 view. |
| Q3 | CPU only, or is there a GPU (or Apple MPS) on the machine that runs the daily scan? | It decides whether the default checkpoint is `typed-decisions` (421M) or the smaller `multilingual` (322M) for speed. | `typed-decisions`, `device=auto`. |
| Q4 | The event-screen window: 10 sessions before the scan, or since the last 10-Q? | A longer window catches older deal announcements, but at more texts per run. | 10 sessions (EV1). |
| Q5 | Is the ~800 MB per-checkpoint download acceptable on first use, or should `sobres doctor --fix` fetch it explicitly? | First use of the screen would otherwise pause on a download. | First use downloads after one WARNING; `SOBRES_TEXT_CLASSIFIER_OFFLINE` refuses. |
