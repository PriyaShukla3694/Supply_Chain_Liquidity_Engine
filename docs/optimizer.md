# Dynamic Discounting Optimizer (`discount_optimizer.py`)

## Objective Formula

For each eligible invoice and each grid rate $r \in \{0.5\%, 1.0\%, 1.5\%\}$ with $r \le \text{tier\_cap}$:

$$\text{LiquidityBenefit} = \text{invoice\_amount} \times P(\text{late}) \times \text{delay\_cost\_factor}$$

$$\text{DiscountCost} = \text{invoice\_amount} \times r$$

$$p_{\text{accept}}(r) = \min\!\left(0.95,\; \text{discount\_responsiveness} \times \frac{r}{\text{p\_accept\_scale}}\right)$$

$$\text{EBV}(r) = p_{\text{accept}}(r) \times \left(\text{LiquidityBenefit} - \text{DiscountCost}\right)$$

Rates above the buyer's tier cap are infeasible ($\text{Penalty} = \infty$) and never evaluated. Invoices whose best $\text{EBV} \le 0$ are skipped.

## Parameters & Defaults (`app/core/business_rules.py`)

Stored under `DEFAULT_BUSINESS_RULES["optimizer"]` (overridable at runtime via the `business_rules` table):

| Parameter | Default | Description |
|---|---|---|
| `delay_cost_factor` | `0.03` | Cost of late cash (financing + collection effort) as a fraction of invoice value |
| `p_accept_scale` | `0.01` | Reference discount rate (`1.0%`) scaling `discount_responsiveness` |

Locked policy parameters from `business_rules.md`:
- **Tier caps**: Tier A `1.5%`, Tier B `1.0%`, Tier C `0.5%` (relaxed to `1.0%` when `URGENT`).
- **On-time filter**: Skip if `on_time_probability >= 0.90` unless company liquidity status is `URGENT`.
- **Per-buyer limit**: Max 1 offer per buyer per run (keeping highest EBV) and 14-day cooldown after non-rejected offers.
- **Weekly budget**: `clamp(0.015 * eligible_invoice_value, 30,000, 100,000)` minus existing active weekly allocations, filled greedily by `EBV / discount_amount` descending.

## Assumptions & Limitations

1. **`delay_cost_factor` (`0.03`)**: Assumed aggregate cost of delayed collection (working-capital financing + follow-up cost) as a fraction of invoice amount; not directly observed in the dataset and tunable in `business_rules`.
2. **`p_accept` curve**: Linear in `r / p_accept_scale` capped at `0.95`, using `buyers.discount_responsiveness`. Real acceptance elasticity by rate is not empirically calibrated due to Net-30-only historical data.
3. **Fallback mode**: When `payment_risk_v1` is unavailable, the optimizer falls back to rule-based tier-cap rates (`model_used = false`) while preserving eligibility, cooldown, 1-per-buyer, and weekly budget constraints.
4. **Urgency fallback**: When no `Forecast` row exists on or before `business_date`, liquidity is treated as `HEALTHY` with `urgency_source = "none"`.

## Sensitivity

Sensitivity on the seed dataset as-of `2015-04-15` (`scripts/optimizer_sensitivity.py`):

| `delay_cost_factor` | Recommendations | Total Discount (₹) | Total Expected EBV (₹) | Rates (`0.5%` / `1.0%` / `1.5%`) | Tiers (`A` / `B` / `C`) |
|---|---|---|---|---|---|
| `0.01` | `3` | `1,219.40` | `76.54` | `3 / 0 / 0` | `1 / 2 / 0` |
| `0.03` (default) | `8` | `4,027.20` | `1,440.82` | `5 / 3 / 0` | `2 / 6 / 0` |
| `0.05` | `12` | `6,448.35` | `3,988.94` | `7 / 4 / 1` | `4 / 8 / 0` |

Raising `delay_cost_factor` increases the estimated liquidity benefit of accelerating late invoices, which turns more buyers EBV-positive (3 → 8 → 12 offers) and shifts optimal rates upward from 0.5% toward 1.0% and 1.5%.
At the default `0.03`, 8 offers are recommended with total discount cost ₹4,027.20 and expected net value ₹1,440.82, well within the weekly budget cap.
Tier C remains at 0 offers across all three settings because company liquidity is non-urgent on `2015-04-15`.

## Urgency Resolution Order (`_resolve_company_urgency`)

1. **Manual override (`urgency_source = "override"`)**: `business_rules["forecast.urgency_override"]` if set to `"URGENT"`, `"WATCH"`, or `"HEALTHY"` (admin-only `PUT /forecast/override`).
2. **Latest persisted forecast (`urgency_source = "persisted"`)**: latest `Forecast` row for `company_id` with `forecast_date <= business_date`.
3. **Computed in-memory (`urgency_source = "computed"`)**: calls `generate_cash_forecast(db, company_id, as_of=business_date)` without persisting (never fails the optimizer).
4. **Safe fallback (`urgency_source = "none"`)**: treats liquidity as `HEALTHY` (`is_urgent = False`) if no forecast can be computed.

Only `status == "URGENT"` (`net_7d < 0` in the locked rule) activates urgent mode (relaxes Tier C cap to `1.0%` and bypasses the `on_time_probability >= 0.90` filter). `WATCH` never changes optimizer behavior.
