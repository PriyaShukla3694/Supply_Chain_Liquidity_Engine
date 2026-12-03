---
title: Liquidity Urgency Policy
doc_type: policy
version: "1.1"
source_documents:
  - business_rules.md
  - docs/optimizer.md
  - docs/forecast.md
effective_date: 2026-12-03
---

# Liquidity Urgency Policy

## 1. 7-Day and 30-Day Liquidity Status Rule
Company liquidity status is determined strictly from forecasted net liquidity (`expected_inflow − expected_outflow`):
- **`URGENT`:** If forecasted 7-day net liquidity (`net_7d`) is **negative** (`net_7d < 0`).
- **`WATCH`:** If forecasted 30-day net liquidity (`net_30d`) is **negative** (`net_30d < 0`) while 7-day net liquidity is non-negative.
- **`HEALTHY`:** Otherwise.
- Only `URGENT` activates urgent optimizer mode (relaxes Tier C cap to `1.0%` and bypasses the `on_time_probability >= 0.90` filter). `WATCH` never changes optimizer behavior.
- *Common topics:* 7-day vs 30-day cash shortfall, URGENT vs WATCH vs HEALTHY triggers.

## 2. Urgency Resolution Order and Manual Override Governance
The optimizer resolves company urgency in the following order:
1. **Manual override (`urgency_source = "override"`):** `business_rules["forecast.urgency_override"]` if set to `"URGENT"`, `"WATCH"`, or `"HEALTHY"` via `PUT /forecast/override` (admin-only, requires a reason, and writes an `AuditLog` row).
2. **Latest persisted forecast (`urgency_source = "persisted"`):** Latest `Forecast` row for the company with `forecast_date <= business_date`.
3. **Computed in-memory (`urgency_source = "computed"`):** Runs `generate_cash_forecast` in memory without persisting.
4. **Safe fallback (`urgency_source = "none"`):** Treats liquidity as `HEALTHY` (`is_urgent = False`).
- *Common topics:* manual urgency override, forecast vs effective status, urgency precedence.

## 3. Forecast Accuracy Disclosure and Persistence
- **Accuracy caveat:** The payment-timing model was validated in-sample on the 2013–2015 back-test; 7-day status beat naive baselines (`62.6%` vs `~50%`), while **30-day projections and `WATCH` status are indicative only**.
- **Buffer & confidence:** `liquidity_gap = max(0, min_cash_buffer - min_closing_balance_in_horizon)` is informational and does not alter status. `confidence_score` is intentionally left `NULL` because empirical error bands are not calibrated out-of-sample.
- *Common topics:* forecast reliability, 30-day projection caveats, null confidence score.
