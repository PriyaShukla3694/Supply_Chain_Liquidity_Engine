---
title: Early Payment Discount Policy
doc_type: policy
version: "1.1"
source_documents:
  - business_rules.md
  - docs/optimizer.md
effective_date: 2026-12-03
---

# Early Payment Discount Policy

## 1. Allowed Discount Grid and Tier Caps
- **Allowed discount grid:** `0.5%`, `1.0%`, and `1.5%` (tested in `0.5%` grid increments; optimizer range `0.5% - 1.5%`).
- **Maximum allowed discount by buyer tier (Policy Ceiling):**
  - **Tier A:** `1.5%` maximum.
  - **Tier B:** `1.0%` maximum.
  - **Tier C:** `0.5%` maximum under normal conditions; under `URGENT` liquidity conditions, Tier C may be relaxed up to `1.0%` maximum.
- Rates above the buyer's tier cap are infeasible and are never evaluated.
- *Common topics:* maximum discount rate, buyer tier ceiling (A/B/C), price reduction percentage, early-pay discount cap.

## 2. Invoice Eligibility Criteria
An invoice is eligible for a discount offer only if **all** of the following hold:
1. Invoice is open/unpaid (`payment_status = unpaid`, not already paid or offered/pending).
2. Invoice is not overdue (`overdue_days == 0`).
3. `days_until_due >= 10` days remaining to due date.
4. Invoice is not disputed (`is_disputed = False` / not on hold).
5. `invoice_amount >= ₹50,000`.
6. Buyer tier allows discounts: Tier A and Tier B are eligible; Tier C is excluded unless liquidity status is `URGENT`.
7. **On-time filter:** Never offer a discount if predicted `on_time_probability >= 90%` (`0.90`) AND no urgent liquidity gap exists (`URGENT`).
- *Common topics:* invoice qualification, minimum bill size, minimum remaining days to due date, disputed/overdue exclusions.

## 3. Weekly Discount Budget Constraint
Total discount cost across all offers in a batch must not exceed `weekly_budget`:
```
weekly_budget = clamp(
    0.015 × total eligible invoice value,
    minimum ₹30,000,
    maximum ₹1,00,000
)
```
Existing active weekly allocations (`recommended`, `offered`, `accepted`) are subtracted from `weekly_budget`, and remaining budget is filled greedily by `EBV / discount_amount` descending.
- *Common topics:* weekly discount budget formula, spending cap scaling, eligible invoice pool.

## 4. Per-Buyer Offer Frequency and Cooldown
This section governs **offer pacing and frequency** for already-eligible buyers (it does not govern buyer risk tiering or liquidity urgency):
- **Maximum one offer per buyer per run** (keeping the highest EBV invoice for that buyer).
- **14-day cooldown:** A buyer must have **at least 14 days since the previous non-rejected offer** before receiving another offer.
- **Rejected offers excluded:** Rejected offers do not trigger the 14-day cooldown and do not count toward weekly budget allocation.
- *Common topics:* offer cooldown period, repeat offer spacing, frequency cap per customer, rejected offer handling.
