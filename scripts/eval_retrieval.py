"""Evaluate RAG retrieval hit@1 and hit@3 on a fixed 20-question policy benchmark."""

import os
import sys
from typing import Any

from sqlalchemy.orm import Session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models.company import Company
from app.models.user import User
from app.services.rag_retrieval import retrieve_chunks

EVAL_QUESTIONS: list[dict[str, str]] = [
    {
        "question": "What is the maximum discount for a Tier B buyer?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "1. Allowed Discount Grid and Tier Caps",
    },
    {
        "question": "What is the minimum invoice amount and minimum days to due date for discount eligibility?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "2. Invoice Eligibility Criteria",
    },
    {
        "question": "How is the weekly discount budget calculated?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "3. Weekly Discount Budget Constraint",
    },
    {
        "question": "How long is the cooldown period between offers for the same buyer?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "4. Per-Buyer Offer Frequency and Cooldown",
    },
    {
        "question": "How many offers can a single buyer receive per optimizer run?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "4. Per-Buyer Offer Frequency and Cooldown",
    },
    {
        "question": "What are the weights for Payment Reliability, Financial Exposure, and Liquidity Health in the overall buyer score?",
        "expected_file": "buyer_risk_tier_policy.md",
        "expected_section": "1. Overall Buyer Score Formula",
    },
    {
        "question": "What score range defines Tier A, Tier B, and Tier C buyers?",
        "expected_file": "buyer_risk_tier_policy.md",
        "expected_section": "2. Buyer Risk Tier Buckets",
    },
    {
        "question": "What happens when a buyer has fewer than 5 resolved invoices?",
        "expected_file": "buyer_risk_tier_policy.md",
        "expected_section": "3. Cold Start Rule",
    },
    {
        "question": "When is company liquidity status marked URGENT versus WATCH?",
        "expected_file": "liquidity_urgency_policy.md",
        "expected_section": "1. 7-Day and 30-Day Liquidity Status Rule",
    },
    {
        "question": "Does WATCH liquidity status change optimizer behavior?",
        "expected_file": "liquidity_urgency_policy.md",
        "expected_section": "1. 7-Day and 30-Day Liquidity Status Rule",
    },
    {
        "question": "What is the urgency resolution order and how is a manual override set?",
        "expected_file": "liquidity_urgency_policy.md",
        "expected_section": "2. Urgency Resolution Order and Manual Override Governance",
    },
    {
        "question": "Is the forecast accurate over 30 days?",
        "expected_file": "liquidity_urgency_policy.md",
        "expected_section": "3. Forecast Accuracy Disclosure and Persistence",
    },
    {
        "question": "Why is confidence_score null on persisted forecast rows?",
        "expected_file": "liquidity_urgency_policy.md",
        "expected_section": "3. Forecast Accuracy Disclosure and Persistence",
    },
    {
        "question": "When does an offer need human approval?",
        "expected_file": "approval_and_audit_policy.md",
        "expected_section": "1. Human Approval Thresholds",
    },
    {
        "question": "Can the AI or an analyst approve or reject discount offers?",
        "expected_file": "approval_and_audit_policy.md",
        "expected_section": "2. Authorization and Strict AI Boundaries",
    },
    {
        "question": "Who can change the delay cost factor?",
        "expected_file": "approval_and_audit_policy.md",
        "expected_section": "4. Configuration and Role Changes",
    },
    {
        "question": "What actions are recorded in the audit_logs table?",
        "expected_file": "approval_and_audit_policy.md",
        "expected_section": "3. Audit Trail Requirements",
    },
    {
        "question": "Can payment_risk_v1 score Net-60 invoices without recalibration?",
        "expected_file": "data_and_model_limitations.md",
        "expected_section": "1. Dataset Scope and Net-30 Limitation",
    },
    {
        "question": "What are the preliminary test ROC-AUC, Brier, and recall metrics for payment_risk_v1?",
        "expected_file": "data_and_model_limitations.md",
        "expected_section": "2. Preliminary Payment Model Metrics and Caveats",
    },
    {
        "question": "What is the default delay_cost_factor and how is p_accept modeled?",
        "expected_file": "data_and_model_limitations.md",
        "expected_section": "3. Tunable Assumptions (`delay_cost_factor` and `p_accept`)",
    },
]

