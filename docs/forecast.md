# 30-Day Cash Flow Forecast (`app/services/forecast_service.py`)

## Method

`generate_cash_forecast(db, company_id, as_of=None)` projects daily cash inflows, outflows, net cash flow, and cumulative balance over a 30-day horizon `[as_of + 1d .. as_of + 30d]` in `Decimal` INR:

1. **As-Of Date**: Uses `as_of` if supplied, otherwise `get_business_as_of_date(db)` (never `date.today()`).
2. **Open Invoices as of `d`**: `invoice_date <= d AND (settled_date IS NULL OR settled_date > d)`.
3. **Inflows**:
   - `avg_late_days` and `hist_late_rate` are computed from settled invoices (`settled_date <= as_of`) for the company.
   - For each open invoice, `P(late)` is predicted by `payment_risk_v1` (`model_used = True`). If the model is unavailable, `P(late)` falls back to `hist_late_rate` (`model_used = False`).
   - Non-overdue invoices (`due_date >= as_of`) contribute `amount * (1 - P(late))` on `due_date` (or `as_of + 1d` if due on `as_of`) and `amount * P(late)` on `due_date + avg_late_days`.
   - Overdue open invoices (`due_date < as_of`) are placed at `max(as_of + 1d, due_date + avg_late_days)` (using remaining expected delay rather than pushing a full `avg_late_days` past `as_of`).
   - **Scale reconciliation note:** In the seed data, `sum(settled_invoices) / sum(cash_flows.inflow_actual) = 1.0000` (100% of `cash_flows.inflow_actual` is invoice receipts), so the 7-day negative bias came from shifting overdue collections out past Day 7, not from missing non-invoice cash.
4. **Outflows**: Projected daily as the trailing 30-day average of `cash_flows.outflow_actual` (`<= as_of`), because `cash_flows` contains historical actuals only (`2012-01-01` to `2015-04-15`) and no future-dated scheduled outflows.
5. **Opening Balance & Buffer**: Taken from the latest `cash_flows.closing_balance` (`<= as_of`). If none exists, defaults to `DEFAULT_BUSINESS_RULES["forecast"]["opening_balance"]` (`0.00`). Informational `buffer_gap = opening_balance - min_cash_buffer` is reported without altering status.
6. **Status Rule (`business_rules.md` Section 7)**:
   - `net_7d < 0` → `URGENT`
   - else `net_30d < 0` → `WATCH`
   - else `HEALTHY`

## Assumptions & Limitations

- **Constant Daily Outflow**: Outflows are approximated by a flat 30-day trailing mean (`outflow_actual`), smoothing lumpiness from weekly/monthly supplier payouts.
- **Overdue Collection Timing**: Overdue invoices are assumed to collect around `as_of + avg_late_days` rather than immediately on day 1.
- **In-Sample Back-Test**: `payment_risk_v1` was trained on the 2012–2015 dataset, so historical back-test metrics on 2013–2015 dates are in-sample.
- **Opening Balance Fallback**: `forecast.opening_balance = 0.0` is an assumption used only when `cash_flows` has no rows `<= as_of`.
