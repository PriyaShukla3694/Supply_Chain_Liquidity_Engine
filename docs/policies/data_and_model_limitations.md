---
title: Data and Model Limitations Policy
doc_type: policy
version: "1.1"
source_documents:
  - business_rules.md
  - docs/ml_report.md
  - docs/optimizer.md
  - docs/forecast.md
effective_date: 2026-12-03
---

# Data and Model Limitations Policy

## 1. Dataset Scope and Net-30 Limitation
- **Net-30 terms only:** The dataset exclusively contains Net-30 invoice agreements (`due_date = invoice_date + 30 days`). Invoices under other terms (e.g., Net-15, Net-60) must not be scored with `payment_risk_v1` without recalibration.
- **Hybrid real + synthetic data:** Invoice structures are augmented with synthetic buyer profiles and payment timelines. Historical dataset late rate is approximately `34%` (`34.7%` train, `32.8%` validation, `32.4%` test).
- **Simulated offer history excluded:** Existing simulated offer history (`data_origin = SIMULATED_DEMONSTRATION_OFFER_HISTORY`, `ml_use_allowed = 0`) is demonstration history only and must not be used for ML training or tuning.
- *Common topics:* Net-30 payment terms scope, synthetic data, non-Net-30 invoice limitation.

## 2. Preliminary Payment Model Metrics and Caveats
- **Model:** `payment_risk_v1` (XGBoost with Sigmoid/Platt calibration, default threshold `0.25`, conservative recall threshold `0.24`).
- **Test split metrics (457 rows, preliminary):** Test ROC-AUC `0.8627`, Test Brier `0.1347`, Test Recall `0.7703` (`77.0%`), Test F1 `0.6888`.
- **In-sample and sample-size caveats:** All buyers in the 457-row test split also appear in training, and 95% confidence intervals overlap across Logistic Regression, Random Forest, and XGBoost (statistically tied). Forecast back-test metrics on 2013–2015 are in-sample because `payment_risk_v1` was trained on 2012–2015 data.
- **Anti-leakage compliance:** Post-issuance fields (`payment_date`, `settled_date`, `disputed`, `buyer_hist_dispute_rate`) are strictly excluded from ML features.

## 3. Tunable Assumptions (`delay_cost_factor` and `p_accept`)
- **`delay_cost_factor` (default `0.03`):** Assumed aggregate cost of delayed collection (financing + collection effort) as a fraction of invoice amount; not directly observed in the dataset. Editable by `admin` in `(0, 0.20]`.
- **`p_accept` curve (`p_accept_scale` default `0.01`):** Modeled as `min(0.95, discount_responsiveness * (r / p_accept_scale))`. Real acceptance elasticity by discount rate is not empirically calibrated due to Net-30-only historical data.
- **`forecast.include_pipeline` (default `True`):** Controls whether trailing 90-day pipeline issuance inflows are included in the 30-day forecast.
