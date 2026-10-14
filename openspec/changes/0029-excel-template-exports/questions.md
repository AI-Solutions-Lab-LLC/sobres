# Owner decisions (2026-10-08)

| # | Topic | Decision |
|---|---|---|
| X1 | Templates | Two workbooks supplied: `YYYY-MM-DD - Options Scanner.xlsx` and `YYYY-MM-DD - Position Tracker.xlsx`. They are kept unchanged in [templates/](templates/) (SHA-256 below). Spacing, coloring, shading and borders are to be reproduced in the exports. |
| X2 | Email | Out of scope for now. The owner runs the commands and attaches the files manually. |
| X3 | File names | `YYYY-MM-DD` is a placeholder for the run date: `2026-10-08 - Options Scanner.xlsx`. |
| X4 | CSV | The Options Scanner workbook replaces the dated CSV that `options scan-report --out` writes. `--format csv` on stdout stays. |
| X5 | Position Tracker rows | Open paper positions recorded with `options position record`. Purchase Price is the recorded entry. IV at Purchase and Target IV are saved when the position is recorded. Current Price and Current IV are from the latest close. |
| X6 | Template fix | IV is displayed as a percentage in both workbooks. The other observed quirks stay exactly as designed: the one-decimal format on Position Tracker row 2, the Aptos Narrow 11 `Exclude Reason` header, and formatting that stops at row 50 (Scanner) or row 49 (Tracker). |

Template checksums (SHA-256) as supplied:

- `YYYY-MM-DD - Options Scanner.xlsx`: `a7514412972bf6ceafa736b60f5de2b7916723d97ed5ae0669254e4ab3e717a9`
- `YYYY-MM-DD - Position Tracker.xlsx`: `9970424ad4b4abf0fe63682e2168ebf4e54bac67d5995dc3f8416025d2551df2`

## Taken in this change, open to the owner's veto

- **Rows past the template's formatting.** Under X6 the template is left as designed. The
  writer still gives a data row beyond row 50 (Scanner) or row 49 (Tracker) the style of the
  template's first data row. Otherwise row 51 would show IVs as `0.4511` in an unshaded cell
  when a report has more than 48 names, which the 2026-10-07 all-symbols run (96 rows) would.
  Pre-formatted rows that receive no data stay as the template has them.
- **Market Cap** is written in dollars. The template's `#,###.0,, "M"` format displays it in
  millions, as its header `Market Cap (in M's)` says.
- **Dates are Excel dates**, not text, so the template's date format applies and they sort.
- **Blank fields are empty cells**, not empty strings, so Excel's blank checks work.
