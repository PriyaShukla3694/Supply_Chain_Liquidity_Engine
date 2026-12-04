import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
    AlertCircle,
    ArrowLeft,
    ArrowRight,
    CheckCircle2,
    ChevronDown,
    ChevronRight,
    Info,
    RefreshCw,
    ShieldAlert,
    SlidersHorizontal,
    TrendingUp,
    X,
} from "lucide-react";
import {
    Bar,
    BarChart,
    CartesianGrid,
    Legend,
    Line,
    LineChart,
    ReferenceLine,
    ResponsiveContainer,
    Tooltip,
    XAxis,
    YAxis,
} from "recharts";
import {
    getForecast,
    refreshForecast,
    setForecastOverride,
    type CashForecastResponse,
} from "../api";

const formatINR = (value: string | number | null | undefined): string =>
    new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 2,
    }).format(Number(value) || 0);

const formatCompactINR = (value: number): string =>
    new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        notation: "compact",
        maximumFractionDigits: 1,
    }).format(value);

function statusBadgeClasses(status: string): string {
    if (status === "URGENT") return "bg-red-100 text-red-800 border-red-200";
    if (status === "WATCH") return "bg-amber-100 text-amber-800 border-amber-200";
    return "bg-emerald-100 text-emerald-800 border-emerald-200";
}

