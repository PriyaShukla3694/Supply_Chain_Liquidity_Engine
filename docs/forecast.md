# 30-Day Cash Flow Forecast (`app/services/forecast_service.py`)

## Method

`generate_cash_forecast(db, company_id, as_of=None)` projects daily cash inflows, outflows, net cash flow, and cumulative balance over a 30-day horizon `[as_of + 1d .. as_of + 30d]` in `Decimal` INR:

1. **As-Of Date**: Uses `as_of` if supplied, otherwise `get_business_as_of_date(db)` (never `date.today()`).
2. **Open Invoices as of `d`**: `invoice_date <= d AND (settled_date IS NULL OR settled_date > d)`.
3. **Inflows (Empirical Survival-Conditioned Timing + Pipeline)**:
   - From settled invoices (`settled_date <= as_of`), we estimate two empirical offset PMFs of `(settled_date - due_date).days` (`on_time_pmf` for `is_late=False`, `late_pmf` for `is_late=True`) and `issue_to_settle_pmf` of `(settled_date - invoice_date).days`.
   - For each open invoice, `P(late)` is predicted by `payment_risk_v1` (`model_used = True`, fallback to historical late rate if unavailable). We mix the two offset PMFs as `(1 - P(late)) * on_time_pmf + P(late) * late_pmf`, condition on survival (`due_date + offset > as_of`), and renormalize over surviving dates in `[as_of + 1d .. as_of + 30d]`.
   - **Pipeline (`pipeline (not yet issued)`, controlled by `forecast.include_pipeline`)**: Since 24.9% of next-30d inflows come from invoices issued after `as_of`, trailing 90-day mean daily invoice issuance (`<= as_of`) is convolved with `issue_to_settle_pmf` over days `1..30` and reported in `series[].pipeline_inflow`.
4. **Outflows (Empirical Calendar Profile)**: When at least 12 months (`>= 365` rows) of `cash_flows <= as_of` exist, expected outflow on future date `d` is `trailing_30d_mean_outflow * dom_factor(d) * weekday_factor(d) / joint_norm`, capturing both the semi-monthly cycle (`1–7`, `8–14`, `15–21`, `22–end`) and the Friday payout spike (`~3.47x` overall mean). If `< 365` rows exist, it falls back to the flat trailing 30-day mean with a warning in `assumptions`.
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

## Persistence (`save_forecast` & `forecasts` table)

- **Horizon rows:** `save_forecast(db, company_id, result)` idempotently upserts two rows per `(company_id, forecast_date)`: `horizon_days = 7` and `horizon_days = 30`, storing summed `expected_inflow`, `expected_outflow`, `net_liquidity`, the company-level `status` on both rows, and `detail` (JSONB/JSON containing `daily_series`, `assumptions`, `model_used`, `avg_late_days`).
- **`liquidity_gap`:** Defined as `max(0, min_cash_buffer - min_closing_balance_in_horizon)`, where `min_closing_balance_in_horizon` is the minimum projected `cumulative_balance` across the horizon days (`1..7` or `1..30`).
- **`confidence_score`:** Intentionally left `NULL` (not fabricated) because empirical forecast error bands are not yet calibrated out-of-sample.