PARAPHRASED_QUESTIONS: list[dict[str, str]] = [
    {
        "question": "How much can we knock off for a B-rated customer?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "1. Allowed Discount Grid and Tier Caps",
    },
    {
        "question": "Does a brand new customer get a discount?",
        "expected_file": "buyer_risk_tier_policy.md",
        "expected_section": "3. Cold Start Rule",
    },
    {
        "question": "Can I trust the 30-day cash prediction?",
        "expected_file": "liquidity_urgency_policy.md",
        "expected_section": "3. Forecast Accuracy Disclosure and Persistence",
    },
    {
        "question": "Who is allowed to tweak the assumptions?",
        "expected_file": "approval_and_audit_policy.md",
        "expected_section": "4. Configuration and Role Changes",
    },
    {
        "question": "If a bill is due in five days, can we still give an early-pay cut?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "2. Invoice Eligibility Criteria",
    },
    {
        "question": "How soon can we pitch another deal to someone we already pitched?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "4. Per-Buyer Offer Frequency and Cooldown",
    },
    {
        "question": "What happens to our weekly spending cap when lots of bills qualify?",
        "expected_file": "early_payment_discount_policy.md",
        "expected_section": "3. Weekly Discount Budget Constraint",
    },
    {
        "question": "Can an admin promote or demote themselves in the system?",
        "expected_file": "approval_and_audit_policy.md",
        "expected_section": "4. Configuration and Role Changes",
    },
    {
        "question": "Can our chatbot push an offer straight to the customer without a person clicking yes?",
        "expected_file": "approval_and_audit_policy.md",
        "expected_section": "2. Authorization and Strict AI Boundaries",
    },
    {
        "question": "What if we are short on cash next month rather than next week?",
        "expected_file": "liquidity_urgency_policy.md",
        "expected_section": "1. 7-Day and 30-Day Liquidity Status Rule",
    },
    {
        "question": "Will our risk model work out of the box on two-month payment terms?",
        "expected_file": "data_and_model_limitations.md",
        "expected_section": "1. Dataset Scope and Net-30 Limitation",
    },
    {
        "question": "How is a customer's overall grade weighted between late history and credit usage?",
        "expected_file": "buyer_risk_tier_policy.md",
        "expected_section": "1. Overall Buyer Score Formula",
    },
]

HELD_OUT_QUESTIONS: list[dict[str, Any]] = [
    {
        "question": "What is the biggest early-pay reduction a customer rated C can get during a cash crunch?",
        "expected": [
            ("early_payment_discount_policy.md", "1. Allowed Discount Grid and Tier Caps"),
            ("liquidity_urgency_policy.md", "1. 7-Day and 30-Day Liquidity Status Rule"),
        ],
    },
    {
        "question": "Do we ever offer a discount on a small invoice of 30,000 rupees?",
        "expected": [("early_payment_discount_policy.md", "2. Invoice Eligibility Criteria")],
    },
    {
        "question": "Can a customer receive two offers in the same week?",
        "expected": [("early_payment_discount_policy.md", "4. Per-Buyer Offer Frequency and Cooldown")],
    },
    {
        "question": "What score makes a customer top grade?",
        "expected": [("buyer_risk_tier_policy.md", "2. Buyer Risk Tier Buckets")],
    },
    {
        "question": "What does the system do when it has little payment history for a customer?",
        "expected": [("buyer_risk_tier_policy.md", "3. Cold Start Rule")],
    },
    {
        "question": "Who has to sign off before a large discount goes out?",
        "expected": [("approval_and_audit_policy.md", "1. Human Approval Thresholds")],
    },
    {
        "question": "Which events leave a trail in the logs?",
        "expected": [("approval_and_audit_policy.md", "3. Audit Trail Requirements")],
    },
    {
        "question": "Does a manual override change what the forecast says?",
        "expected": [("liquidity_urgency_policy.md", "2. Urgency Resolution Order and Manual Override Governance")],
    },
    {
        "question": "How reliable are the model accuracy numbers?",
        "expected": [("data_and_model_limitations.md", "2. Preliminary Payment Model Metrics and Caveats")],
    },
    {
        "question": "Why shouldn't we rely on the model for invoices with 60-day payment terms?",
        "expected": [("data_and_model_limitations.md", "1. Dataset Scope and Net-30 Limitation")],
    },
]