export default function Forecast() {
    const [data, setData] = useState<CashForecastResponse | null>(null);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState("");
    const [toast, setToast] = useState<{ type: "success" | "error"; message: string } | null>(null);
    const [tableOpen, setTableOpen] = useState(false);

    const [overrideOpen, setOverrideOpen] = useState(false);
    const [overrideValue, setOverrideValue] = useState<"NONE" | "URGENT" | "WATCH" | "HEALTHY">("NONE");
    const [overrideReason, setOverrideReason] = useState("");
    const [overrideSubmitting, setOverrideSubmitting] = useState(false);

    const role = (localStorage.getItem("role") || "").toLowerCase();
    const canRefresh = role === "admin" || role === "finance_manager";
    const isAdmin = role === "admin";

    useEffect(() => {
        if (!toast) return;
        const timer = window.setTimeout(() => setToast(null), 5000);
        return () => window.clearTimeout(timer);
    }, [toast]);

    const loadForecast = useCallback(async () => {
        const token = localStorage.getItem("access_token");
        if (!token) {
            setError("Your session has expired. Please log in again.");
            setLoading(false);
            return;
        }
        setLoading(true);
        setError("");
        try {
            const res = await getForecast(token);
            setData(res);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Unable to load cash flow forecast.");
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        const timer = window.setTimeout(() => {
            void loadForecast();
        }, 0);
        return () => window.clearTimeout(timer);
    }, [loadForecast]);

    const handleRefresh = async () => {
        const token = localStorage.getItem("access_token");
        if (!token) return;
        setRefreshing(true);
        setToast(null);
        try {
            const res = await refreshForecast(token);
            setData(res);
            setToast({
                type: "success",
                message: `Forecast refreshed and persisted for ${res.as_of} (7d & 30d).`,
            });
        } catch (err) {
            setToast({
                type: "error",
                message: err instanceof Error ? err.message : "Unable to refresh forecast.",
            });
        } finally {
            setRefreshing(false);
        }
    };

    const handleOverrideSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        const token = localStorage.getItem("access_token");
        if (!token) return;
        if (!overrideReason.trim()) {
            setToast({ type: "error", message: "A reason is required for manual override." });
            return;
        }
        setOverrideSubmitting(true);
        try {
            const resp = await setForecastOverride(token, {
                urgency_override: overrideValue === "NONE" ? null : overrideValue,
                reason: overrideReason.trim(),
            });
            setOverrideOpen(false);
            setOverrideReason("");
            setToast({
                type: "success",
                message: resp.override_active
                    ? `Audit logged: manual override set to ${resp.urgency_override} (${resp.reason}).`
                    : `Audit logged: manual override cleared (${resp.reason}).`,
            });
            await loadForecast();
        } catch (err) {
            setToast({
                type: "error",
                message: err instanceof Error ? err.message : "Failed to update manual override.",
            });
        } finally {
            setOverrideSubmitting(false);
        }
    };

    const chartData = useMemo(() => {
        if (!data) return [];
        return data.series.map((pt) => ({
            date: pt.date.slice(5),
            cumulative_balance: Number(pt.cumulative_balance),
            open_invoice_inflow: Number(pt.open_invoice_inflow ?? pt.expected_inflow),
            pipeline_inflow: Number(pt.pipeline_inflow ?? 0),
            expected_outflow: Number(pt.expected_outflow),
        }));
    }, [data]);

    return (
        <div className="min-h-screen bg-white text-slate-900">
            <div className="mx-auto max-w-7xl px-6 py-8">
                {/* Header */}
                <div className="mb-8 flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-6">
                    <div>
                        <Link
                            to="/"
                            className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-blue-700 hover:text-blue-800"
                        >
                            <ArrowLeft className="h-4 w-4" />
                            Back to Dashboard
                        </Link>
                        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                            30-Day Cash Flow Forecast
                        </h1>
                        <p className="mt-1 text-sm text-slate-500">
                            Liquidity projection combining payment_risk_v1 timing, pipeline inflows, and seasonal outflows.
                        </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-3">
                        <Link
                            to="/discounts"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2 text-sm font-semibold text-blue-700 hover:bg-blue-100"
                        >
                            View discount recommendations
                            <ArrowRight className="h-4 w-4" />
                        </Link>

                        {isAdmin && (
                            <button
                                type="button"
                                onClick={() => {
                                    setOverrideValue(
                                        data?.override_active &&
                                            (data.effective_status === "URGENT" ||
                                                data.effective_status === "WATCH" ||
                                                data.effective_status === "HEALTHY")
                                            ? data.effective_status
                                            : "NONE"
                                    );
                                    setOverrideReason("");
                                    setOverrideOpen(true);
                                }}
                                className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                            >
                                <SlidersHorizontal className="h-4 w-4 text-blue-700" />
                                Set manual override
                            </button>
                        )}

                        {canRefresh && (
                            <button
                                type="button"
                                onClick={() => void handleRefresh()}
                                disabled={loading || refreshing}
                                className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                                <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
                                {refreshing ? "Refreshing..." : "Refresh forecast"}
                            </button>
                        )}
                    </div>
                </div>

                {/* Toast */}
                {toast && (
                    <div
                        role={toast.type === "error" ? "alert" : "status"}
                        className={`mb-6 flex items-center justify-between rounded-xl border px-4 py-3 text-sm font-medium shadow-sm ${
                            toast.type === "success"
                                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                : "border-red-200 bg-red-50 text-red-800"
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
                            type="button"
                            onClick={() => setToast(null)}
                            className="ml-4 rounded p-1 hover:bg-black/5"
                            aria-label="Dismiss notification"
                        >
                            <X className="h-4 w-4" />
                        </button>
                    </div>
                )}

                {loading && (
                    <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500 shadow-sm">
                        Loading 30-day cash flow forecast...
                    </div>
                )}

                {!loading && error && (
                    <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-red-900">
                        <div className="flex items-center gap-2 font-semibold">
                            <AlertCircle className="h-5 w-5 text-red-700" />
                            Could not load forecast
                        </div>
                        <p className="mt-2 text-sm text-red-800">{error}</p>
                        <button
                            type="button"
                            onClick={() => void loadForecast()}
                            className="mt-4 rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800"
                        >
                            Try Again
                        </button>
                    </div>
                )}

                {!loading && !error && data && (
                    <>
                        {/* Status Banner */}
                        <div className="mb-6 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                            <div className="flex flex-wrap items-center justify-between gap-4">
                                <div className="space-y-2">
                                    <div className="flex flex-wrap items-center gap-3">
                                        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                                            Forecast Status (as of {data.as_of})
                                        </span>
                                        <span
                                            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 text-sm font-bold ${statusBadgeClasses(
                                                data.forecast_status
                                            )}`}
                                        >
                                            <ShieldAlert className="h-4 w-4" />
                                            {data.forecast_status}
                                        </span>
                                        {data.forecast_status === "WATCH" && (
                                            <span className="rounded-md bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 border border-amber-200">
                                                indicative
                                            </span>
                                        )}
                                    </div>

                                    {data.override_active && (
                                        <div className="flex flex-wrap items-center gap-2 pt-1">
                                            <span className="rounded-md border border-amber-300 bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-900">
                                                Override: {data.effective_status}
                                                {data.override_reason ? ` (${data.override_reason})` : ""}
                                            </span>
                                            <span className="text-xs text-slate-600">
                                                Effective optimizer status:{" "}
                                                <strong className="text-slate-900">{data.effective_status}</strong>
                                            </span>
                                        </div>
                                    )}
                                </div>

                                <div className="flex flex-wrap gap-6">
                                    <div>
                                        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                                            7-Day Net
                                        </div>
                                        <div
                                            className={`mt-1 text-xl font-bold tabular-nums ${
                                                Number(data.net_7d) < 0 ? "text-red-700" : "text-emerald-700"
                                            }`}
                                        >
                                            {formatINR(data.net_7d)}
                                        </div>
                                    </div>
                                    <div>
                                        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                                            30-Day Net
                                        </div>
                                        <div
                                            className={`mt-1 text-xl font-bold tabular-nums ${
                                                Number(data.net_30d) < 0 ? "text-amber-700" : "text-blue-700"
                                            }`}
                                        >
                                            {formatINR(data.net_30d)}
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>

                        {/* Buffer Panel (Informational) */}
                        <div className="mb-8 rounded-xl border border-slate-200 bg-slate-50/70 p-5">
                            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                                <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-700">
                                    Cash Buffer Overview
                                </h2>
                                <span className="inline-flex items-center gap-1 text-xs text-slate-500">
                                    <Info className="h-3.5 w-3.5 text-blue-700" />
                                    Informational only — does not change URGENT/WATCH/HEALTHY status
                                </span>
                            </div>
                            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                                <div className="rounded-lg border border-slate-200 bg-white p-4">
                                    <div className="text-xs text-slate-500">Opening Balance</div>
                                    <div className="mt-1 text-lg font-bold text-slate-900 tabular-nums">
                                        {formatINR(data.opening_balance)}
                                    </div>
                                </div>
                                <div className="rounded-lg border border-slate-200 bg-white p-4">
                                    <div className="text-xs text-slate-500">Min Cash Buffer</div>
                                    <div className="mt-1 text-lg font-bold text-slate-900 tabular-nums">
                                        {formatINR(data.min_cash_buffer)}
                                    </div>
                                </div>
                                <div className="rounded-lg border border-slate-200 bg-white p-4">
                                    <div className="text-xs text-slate-500">Projected Min Balance (30d)</div>
                                    <div className="mt-1 text-lg font-bold text-blue-700 tabular-nums">
                                        {formatINR(data.min_balance_30d)}
                                    </div>
                                </div>
                                <div className="rounded-lg border border-slate-200 bg-white p-4">
                                    <div className="text-xs text-slate-500">Projected buffer shortfall</div>
                                    {(() => {
                                        const shortfall = Math.max(
                                            0,
                                            Number(data.min_cash_buffer) - Number(data.min_balance_30d)
                                        );
                                        return (
                                            <>
                                                <div
                                                    className={`mt-1 text-lg font-bold tabular-nums ${
                                                        shortfall > 0 ? "text-amber-700" : "text-emerald-700"
                                                    }`}
                                                >
                                                    {formatINR(shortfall)}
                                                </div>
                                                <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
                                                    Opening vs. buffer: {formatINR(data.buffer_gap)}
                                                </div>
                                            </>
                                        );
                                    })()}
                                </div>
                            </div>
                        </div>

                        {/* Charts */}
                        {chartData.length > 0 ? (
                            <div className="mb-8 grid grid-cols-1 gap-6 lg:grid-cols-2">
                                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                                    <h3 className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-800">
                                        <TrendingUp className="h-4 w-4 text-blue-700" />
                                        Cumulative Balance vs. Min Cash Buffer (30 Days)
                                    </h3>
                                    <div className="h-72 w-full">
                                        <ResponsiveContainer width="100%" height="100%">
                                            <LineChart data={chartData}>
                                                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                                                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                                                <YAxis
                                                    tickFormatter={(v) => formatCompactINR(Number(v))}
                                                    tick={{ fontSize: 11 }}
                                                    width={72}
                                                />
                                                <Tooltip formatter={(val) => formatINR(Number(val))} />
                                                <ReferenceLine
                                                    y={Number(data.min_cash_buffer)}
                                                    stroke="#d97706"
                                                    strokeDasharray="4 4"
                                                    label={{
                                                        value: "Min Buffer",
                                                        position: "insideTopRight",
                                                        fill: "#b45309",
                                                        fontSize: 11,
                                                    }}
                                                />
                                                <Line
                                                    type="monotone"
                                                    dataKey="cumulative_balance"
                                                    name="Cumulative Balance"
                                                    stroke="#1d4ed8"
                                                    strokeWidth={2.5}
                                                    dot={false}
                                                />
                                            </LineChart>
                                        </ResponsiveContainer>
                                    </div>
                                </div>

                                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                                    <h3 className="mb-4 text-sm font-semibold text-slate-800">
                                        Daily Inflows (Open + Pipeline) vs. Expected Outflow
                                    </h3>
                                    <div className="h-72 w-full">
                                        <ResponsiveContainer width="100%" height="100%">
                                            <BarChart data={chartData}>
                                                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                                                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                                                <YAxis
                                                    tickFormatter={(v) => formatCompactINR(Number(v))}
                                                    tick={{ fontSize: 11 }}
                                                    width={72}
                                                />
                                                <Tooltip formatter={(val) => formatINR(Number(val))} />
                                                <Legend wrapperStyle={{ fontSize: "12px" }} />
                                                <Bar
                                                    dataKey="open_invoice_inflow"
                                                    name="Open Invoice Inflow"
                                                    stackId="inflow"
                                                    fill="#1d4ed8"
                                                />
                                                <Bar
                                                    dataKey="pipeline_inflow"
                                                    name="Pipeline Inflow"
                                                    stackId="inflow"
                                                    fill="#60a5fa"
                                                />
                                                <Bar
                                                    dataKey="expected_outflow"
                                                    name="Expected Outflow"
                                                    fill="#ef4444"
                                                />
                                            </BarChart>
                                        </ResponsiveContainer>
                                    </div>
                                </div>
                            </div>
                        ) : (
                            <div className="mb-8 rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                                No daily forecast series available.
                            </div>
                        )}

                        {/* Collapsible Daily Series Table */}
                        <section className="mb-8 rounded-xl border border-slate-200 bg-white shadow-sm">
                            <button
                                type="button"
                                onClick={() => setTableOpen((prev) => !prev)}
                                className="flex w-full items-center justify-between px-5 py-4 text-left hover:bg-slate-50"
                            >
                                <span className="text-sm font-semibold text-slate-800">
                                    Daily Cash Flow Series ({data.series.length} days)
                                </span>
                                {tableOpen ? (
                                    <ChevronDown className="h-4 w-4 text-slate-500" />
                                ) : (
                                    <ChevronRight className="h-4 w-4 text-slate-500" />
                                )}
                            </button>

                            {tableOpen && (
                                <div className="overflow-x-auto border-t border-slate-200">
                                    <table className="w-full border-collapse text-left text-sm">
                                        <thead>
                                            <tr className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-600">
                                                <th className="px-4 py-3">Date</th>
                                                <th className="px-4 py-3 text-right">Open Inflow</th>
                                                <th className="px-4 py-3 text-right">Pipeline Inflow</th>
                                                <th className="px-4 py-3 text-right">Total Inflow</th>
                                                <th className="px-4 py-3 text-right">Outflow</th>
                                                <th className="px-4 py-3 text-right">Net</th>
                                                <th className="px-4 py-3 text-right">Cumulative Balance</th>
                                            </tr>
                                        </thead>
                                        <tbody className="divide-y divide-slate-100">
                                            {data.series.map((pt) => (
                                                <tr key={pt.date} className="hover:bg-slate-50/70">
                                                    <td className="px-4 py-2.5 font-medium text-slate-800">
                                                        {pt.date}
                                                    </td>
                                                    <td className="px-4 py-2.5 text-right tabular-nums">
                                                        {formatINR(pt.open_invoice_inflow ?? pt.expected_inflow)}
                                                    </td>
                                                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600">
                                                        {formatINR(pt.pipeline_inflow ?? 0)}
                                                    </td>
                                                    <td className="px-4 py-2.5 text-right font-medium tabular-nums text-blue-700">
                                                        {formatINR(pt.expected_inflow)}
                                                    </td>
                                                    <td className="px-4 py-2.5 text-right tabular-nums text-red-700">
                                                        {formatINR(pt.expected_outflow)}
                                                    </td>
                                                    <td
                                                        className={`px-4 py-2.5 text-right font-semibold tabular-nums ${
                                                            Number(pt.net) < 0 ? "text-red-700" : "text-emerald-700"
                                                        }`}
                                                    >
                                                        {formatINR(pt.net)}
                                                    </td>
                                                    <td className="px-4 py-2.5 text-right font-semibold tabular-nums text-slate-900">
                                                        {formatINR(pt.cumulative_balance)}
                                                    </td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </section>

                        {/* Assumptions & Accuracy Note (Always Visible) */}
                        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-700">
                                Model Assumptions & Validation Note
                            </h2>
                            <p className="mt-2 rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2.5 text-xs font-medium text-blue-900">
                                {data.accuracy_note}
                            </p>
                            <ul className="mt-4 list-disc space-y-1.5 pl-5 text-sm text-slate-600">
                                {data.assumptions.map((item, idx) => (
                                    <li key={idx}>{item}</li>
                                ))}
                            </ul>
                        </section>
                    </>
                )}
            </div>

            {/* Admin Manual Override Modal */}
            {overrideOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
                    <form
                        onSubmit={(e) => void handleOverrideSubmit(e)}
                        className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-xl"
                    >
                        <h3 className="text-lg font-semibold text-slate-900">
                            Set Manual Liquidity Override
                        </h3>
                        <p className="mt-1 text-sm text-slate-500">
                            Changes are recorded in the audit log and affect optimizer urgency.
                        </p>

                        <label className="mt-4 block text-xs font-semibold uppercase tracking-wider text-slate-600">
                            Override Status
                        </label>
                        <select
                            value={overrideValue}
                            onChange={(e) =>
                                setOverrideValue(
                                    e.target.value as "NONE" | "URGENT" | "WATCH" | "HEALTHY"
                                )
                            }
                            className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-blue-700 focus:ring-1 focus:ring-blue-700"
                        >
                            <option value="NONE">None (use forecast)</option>
                            <option value="URGENT">URGENT</option>
                            <option value="WATCH">WATCH</option>
                            <option value="HEALTHY">HEALTHY</option>
                        </select>

                        <label className="mt-4 block text-xs font-semibold uppercase tracking-wider text-slate-600">
                            Reason (Required)
                        </label>
                        <textarea
                            required
                            rows={3}
                            value={overrideReason}
                            onChange={(e) => setOverrideReason(e.target.value)}
                            placeholder="e.g., Upcoming tax outflow not in historical cash_flows..."
                            className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none focus:border-blue-700 focus:ring-1 focus:ring-blue-700"
                        />

                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => setOverrideOpen(false)}
                                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                            >
                                Cancel
                            </button>
                            <button
                                type="submit"
                                disabled={overrideSubmitting}
                                className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
                            >
                                {overrideSubmitting ? "Saving..." : "Save Override"}
                            </button>
                        </div>
                    </form>
                </div>
            )}
        </div>
    );
}
