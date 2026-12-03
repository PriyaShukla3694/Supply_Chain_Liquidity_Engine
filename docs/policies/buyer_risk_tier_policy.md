---
title: Buyer Risk Tier Policy
doc_type: policy
version: "1.1"
source_documents:
  - business_rules.md
effective_date: 2026-12-03
---

# Buyer Risk Tier Policy

## 1. Overall Buyer Score Formula
Buyers are scored on a `0–100` scale using three higher-is-better sub-scores:
- **Payment Reliability:** `50 × (1 − late_rate) + 25 × (1 − min(avg_days_late / 15, 1)) + 25 × (1 − late_rate_of_last_5_settled)`
- **Financial Exposure:** `100 × (1 − min(open_exposure / credit_limit, 1))`
- **Liquidity Health:** `100 × (1 − min(overdue_open_exposure / open_exposure, 1))` (if `open_exposure = 0`, `Liquidity = 100`)
- **Overall Buyer Score:** `0.80 × Reliability + 0.10 × Financial + 0.10 × Liquidity` (80/10/10 weighting).
- *Common topics:* buyer score weights, payment reliability vs credit exposure, customer rating formula.

## 2. Buyer Risk Tier Buckets
Overall buyer score maps to one of three tiers, which drive the maximum allowed discount:
- **Tier A (`score >= 80`):** Reliable payer, low delay history (max discount `1.5%`).
- **Tier B (`50 <= score < 80`):** Moderate delay history or exposure (max discount `1.0%`).
- **Tier C (`score < 50`):** Frequent late payment or high outstanding balance (max discount `0.5%`, or up to `1.0%` when liquidity is `URGENT`).
- *Common topics:* tier thresholds, A/B/C score cutoffs, customer risk rating.

## 3. Cold Start Rule
For buyers with **fewer than 5 resolved invoices** (new customers with limited payment history):
- Assigned provisional **Tier B**.
- **Never Tier A**.
- `tier_basis` is set to `cold_start`.
- *Common topics:* new buyer onboarding, cold-start tiering, insufficient invoice history.