def run_eval(
    db: Session,
    user: User,
    questions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    q_list = questions if questions is not None else EVAL_QUESTIONS
    rows: list[dict[str, Any]] = []
    hits_1 = 0
    hits_3 = 0
    failures: list[dict[str, Any]] = []

    for item in q_list:
        q = item["question"]
        if "expected" in item:
            expected_pairs = list(item["expected"])
        else:
            expected_pairs = [(item["expected_file"], item["expected_section"])]

        chunks = retrieve_chunks(query=q, db=db, user=user, limit=3, doc_type="policy")

        def _matches(c: dict[str, Any]) -> bool:
            return any(
                c.get("document_name") == ef and c.get("section") == es
                for ef, es in expected_pairs
            )

        hit1 = bool(chunks) and _matches(chunks[0])
        hit3 = any(_matches(c) for c in chunks)
        if hit1:
            hits_1 += 1
        if hit3:
            hits_3 += 1

        got_label = (
            f"{chunks[0].get('document_name')} :: {chunks[0].get('section')}"
            if chunks
            else "<none>"
        )
        exp_label = " OR ".join(f"{ef} :: {es}" for ef, es in expected_pairs)
        row = {
            "question": q,
            "expected": exp_label,
            "got": got_label,
            "hit@1": hit1,
            "hit@3": hit3,
        }
        rows.append(row)
        if not hit3:
            failures.append(row)

    total = len(q_list)
    return {
        "total": total,
        "hit@1": hits_1 / total if total else 0.0,
        "hit@3": hits_3 / total if total else 0.0,
        "hits_1": hits_1,
        "hits_3": hits_3,
        "rows": rows,
        "failures": failures,
    }


def _print_report(title: str, report: dict[str, Any]) -> None:
    print(f"\n=== {title} ===")
    print(f"hit@1: {report['hits_1']}/{report['total']} ({report['hit@1']:.1%})")
    print(f"hit@3: {report['hits_3']}/{report['total']} ({report['hit@3']:.1%})")
    print("\n| # | Question | Expected | Got (Top-1) | Hit@1 | Hit@3 |")
    print("|---|---|---|---|---|---|")
    for idx, r in enumerate(report["rows"], start=1):
        print(
            f"| {idx} | {r['question']} | {r['expected']} | {r['got']} | "
            f"{'YES' if r['hit@1'] else 'NO'} | {'YES' if r['hit@3'] else 'NO'} |"
        )
    if report["failures"]:
        print("\nFailures (missed in top-3):")
        for f in report["failures"]:
            print(f"- {f['question']} -> expected {f['expected']}, got {f['got']}")


def main() -> None:
    db = SessionLocal()
    try:
        company = db.query(Company).order_by(Company.id.asc()).first()
        user = db.query(User).filter(User.company_id == company.id).first()
        if user is None:
            raise RuntimeError("No user found for evaluation.")
        _print_report("ORIGINAL 20 QUESTIONS", run_eval(db, user, EVAL_QUESTIONS))
        _print_report("NEW 12 PARAPHRASED QUESTIONS", run_eval(db, user, PARAPHRASED_QUESTIONS))
        _print_report("HELD-OUT 10 QUESTIONS", run_eval(db, user, HELD_OUT_QUESTIONS))
    finally:
        db.close()


if __name__ == "__main__":
    main()
