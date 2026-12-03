---
title: Approval and Audit Policy
doc_type: policy
version: "1.2"
source_documents:
  - business_rules.md
  - app/api/settings.py
effective_date: 2026-12-03
---

# Approval and Audit Policy

## 1. Human Approval Thresholds
Human approval is required whenever **either** threshold is exceeded:
- `discount_amount > ₹1,000`
- `invoice_amount > ₹1,00,000`
Offers within both thresholds (`discount_amount <= ₹1,000` and `invoice_amount <= ₹1,00,000`) are auto-eligible and transition directly to `offered` upon creation.

## 2. Authorization and Strict AI Boundaries
- **Who can approve or reject:** Only authorized `admin` and `finance_manager` roles may create, approve, or reject discount offers (`analyst` receives `403 Forbidden`).
- **Strict AI boundary:** The AI/LLM cannot change `discount_offers.status` directly. Only an authorized human action via the approved API endpoints can advance status from `recommended` to `offered` or `rejected`.

## 3. Audit Trail Requirements
Every governance action is recorded atomically in `audit_logs` with `user_id`, `timestamp`, `action`, `entity_type`, `entity_id`, and `payload` (old/new status or values and reason where applicable). The six audited actions are:
- `DISCOUNT_OFFER_CREATED` (creation of a discount offer with `recommendation_payload`)
- `DISCOUNT_OFFER_APPROVED` (human approval of a `recommended` offer)
- `DISCOUNT_OFFER_REJECTED` (human rejection of a `recommended` offer or recommendation, with reason)
- `FORECAST_URGENCY_OVERRIDE` (manual urgency override set or cleared, with reason)
- `SETTINGS_RULE_CHANGED` (admin update of an editable assumption parameter, with old/new value and reason)
- `USER_ROLE_CHANGED` (admin change of a user's role, with old/new role and reason)

## 4. Configuration and Role Changes
- **Admin-only assumption edits:** Only `admin` (`require_roles("admin")`) may edit the three assumption parameters via `PUT /settings/business-rules/{key}` with a required non-blank `reason`:
  - `optimizer.delay_cost_factor`: numeric, `0 < x <= 0.20` (default `0.03`)
  - `optimizer.p_accept_scale`: numeric, `0 < x <= 0.05` (default `0.01`)
  - `forecast.include_pipeline`: boolean `true` or `false` (default `true`)
- **Locked rules cannot be edited:** The five locked policy rules from `business_rules.md` (`tier_max_discounts`, `discount_eligibility`, `human_approval_thresholds`, `weekly_budget_formula`, `buyer_offer_cooldown_days`) return `403 Forbidden` if an edit is attempted.
- **Role changes:** Only `admin` may change a user's role (`admin`, `finance_manager`, or `analyst`) via `PUT /settings/users/{id}/role` with a required non-blank `reason`. An `admin` cannot change their own role (`400 Bad Request`).
- **Audited actions:** Every rule edit writes `SETTINGS_RULE_CHANGED` and every role change writes `USER_ROLE_CHANGED` in the same database transaction (alongside `DISCOUNT_OFFER_CREATED`, `DISCOUNT_OFFER_APPROVED`, `DISCOUNT_OFFER_REJECTED`, and `FORECAST_URGENCY_OVERRIDE`).
- *Common topics:* admin settings permissions, assumption parameter ranges, self-role-change restriction.
