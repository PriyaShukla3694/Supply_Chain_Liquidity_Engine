import { Fragment, useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
    AlertCircle,
    ArrowLeft,
    BadgePercent,
    Bot,
    Check,
    CheckCircle2,
    ChevronDown,
    ChevronRight,
    Clock,
    RefreshCw,
    ShieldAlert,
    Wallet,
    X,
} from "lucide-react";
import {
    approveDiscountOffer,
    createDiscountOffer,
    getDiscountRecommendations,
    rejectDiscountOffer,
    rejectDiscountRecommendation,
    type DiscountRecommendation,
    type DiscountRecommendationsResponse,
} from "../api";

const formatINR = (value: string | number | null | undefined): string =>
    new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 2,
    }).format(Number(value) || 0);

const formatPercent = (value: string | number | null | undefined): string =>
    `${((Number(value) || 0) * 100).toFixed(1)}%`;

export default function Discounts() {
    const navigate = useNavigate();
    const [data, setData] = useState<DiscountRecommendationsResponse | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [actionLoadingId, setActionLoadingId] = useState<number | null>(null);
    const [toast, setToast] = useState<{ type: "success" | "error"; message: string } | null>(null);
    const [expandedRows, setExpandedRows] = useState<Record<number, boolean>>({});
    const [excludedOpen, setExcludedOpen] = useState(false);
    const [rejectTarget, setRejectTarget] = useState<DiscountRecommendation | null>(null);
    const [rejectReason, setRejectReason] = useState("");
    const [rejectedInvoiceIds, setRejectedInvoiceIds] = useState<Record<number, boolean>>({});

    const role = (localStorage.getItem("role") || "").toLowerCase();
    const canManageOffers = role === "admin" || role === "finance_manager";

    useEffect(() => {
        if (!toast) return;
        const timer = window.setTimeout(() => setToast(null), 4500);
        return () => window.clearTimeout(timer);
    }, [toast]);

    const loadRecommendations = useCallback(async () => {
        const token = localStorage.getItem("access_token");
        if (!token) {
            setError("Your session has expired. Please log in again.");
            setLoading(false);
            return;
        }

        setLoading(true);
        setError("");
        try {
            const result = await getDiscountRecommendations(token);
            setData(result);
        } catch (err) {
            setError(
                err instanceof Error ? err.message : "Unable to load discount recommendations."
            );
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        const timer = window.setTimeout(() => {
            void loadRecommendations();
        }, 0);
        return () => window.clearTimeout(timer);
    }, [loadRecommendations]);

    const toggleRow = (invoiceId: number) => {
        setExpandedRows((prev) => ({ ...prev, [invoiceId]: !prev[invoiceId] }));
    };

    const handleOfferAction = async (
        invoiceId: number,
        buyerId: string,
        action: "send" | "approve" | "reject",
        reason?: string,
        requiresApproval = true
    ) => {
        const token = localStorage.getItem("access_token");
        if (!token) {
            setToast({ type: "error", message: "Your session has expired. Please log in again." });
            return;
        }

        setActionLoadingId(invoiceId);
        setToast(null);

        try {
            if (action === "reject" && !requiresApproval) {
                await rejectDiscountRecommendation(token, {
                    invoice_id: invoiceId,
                    buyer_id: buyerId,
                    reason: (reason || "").trim(),
                });
                setRejectedInvoiceIds((prev) => ({ ...prev, [invoiceId]: true }));
                setToast({
                    type: "success",
                    message: `Discount recommendation for Invoice #${invoiceId} rejected.`,
                });
            } else {
                const createdOffer = await createDiscountOffer(token, {
                    invoice_id: invoiceId,
                    buyer_id: buyerId,
                });
                const offerId = createdOffer.offer_id;

                if (action === "send") {
                    setToast({
                        type: "success",
                        message: "Offer sent",
                    });
                } else if (action === "approve") {
                    await approveDiscountOffer(token, offerId);
                    setToast({
                        type: "success",
                        message: `Discount offer for Invoice #${invoiceId} approved.`,
                    });
                } else {
                    await rejectDiscountOffer(token, offerId, reason);
                    setRejectedInvoiceIds((prev) => ({ ...prev, [invoiceId]: true }));
                    setToast({
                        type: "success",
                        message: `Discount offer for Invoice #${invoiceId} rejected.`,
                    });
                }
            }

            await loadRecommendations();
        } catch (err) {
            setToast({
                type: "error",
                message:
                    err instanceof Error ? err.message : `Unable to ${action} the discount offer.`,
            });
        } finally {
            setActionLoadingId(null);
        }
    };

    const submitReject = async () => {
        if (!rejectTarget) return;
        if (!rejectTarget.requires_approval && !rejectReason.trim()) {
            return;
        }
        const target = rejectTarget;
        const reason = rejectReason;
        setRejectTarget(null);
        setRejectReason("");
        await handleOfferAction(
            target.invoice_id,
            target.buyer_id,
            "reject",
            reason,
            target.requires_approval
        );
    };

    const colCount = canManageOffers ? 12 : 11;

    return (
        <div className="min-h-screen bg-slate-950 text-slate-100">
            <div className="mx-auto max-w-7xl px-6 py-8">
                {/* Header */}
                <div className="mb-8 flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-6">
                    <div>
                        <Link
                            to="/"
                            className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-blue-400 hover:text-blue-300"
                        >
                            <ArrowLeft className="h-4 w-4" />
                            Back to Dashboard
                        </Link>
                        <h1 className="text-2xl font-bold tracking-tight text-white">
                            Dynamic Discount Optimizer
                        </h1>
                        <p className="mt-1 text-sm text-slate-400">
                            ML-driven early-payment discount recommendations maximizing Expected Business Value (EBV).
                        </p>
                    </div>

                    <div className="flex items-center gap-3">
                        {data && (
                            <span
                                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                                    data.model_used !== false
                                        ? "border border-blue-500/30 bg-blue-500/10 text-blue-300"
                                        : "border border-amber-500/30 bg-amber-500/10 text-amber-300"
                                }`}
                            >
                                <BadgePercent className="h-3.5 w-3.5" />
                                {data.model_used !== false ? "ML Model Active" : "Rule Fallback"}
                            </span>
                        )}
                        <button
                            onClick={() => void loadRecommendations()}
                            disabled={loading || actionLoadingId !== null}
                            className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
                        >
                            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
                            Refresh
                        </button>
                    </div>
                </div>

                {/* Toast */}
                {toast && (
                    <div
                        role={toast.type === "error" ? "alert" : "status"}
                        className={`mb-6 flex items-center justify-between rounded-xl border px-4 py-3 text-sm font-medium shadow-sm ${
                            toast.type === "success"
                                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                                : "border-red-500/30 bg-red-500/10 text-red-300"
                        }`}
                    >
                        <div className="flex items-center gap-2">
                            {toast.type === "success" ? (
                                <CheckCircle2 className="h-4 w-4 shrink-0" />
                            ) : (
                                <AlertCircle className="h-4 w-4 shrink-0" />
                            )}
                            <span>{toast.message}</span>
                        </div>
                        <button
                            onClick={() => setToast(null)}
                            className="ml-4 rounded p-1 hover:bg-white/10"
                            aria-label="Dismiss notification"
                        >
                            <X className="h-4 w-4" />
                        </button>
                    </div>
                )}

                {/* Loading */}
                {loading && (
                    <div className="rounded-2xl border border-slate-800 bg-slate-900 p-10 text-center text-sm text-slate-400">
                        Loading discount recommendations...
                    </div>
                )}

                {/* Error */}
                {!loading && error && (
                    <div className="rounded-2xl border border-red-500/30 bg-red-500/10 p-6 text-red-200">
                        <div className="flex items-center gap-2 font-semibold">
                            <AlertCircle className="h-5 w-5 text-red-400" />
                            Could not load recommendations
                        </div>
                        <p className="mt-2 text-sm text-red-300">{error}</p>
                        <button
                            onClick={() => void loadRecommendations()}
                            className="mt-4 rounded-xl bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-500"
                        >
                            Try Again
                        </button>
                    </div>
                )}

                {/* Main Content */}
                {!loading && !error && data && (
                    <>
                        {data.liquidity && (
                            <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-blue-500/25 bg-blue-500/[0.06] px-5 py-3.5 text-sm">
                                <div className="flex flex-wrap items-center gap-3">
                                    <span className="font-semibold text-slate-200">
                                        Liquidity Context:
                                    </span>
                                    <span
                                        className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-bold ${
                                            data.liquidity.effective_status === "URGENT"
                                                ? "bg-red-500/15 text-red-300"
                                                : data.liquidity.effective_status === "WATCH"
                                                  ? "bg-amber-500/15 text-amber-300"
                                                  : "bg-emerald-500/15 text-emerald-300"
                                        }`}
                                    >
                                        {data.liquidity.effective_status}
                                    </span>
                                    <span className="text-slate-300">
                                        Source: <strong className="text-white">{data.liquidity.urgency_source}</strong>
                                    </span>
                                    {data.liquidity.net_7d != null && (
                                        <span className="text-slate-300">
                                            7d Net: <strong className="text-white">{formatINR(data.liquidity.net_7d)}</strong>
                                        </span>
                                    )}
                                    {data.liquidity.override_active && (
                                        <span className="rounded-md bg-amber-500/15 px-2 py-0.5 text-xs font-semibold text-amber-300">
                                            Override Active
                                            {data.liquidity.override_reason
                                                ? ` (${data.liquidity.override_reason})`
                                                : ""}
                                        </span>
                                    )}
                                </div>
                                <Link
                                    to="/forecast"
                                    className="text-xs font-semibold text-blue-400 hover:text-blue-300"
                                >
                                    View Cash Forecast →
                                </Link>
                            </div>
                        )}

                        {/* Summary Cards */}
                        <div className="mb-8 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                            <div className="rounded-2xl border border-slate-800 bg-slate-900 p-5">
                                <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    Weekly Budget
                                    <Wallet className="h-4 w-4 text-blue-400" />
                                </div>
                                <div className="mt-3 text-2xl font-bold text-white">
                                    {formatINR(data.weekly_budget)}
                                </div>
                                <div className="mt-1 text-xs text-slate-400">
                                    {data.week_start} to {data.week_end}
                                </div>
                            </div>

                            <div className="rounded-2xl border border-slate-800 bg-slate-900 p-5">
                                <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    Allocated
                                    <Clock className="h-4 w-4 text-blue-400" />
                                </div>
                                <div className="mt-3 text-2xl font-bold text-white">
                                    {formatINR(data.existing_allocation)}
                                </div>
                                <div className="mt-1 text-xs text-slate-400">
                                    New batch: {formatINR(data.new_recommendation_total)}
                                </div>
                            </div>

                            <div className="rounded-2xl border border-slate-800 bg-slate-900 p-5">
                                <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    Remaining
                                    <BadgePercent className="h-4 w-4 text-blue-400" />
                                </div>
                                <div className="mt-3 text-2xl font-bold text-blue-400">
                                    {formatINR(data.remaining_budget)}
                                </div>
                                <div className="mt-1 text-xs text-slate-400">
                                    As of {data.business_date}
                                </div>
                            </div>

                            <div className="rounded-2xl border border-slate-800 bg-slate-900 p-5">
                                {(() => {
                                    const effectiveStatus =
                                        data.liquidity?.effective_status ??
                                        (data.is_urgent ? "URGENT" : "HEALTHY");
                                    const urgencySource =
                                        data.liquidity?.urgency_source ?? data.urgency_source;
                                    const badgeClass =
                                        effectiveStatus === "URGENT"
                                            ? "bg-red-500/15 text-red-300"
                                            : effectiveStatus === "WATCH"
                                              ? "bg-amber-500/15 text-amber-300"
                                              : "bg-emerald-500/15 text-emerald-300";
                                    const iconClass =
                                        effectiveStatus === "URGENT"
                                            ? "text-red-400"
                                            : effectiveStatus === "WATCH"
                                              ? "text-amber-400"
                                              : "text-emerald-400";
                                    return (
                                        <>
                                            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                                                Urgency Status
                                                <ShieldAlert className={`h-4 w-4 ${iconClass}`} />
                                            </div>
                                            <div className="mt-3 flex flex-wrap items-center gap-2">
                                                <span
                                                    className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-sm font-bold ${badgeClass}`}
                                                >
                                                    {effectiveStatus}
                                                </span>
                                                {data.liquidity?.override_active && (
                                                    <span className="text-xs text-slate-400">
                                                        Forecast: <strong className="text-slate-200">{data.liquidity.forecast_status}</strong>
                                                    </span>
                                                )}
                                            </div>
                                            <div className="mt-1.5 text-xs text-slate-400">
                                                Source: <strong className="text-slate-200">{urgencySource}</strong>
                                            </div>
                                        </>
                                    );
                                })()}
                            </div>
                        </div>

                        {/* Recommendations Table */}
                        <section className="mb-8">
                            {(() => {
                                const visibleRecommendations = data.recommendations.filter(
                                    (r) => !rejectedInvoiceIds[r.invoice_id]
                                );
                                return (
                                    <>
                            <div className="mb-3 flex items-center justify-between">
                                <h2 className="text-lg font-semibold text-white">
                                    Recommended Discounts ({visibleRecommendations.length})
                                </h2>
                            </div>

                            <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900">
                                <table className="w-full min-w-[1050px] border-collapse text-left text-sm">
                                    <thead>
                                        <tr className="border-b border-slate-800 bg-slate-950/60 text-xs font-semibold uppercase tracking-wider text-slate-400">
                                            <th className="w-10 px-3 py-3.5" aria-label="Expand" />
                                            <th className="px-4 py-3.5">Invoice</th>
                                            <th className="px-4 py-3.5">Buyer</th>
                                            <th className="px-4 py-3.5">Tier</th>
                                            <th className="px-4 py-3.5 text-right">Amount</th>
                                            <th className="px-4 py-3.5">Due In</th>
                                            <th className="px-4 py-3.5 text-right">P(late)</th>
                                            <th className="px-4 py-3.5 text-right">Offered Rate</th>
                                            <th className="px-4 py-3.5 text-right">Discount ₹</th>
                                            <th className="px-4 py-3.5 text-right">EBV ₹</th>
                                            <th className="px-4 py-3.5">Approval</th>
                                            {canManageOffers && <th className="px-4 py-3.5">Actions</th>}
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-slate-800">
                                        {visibleRecommendations.map((item) => {
                                            const isExpanded = Boolean(expandedRows[item.invoice_id]);
                                            const isProcessing = actionLoadingId === item.invoice_id;
                                            const reasons = item.reasons || [];

                                            return (
                                                <Fragment key={item.invoice_id}>
                                                    <tr
                                                        onClick={() => toggleRow(item.invoice_id)}
                                                        className="cursor-pointer transition-colors hover:bg-slate-800/50"
                                                    >
                                                        <td className="px-3 py-3.5 text-slate-400">
                                                            {isExpanded ? (
                                                                <ChevronDown className="h-4 w-4 text-blue-400" />
                                                            ) : (
                                                                <ChevronRight className="h-4 w-4" />
                                                            )}
                                                        </td>
                                                        <td className="px-4 py-3.5 font-semibold text-blue-400">
                                                            #{item.invoice_id}
                                                        </td>
                                                        <td className="px-4 py-3.5 font-medium text-slate-100">
                                                            {item.buyer_id}
                                                        </td>
                                                        <td className="px-4 py-3.5">
                                                            <span className="inline-flex rounded bg-slate-800 px-2 py-0.5 text-xs font-semibold text-slate-200">
                                                                {item.buyer_tier}
                                                            </span>
                                                        </td>
                                                        <td className="px-4 py-3.5 text-right tabular-nums text-slate-200">
                                                            {formatINR(item.invoice_amount)}
                                                        </td>
                                                        <td className="px-4 py-3.5 text-slate-400">
                                                            {item.days_until_due} days
                                                        </td>
                                                        <td className="px-4 py-3.5 text-right tabular-nums text-slate-200">
                                                            {item.p_late != null
                                                                ? `${(item.p_late * 100).toFixed(1)}%`
                                                                : "—"}
                                                        </td>
                                                        <td className="px-4 py-3.5 text-right font-medium tabular-nums text-blue-400">
                                                            {formatPercent(item.offered_rate_pct)}
                                                        </td>
                                                        <td className="px-4 py-3.5 text-right tabular-nums text-slate-200">
                                                            {formatINR(item.discount_amount)}
                                                        </td>
                                                        <td className="px-4 py-3.5 text-right font-semibold tabular-nums text-emerald-400">
                                                            {item.ebv != null ? formatINR(item.ebv) : "—"}
                                                        </td>
                                                        <td className="px-4 py-3.5">
                                                            <span
                                                                className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                                                                    item.requires_approval
                                                                        ? "bg-amber-500/15 text-amber-300"
                                                                        : "bg-emerald-500/15 text-emerald-300"
                                                                }`}
                                                            >
                                                                {item.requires_approval ? "Approval Needed" : "Auto-Eligible"}
                                                            </span>
                                                        </td>
                                                        {canManageOffers && (
                                                            <td
                                                                className="px-4 py-3.5"
                                                                onClick={(e) => e.stopPropagation()}
                                                            >
                                                                <div className="flex items-center gap-2">
                                                                    <button
                                                                        onClick={() =>
                                                                            void handleOfferAction(
                                                                                item.invoice_id,
                                                                                item.buyer_id,
                                                                                item.requires_approval ? "approve" : "send"
                                                                            )
                                                                        }
                                                                        disabled={actionLoadingId !== null}
                                                                        className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-50"
                                                                    >
                                                                        <Check className="h-3.5 w-3.5" />
                                                                        {isProcessing
                                                                            ? "..."
                                                                            : item.requires_approval
                                                                              ? "Approve"
                                                                              : "Send offer"}
                                                                    </button>
                                                                    <button
                                                                        onClick={() => {
                                                                            setRejectTarget(item);
                                                                            setRejectReason("");
                                                                        }}
                                                                        disabled={actionLoadingId !== null}
                                                                        className="inline-flex items-center gap-1 rounded-lg border border-red-500/30 bg-red-500/10 px-2.5 py-1.5 text-xs font-semibold text-red-300 hover:bg-red-500/20 disabled:cursor-not-allowed disabled:opacity-50"
                                                                    >
                                                                        <X className="h-3.5 w-3.5" />
                                                                        Reject
                                                                    </button>
                                                                    <button
                                                                        type="button"
                                                                        onClick={() =>
                                                                            navigate(`/assistant?invoice=${item.invoice_id}`)
                                                                        }
                                                                        title="Ask AI Assistant why"
                                                                        className="inline-flex items-center gap-1 rounded-lg border border-blue-500/30 bg-blue-500/10 px-2.5 py-1.5 text-xs font-semibold text-blue-300 hover:bg-blue-500/20"
                                                                    >
                                                                        <Bot className="h-3.5 w-3.5" />
                                                                        Ask why
                                                                    </button>
                                                                </div>
                                                            </td>
                                                        )}
                                                    </tr>

                                                    {isExpanded && (
                                                        <tr className="bg-slate-950/60">
                                                            <td colSpan={colCount} className="px-8 py-4">
                                                                <div className="flex flex-wrap items-center justify-between gap-4">
                                                                    <div>
                                                                        <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                                                                            Decision Reasons
                                                                        </div>
                                                                        {reasons.length > 0 ? (
                                                                            <div className="mt-2 flex flex-wrap gap-2">
                                                                                {reasons.map((r, idx) => (
                                                                                    <span
                                                                                        key={idx}
                                                                                        className="rounded-md border border-blue-500/30 bg-blue-500/10 px-2.5 py-1 text-xs font-medium text-blue-300"
                                                                                    >
                                                                                        {r}
                                                                                    </span>
                                                                                ))}
                                                                            </div>
                                                                        ) : (
                                                                            <p className="mt-1 text-xs text-slate-400">
                                                                                No decision reasons recorded.
                                                                            </p>
                                                                        )}
                                                                    </div>

                                                                    <div className="flex flex-wrap items-center gap-6 text-xs text-slate-400">
                                                                        {item.expected_benefit != null && (
                                                                            <div>
                                                                                <span className="text-slate-400">Expected Benefit: </span>
                                                                                <strong className="text-slate-100">
                                                                                    {formatINR(item.expected_benefit)}
                                                                                </strong>
                                                                            </div>
                                                                        )}
                                                                        {item.p_accept != null && (
                                                                            <div>
                                                                                <span className="text-slate-400">P(accept): </span>
                                                                                <strong className="text-slate-100">
                                                                                    {(Number(item.p_accept) * 100).toFixed(1)}%
                                                                                </strong>
                                                                            </div>
                                                                        )}
                                                                        <div>
                                                                            <span className="text-slate-400">Net Payable: </span>
                                                                            <strong className="text-slate-100">
                                                                                {formatINR(item.net_payable_if_accepted)}
                                                                            </strong>
                                                                        </div>
                                                                        <button
                                                                            type="button"
                                                                            onClick={() =>
                                                                                navigate(`/assistant?invoice=${item.invoice_id}`)
                                                                            }
                                                                            className="inline-flex items-center gap-1 rounded-lg border border-blue-500/30 bg-blue-500/10 px-2.5 py-1 text-xs font-semibold text-blue-300 hover:bg-blue-500/20"
                                                                        >
                                                                            <Bot className="h-3.5 w-3.5" />
                                                                            Ask why
                                                                        </button>
                                                                    </div>
                                                                </div>
                                                            </td>
                                                        </tr>
                                                    )}
                                                </Fragment>
                                            );
                                        })}
                                    </tbody>
                                </table>

                                {visibleRecommendations.length === 0 && (
                                    <div className="p-10 text-center text-sm text-slate-400">
                                        No eligible discount recommendations for this period.
                                    </div>
                                )}
                            </div>
                                    </>
                                );
                            })()}
                        </section>

                        {/* Collapsed Excluded Invoices Section */}
                        <section className="rounded-2xl border border-slate-800 bg-slate-900">
                            <button
                                type="button"
                                onClick={() => setExcludedOpen((prev) => !prev)}
                                className="flex w-full items-center justify-between px-5 py-4 text-left hover:bg-slate-800/50"
                            >
                                <span className="text-sm font-semibold text-slate-100">
                                    Excluded Invoices ({data.excluded_invoices.length})
                                </span>
                                {excludedOpen ? (
                                    <ChevronDown className="h-4 w-4 text-slate-400" />
                                ) : (
                                    <ChevronRight className="h-4 w-4 text-slate-400" />
                                )}
                            </button>

                            {excludedOpen && (
                                <div className="border-t border-slate-800 px-5 py-4">
                                    {data.excluded_invoices.length === 0 ? (
                                        <p className="text-sm text-slate-400">No excluded invoices.</p>
                                    ) : (
                                        <div className="divide-y divide-slate-800">
                                            {data.excluded_invoices.map((item) => (
                                                <div
                                                    key={item.invoice_id}
                                                    className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm"
                                                >
                                                    <div>
                                                        <strong className="text-slate-100">
                                                            Invoice #{item.invoice_id}
                                                        </strong>
                                                        <span className="ml-3 text-slate-400">
                                                            Buyer: {item.buyer_id}
                                                        </span>
                                                    </div>
                                                    <div className="flex flex-wrap items-center gap-1.5">
                                                        {item.reasons.map((reason, idx) => (
                                                            <span
                                                                key={idx}
                                                                className="rounded-md border border-slate-700 bg-slate-800 px-2 py-0.5 text-xs text-slate-300"
                                                            >
                                                                {reason}
                                                            </span>
                                                        ))}
                                                        <button
                                                            type="button"
                                                            onClick={() =>
                                                                navigate(`/assistant?invoice=${item.invoice_id}`)
                                                            }
                                                            className="ml-1 inline-flex items-center gap-1 rounded-md border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 text-xs font-semibold text-blue-300 hover:bg-blue-500/20"
                                                        >
                                                            <Bot className="h-3 w-3" />
                                                            Ask why
                                                        </button>
                                                    </div>
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            )}
                        </section>
                    </>
                )}
            </div>

            {/* Reject Reason Modal */}
            {rejectTarget && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
                    <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-white">
                            Reject Discount Offer — Invoice #{rejectTarget.invoice_id}
                        </h3>
                        <p className="mt-1 text-sm text-slate-400">
                            Provide a reason for rejecting this recommendation (recorded in audit logs
                            {!rejectTarget.requires_approval ? "; required" : ""}).
                        </p>
                        <textarea
                            value={rejectReason}
                            onChange={(e) => setRejectReason(e.target.value)}
                            rows={3}
                            placeholder="e.g., Margin too tight for this buyer..."
                            className="mt-4 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500"
                        />
                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => {
                                    setRejectTarget(null);
                                    setRejectReason("");
                                }}
                                className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
                            >
                                Cancel
                            </button>
                            <button
                                type="button"
                                disabled={!rejectTarget.requires_approval && !rejectReason.trim()}
                                onClick={() => void submitReject()}
                                className="rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-500 disabled:cursor-not-allowed disabled:opacity-50"
                            >
                                Confirm Reject
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
