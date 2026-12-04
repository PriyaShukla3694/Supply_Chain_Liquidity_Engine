import { Fragment, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
    Activity,
    AlertCircle,
    ArrowLeft,
    CheckCircle2,
    ChevronDown,
    ChevronRight,
    Database,
    FileText,
    Lock,
    Pencil,
    RefreshCw,
    RotateCcw,
    ShieldAlert,
    SlidersHorizontal,
    Users,
    X,
} from "lucide-react";
import {
    getAuditLogs,
    getBusinessRules,
    getForecast,
    getSettingsUsers,
    getSystemInfo,
    setForecastOverride,
    updateBusinessRule,
    updateUserRole,
    type AuditLogEntry,
    type AuditLogsResponse,
    type BusinessRuleItem,
    type CashForecastResponse,
    type SettingsUserItem,
    type SystemInfoResponse,
} from "../api";

type SettingsTab = "rules" | "audit" | "system" | "users";

const AUDIT_ACTION_OPTIONS = [
    "",
    "DISCOUNT_OFFER_CREATED",
    "DISCOUNT_OFFER_APPROVED",
    "DISCOUNT_OFFER_REJECTED",
    "FORECAST_URGENCY_OVERRIDE",
    "SETTINGS_RULE_CHANGED",
    "USER_ROLE_CHANGED",
];

function formatRuleValue(val: unknown): string {
    if (val === null || val === undefined) return "null";
    if (typeof val === "boolean") return val ? "true" : "false";
    if (typeof val === "number" || typeof val === "string") return String(val);
    return JSON.stringify(val);
}

function formatDateTime(iso: string | null | undefined): string {
    if (!iso) return "—";
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("en-IN");
}

export default function Settings() {
    const role = (localStorage.getItem("role") || "").toLowerCase();
    const currentUsername = localStorage.getItem("username") || "";
    const isAdmin = role === "admin";

    const [activeTab, setActiveTab] = useState<SettingsTab>("rules");
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [toast, setToast] = useState<{ type: "success" | "error"; message: string } | null>(null);

    // Data state
    const [rules, setRules] = useState<BusinessRuleItem[]>([]);
    const [auditData, setAuditData] = useState<AuditLogsResponse | null>(null);
    const [systemInfo, setSystemInfo] = useState<SystemInfoResponse | null>(null);
    const [users, setUsers] = useState<SettingsUserItem[]>([]);
    const [forecast, setForecast] = useState<CashForecastResponse | null>(null);

    // Audit filters & pagination
    const [auditAction, setAuditAction] = useState("");
    const [auditUserId, setAuditUserId] = useState<string>("");
    const [auditFrom, setAuditFrom] = useState("");
    const [auditTo, setAuditTo] = useState("");
    const [auditOffset, setAuditOffset] = useState(0);
    const [expandedAudits, setExpandedAudits] = useState<Record<number, boolean>>({});
    const auditLimit = 20;

    // Rule edit modal
    const [editRule, setEditRule] = useState<BusinessRuleItem | null>(null);
    const [editValue, setEditValue] = useState<string>("");
    const [editBoolValue, setEditBoolValue] = useState<boolean>(true);
    const [editReason, setEditReason] = useState("");
    const [editSaving, setEditSaving] = useState(false);

    // Role change modal
    const [roleTarget, setRoleTarget] = useState<{
        user: SettingsUserItem;
        newRole: "admin" | "finance_manager" | "analyst";
    } | null>(null);
    const [roleReason, setRoleReason] = useState("");
    const [roleSaving, setRoleSaving] = useState(false);

    // Urgency override modal
    const [overrideOpen, setOverrideOpen] = useState(false);
    const [overrideValue, setOverrideValue] = useState<"NONE" | "URGENT" | "WATCH" | "HEALTHY">("NONE");
    const [overrideReason, setOverrideReason] = useState("");
    const [overrideSaving, setOverrideSaving] = useState(false);

    useEffect(() => {
        if (!toast) return;
        const t = window.setTimeout(() => setToast(null), 5000);
        return () => window.clearTimeout(t);
    }, [toast]);

    const loadAuditLogs = useCallback(
        async (token: string, offsetVal: number) => {
            const resp = await getAuditLogs(token, {
                action: auditAction || undefined,
                user_id: auditUserId ? Number(auditUserId) : undefined,
                from: auditFrom ? `${auditFrom}T00:00:00Z` : undefined,
                to: auditTo ? `${auditTo}T23:59:59Z` : undefined,
                limit: auditLimit,
                offset: offsetVal,
            });
            setAuditData(resp);
        },
        [auditAction, auditUserId, auditFrom, auditTo]
    );

    const loadAll = useCallback(async () => {
        if (!isAdmin) {
            setLoading(false);
            return;
        }
        const token = localStorage.getItem("access_token");
        if (!token) {
            setError("Your session has expired. Please log in again.");
            setLoading(false);
            return;
        }

        setLoading(true);
        setError("");
        try {
            const [rulesRes, sysRes, usersRes, fcRes] = await Promise.all([
                getBusinessRules(token),
                getSystemInfo(token),
                getSettingsUsers(token),
                getForecast(token),
            ]);
            setRules(rulesRes.rules);
            setSystemInfo(sysRes);
            setUsers(usersRes.users);
            setForecast(fcRes);
            await loadAuditLogs(token, auditOffset);
        } catch (err) {
            setError(err instanceof Error ? err.message : "Unable to load settings.");
        } finally {
            setLoading(false);
        }
    }, [isAdmin, loadAuditLogs, auditOffset]);

    useEffect(() => {
        const timer = window.setTimeout(() => {
            void loadAll();
        }, 0);
        return () => window.clearTimeout(timer);
    }, [loadAll]);

    const openRuleEdit = (rule: BusinessRuleItem) => {
        setEditRule(rule);
        if (typeof rule.value === "boolean") {
            setEditBoolValue(rule.value);
            setEditValue(rule.value ? "true" : "false");
        } else {
            setEditValue(String(rule.value ?? ""));
        }
        setEditReason("");
    };

    const submitRuleUpdate = async (useDefault = false) => {
        if (!editRule) return;
        const token = localStorage.getItem("access_token");
        if (!token) return;

        if (!editReason.trim()) {
            setToast({ type: "error", message: "A reason is required to update a business rule." });
            return;
        }

        let payloadValue: unknown;
        if (editRule.key === "forecast.include_pipeline") {
            payloadValue = useDefault ? Boolean(editRule.default) : editBoolValue;
        } else {
            const num = useDefault ? Number(editRule.default) : Number(editValue);
            if (!Number.isFinite(num)) {
                setToast({ type: "error", message: "Please enter a valid number." });
                return;
            }
            if (editRule.key === "optimizer.delay_cost_factor" && !(num > 0 && num <= 0.2)) {
                setToast({ type: "error", message: "delay_cost_factor must be > 0 and <= 0.20." });
                return;
            }
            if (editRule.key === "optimizer.p_accept_scale" && !(num > 0 && num <= 0.05)) {
                setToast({ type: "error", message: "p_accept_scale must be > 0 and <= 0.05." });
                return;
            }
            payloadValue = num;
        }

        setEditSaving(true);
        try {
            await updateBusinessRule(token, editRule.key, {
                value: payloadValue,
                reason: editReason.trim(),
            });
            setEditRule(null);
            setToast({
                type: "success",
                message: useDefault
                    ? `Reset ${editRule.key} to default.`
                    : `Updated ${editRule.key}.`,
            });
            await loadAll();
        } catch (err) {
            setToast({
                type: "error",
                message: err instanceof Error ? err.message : "Failed to update rule.",
            });
        } finally {
            setEditSaving(false);
        }
    };

    const submitRoleChange = async () => {
        if (!roleTarget || !roleReason.trim()) return;
        const token = localStorage.getItem("access_token");
        if (!token) return;

        setRoleSaving(true);
        try {
            await updateUserRole(token, roleTarget.user.id, {
                role: roleTarget.newRole,
                reason: roleReason.trim(),
            });
            setToast({
                type: "success",
                message: `Updated ${roleTarget.user.username}'s role to ${roleTarget.newRole}.`,
            });
            setRoleTarget(null);
            setRoleReason("");
            await loadAll();
        } catch (err) {
            setToast({
                type: "error",
                message: err instanceof Error ? err.message : "Failed to update user role.",
            });
        } finally {
            setRoleSaving(false);
        }
    };

    const submitOverride = async () => {
        const token = localStorage.getItem("access_token");
        if (!token || !overrideReason.trim()) return;
        setOverrideSaving(true);
        try {
            const resp = await setForecastOverride(token, {
                urgency_override: overrideValue === "NONE" ? null : overrideValue,
                reason: overrideReason.trim(),
            });
            setOverrideOpen(false);
            setToast({
                type: "success",
                message: resp.override_active
                    ? `Urgency override set to ${resp.urgency_override}.`
                    : "Urgency override cleared.",
            });
            await loadAll();
        } catch (err) {
            setToast({
                type: "error",
                message: err instanceof Error ? err.message : "Failed to update urgency override.",
            });
        } finally {
            setOverrideSaving(false);
        }
    };

    if (!isAdmin) {
        return (
            <div className="min-h-screen bg-white text-slate-900">
                <div className="mx-auto max-w-3xl px-6 py-16">
                    <Link
                        to="/"
                        className="mb-6 inline-flex items-center gap-1.5 text-sm font-medium text-blue-700 hover:text-blue-800"
                    >
                        <ArrowLeft className="h-4 w-4" />
                        Back to Dashboard
                    </Link>
                    <div className="rounded-xl border border-amber-200 bg-amber-50 p-8 text-center shadow-sm">
                        <ShieldAlert className="mx-auto h-10 w-10 text-amber-700" />
                        <h1 className="mt-4 text-xl font-bold text-slate-900">
                            Admin access required
                        </h1>
                        <p className="mt-2 text-sm text-slate-600">
                            System settings, business rules, audit logs, and user role management are restricted to administrators.
                        </p>
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-white text-slate-900">
            <div className="mx-auto max-w-7xl px-6 py-8">
                {/* Header */}
                <div className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-6">
                    <div>
                        <Link
                            to="/"
                            className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-blue-700 hover:text-blue-800"
                        >
                            <ArrowLeft className="h-4 w-4" />
                            Back to Dashboard
                        </Link>
                        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                            Admin Settings & Governance
                        </h1>
                        <p className="mt-1 text-sm text-slate-500">
                            Manage optimizer assumptions, urgency overrides, audit trails, system diagnostics, and user roles.
                        </p>
                    </div>

                    <button
                        type="button"
                        onClick={() => void loadAll()}
                        disabled={loading}
                        className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-blue-800 disabled:opacity-60"
                    >
                        <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
                        Refresh
                    </button>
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

                {/* Urgency Override Card */}
                {forecast && (
                    <div className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-blue-200 bg-blue-50/50 px-5 py-4">
                        <div className="flex flex-wrap items-center gap-3 text-sm">
                            <SlidersHorizontal className="h-4 w-4 text-blue-700" />
                            <span className="font-semibold text-slate-800">Urgency Override:</span>
                            <span
                                className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-bold ${
                                    forecast.effective_status === "URGENT"
                                        ? "bg-red-100 text-red-800"
                                        : forecast.effective_status === "WATCH"
                                          ? "bg-amber-100 text-amber-800"
                                          : "bg-emerald-100 text-emerald-800"
                                }`}
                            >
                                {forecast.override_active
                                    ? `Override: ${forecast.effective_status}`
                                    : `None (Forecast: ${forecast.forecast_status})`}
                            </span>
                            {forecast.override_active && forecast.override_reason && (
                                <span className="text-xs text-slate-600">
                                    Reason: <strong>{forecast.override_reason}</strong>
                                </span>
                            )}
                        </div>
                        <button
                            type="button"
                            onClick={() => {
                                setOverrideValue(
                                    forecast.override_active &&
                                        (forecast.effective_status === "URGENT" ||
                                            forecast.effective_status === "WATCH" ||
                                            forecast.effective_status === "HEALTHY")
                                        ? forecast.effective_status
                                        : "NONE"
                                );
                                setOverrideReason("");
                                setOverrideOpen(true);
                            }}
                            className="rounded-lg border border-blue-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-50"
                        >
                            Set / Clear Override
                        </button>
                    </div>
                )}

                {/* Tabs */}
                <div className="mb-6 flex flex-wrap gap-2 border-b border-slate-200">
                    {[
                        { id: "rules" as const, label: "Business Rules", icon: SlidersHorizontal },
                        { id: "audit" as const, label: "Audit Log", icon: FileText },
                        { id: "system" as const, label: "System Info", icon: Database },
                        { id: "users" as const, label: "Users", icon: Users },
                    ].map(({ id, label, icon: Icon }) => (
                        <button
                            key={id}
                            type="button"
                            onClick={() => setActiveTab(id)}
                            className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors ${
                                activeTab === id
                                    ? "border-blue-700 text-blue-700"
                                    : "border-transparent text-slate-500 hover:text-slate-800"
                            }`}
                        >
                            <Icon className="h-4 w-4" />
                            {label}
                        </button>
                    ))}
                </div>

                {loading && (
                    <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500 shadow-sm">
                        Loading settings...
                    </div>
                )}

                {!loading && error && (
                    <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-red-900">
                        <div className="flex items-center gap-2 font-semibold">
                            <AlertCircle className="h-5 w-5 text-red-700" />
                            Could not load settings
                        </div>
                        <p className="mt-2 text-sm text-red-800">{error}</p>
                        <button
                            type="button"
                            onClick={() => void loadAll()}
                            className="mt-4 rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800"
                        >
                            Try Again
                        </button>
                    </div>
                )}

                {!loading && !error && activeTab === "rules" && (
                    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
                        <table className="w-full min-w-[900px] border-collapse text-left text-sm">
                            <thead>
                                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-600">
                                    <th className="px-4 py-3">Key</th>
                                    <th className="px-4 py-3">Value</th>
                                    <th className="px-4 py-3">Default</th>
                                    <th className="px-4 py-3">Source</th>
                                    <th className="px-4 py-3">Spec Reference</th>
                                    <th className="px-4 py-3">Last Updated</th>
                                    <th className="px-4 py-3">Action</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200">
                                {rules.map((r) => (
                                    <tr key={r.key} className="hover:bg-slate-50/70">
                                        <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                                            {r.key}
                                        </td>
                                        <td className="px-4 py-3 font-mono text-xs text-blue-800">
                                            {formatRuleValue(r.value)}
                                        </td>
                                        <td className="px-4 py-3 font-mono text-xs text-slate-500">
                                            {formatRuleValue(r.default)}
                                        </td>
                                        <td className="px-4 py-3">
                                            <span
                                                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                                                    r.source === "locked"
                                                        ? "bg-slate-100 text-slate-700"
                                                        : "bg-blue-50 text-blue-700 border border-blue-200"
                                                }`}
                                            >
                                                {r.source === "locked" && <Lock className="h-3 w-3" />}
                                                {r.source === "locked" ? "Locked" : "Assumption"}
                                            </span>
                                        </td>
                                        <td className="px-4 py-3 text-xs text-slate-600">
                                            {r.spec_reference}
                                        </td>
                                        <td className="px-4 py-3 text-xs text-slate-500">
                                            {r.updated_by ? (
                                                <span>
                                                    {r.updated_by} · {formatDateTime(r.updated_at)}
                                                </span>
                                            ) : (
                                                "Default"
                                            )}
                                        </td>
                                        <td className="px-4 py-3">
                                            {r.editable ? (
                                                <button
                                                    type="button"
                                                    onClick={() => openRuleEdit(r)}
                                                    className="inline-flex items-center gap-1 rounded-md bg-blue-700 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
                                                >
                                                    <Pencil className="h-3 w-3" />
                                                    Edit
                                                </button>
                                            ) : (
                                                <span className="inline-flex items-center gap-1 text-xs text-slate-400">
                                                    <Lock className="h-3.5 w-3.5" />
                                                    Read-only
                                                </span>
                                            )}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}

                {!loading && !error && activeTab === "audit" && (
                    <div className="space-y-4">
                        <div className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                            <div>
                                <label className="block text-xs font-semibold text-slate-600">Action</label>
                                <select
                                    value={auditAction}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditAction(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800"
                                >
                                    {AUDIT_ACTION_OPTIONS.map((a) => (
                                        <option key={a} value={a}>
                                            {a || "All actions"}
                                        </option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="block text-xs font-semibold text-slate-600">User</label>
                                <select
                                    value={auditUserId}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditUserId(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800"
                                >
                                    <option value="">All users</option>
                                    {users.map((u) => (
                                        <option key={u.id} value={String(u.id)}>
                                            {u.email || u.username}
                                        </option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="block text-xs font-semibold text-slate-600">From</label>
                                <input
                                    type="date"
                                    value={auditFrom}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditFrom(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800"
                                />
                            </div>
                            <div>
                                <label className="block text-xs font-semibold text-slate-600">To</label>
                                <input
                                    type="date"
                                    value={auditTo}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditTo(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800"
                                />
                            </div>
                            <button
                                type="button"
                                onClick={() => {
                                    setAuditAction("");
                                    setAuditUserId("");
                                    setAuditFrom("");
                                    setAuditTo("");
                                    setAuditOffset(0);
                                }}
                                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                            >
                                Clear filters
                            </button>
                        </div>

                        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
                            <table className="w-full min-w-[900px] border-collapse text-left text-sm">
                                <thead>
                                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-600">
                                        <th className="w-10 px-3 py-3" />
                                        <th className="px-4 py-3">Timestamp</th>
                                        <th className="px-4 py-3">User</th>
                                        <th className="px-4 py-3">Action</th>
                                        <th className="px-4 py-3">Entity</th>
                                        <th className="px-4 py-3">Transition</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-200">
                                    {(auditData?.items || []).map((entry: AuditLogEntry) => {
                                        const isExp = Boolean(expandedAudits[entry.id]);
                                        return (
                                            <Fragment key={entry.id}>
                                                <tr
                                                    onClick={() =>
                                                        setExpandedAudits((p) => ({
                                                            ...p,
                                                            [entry.id]: !p[entry.id],
                                                        }))
                                                    }
                                                    className="cursor-pointer hover:bg-blue-50/40"
                                                >
                                                    <td className="px-3 py-3 text-slate-500">
                                                        {isExp ? (
                                                            <ChevronDown className="h-4 w-4 text-blue-700" />
                                                        ) : (
                                                            <ChevronRight className="h-4 w-4" />
                                                        )}
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-slate-600 tabular-nums">
                                                        {formatDateTime(entry.created_at)}
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-slate-800">
                                                        {entry.user_email || `User #${entry.user_id ?? "—"}`}
                                                    </td>
                                                    <td className="px-4 py-3">
                                                        <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-xs font-semibold text-blue-800">
                                                            {entry.action}
                                                        </span>
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-slate-700">
                                                        {entry.entity_type} {entry.entity_id ? `#${entry.entity_id}` : ""}
                                                    </td>
                                                    <td className="px-4 py-3 font-mono text-xs text-slate-600">
                                                        {entry.old_status != null || entry.new_status != null
                                                            ? `${String(entry.old_status ?? "null")} → ${String(entry.new_status ?? "null")}`
                                                            : "—"}
                                                    </td>
                                                </tr>
                                                {isExp && (
                                                    <tr className="bg-slate-50">
                                                        <td colSpan={6} className="px-8 py-3">
                                                            <div className="text-xs font-semibold text-slate-500">
                                                                Payload Summary
                                                            </div>
                                                            <pre className="mt-1 overflow-x-auto rounded-lg border border-slate-200 bg-white p-3 font-mono text-xs text-slate-800">
                                                                {entry.payload_summary || "{}"}
                                                            </pre>
                                                        </td>
                                                    </tr>
                                                )}
                                            </Fragment>
                                        );
                                    })}
                                    {(!auditData || auditData.items.length === 0) && (
                                        <tr>
                                            <td colSpan={6} className="px-4 py-8 text-center text-sm text-slate-500">
                                                No audit log entries match the selected filters.
                                            </td>
                                        </tr>
                                    )}
                                </tbody>
                            </table>
                        </div>

                        {auditData && auditData.total > 0 && (
                            <div className="flex items-center justify-between text-xs text-slate-600">
                                <span>
                                    Showing {auditOffset + 1}–
                                    {Math.min(auditOffset + auditLimit, auditData.total)} of {auditData.total}
                                </span>
                                <div className="flex gap-2">
                                    <button
                                        type="button"
                                        disabled={auditOffset === 0}
                                        onClick={() => setAuditOffset((o) => Math.max(0, o - auditLimit))}
                                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium hover:bg-slate-50 disabled:opacity-50"
                                    >
                                        Previous
                                    </button>
                                    <button
                                        type="button"
                                        disabled={auditOffset + auditLimit >= auditData.total}
                                        onClick={() => setAuditOffset((o) => o + auditLimit)}
                                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium hover:bg-slate-50 disabled:opacity-50"
                                    >
                                        Next
                                    </button>
                                </div>
                            </div>
                        )}
                    </div>
                )}

                {!loading && !error && activeTab === "system" && systemInfo && (
                    <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
                        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-500">
                                Business Date & Schema
                                <Activity className="h-4 w-4 text-blue-700" />
                            </div>
                            <div className="mt-3 text-2xl font-bold text-slate-900">
                                {systemInfo.business_as_of_date}
                            </div>
                            <div className="mt-1 text-xs text-slate-600">
                                Source: <span className="font-mono">{systemInfo.business_as_of_source}</span>
                            </div>
                            <div className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-600">
                                Alembic head: <strong className="font-mono text-slate-900">{systemInfo.alembic_head || "—"}</strong>
                            </div>
                            <div className="mt-1 text-xs text-slate-600">
                                Embeddings: <span className="font-mono">{systemInfo.ai_models.embedding_model}</span>
                            </div>
                            <div className="mt-1 text-xs text-slate-600">
                                LLM: <span className="font-mono">{systemInfo.ai_models.llm_model}</span>
                            </div>
                        </div>

                        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-500">
                                Data Counts
                                <Database className="h-4 w-4 text-blue-700" />
                            </div>
                            <div className="mt-3 grid grid-cols-3 gap-3">
                                <div>
                                    <div className="text-xs text-slate-500">Invoices</div>
                                    <div className="text-xl font-bold text-slate-900">{systemInfo.counts.invoices}</div>
                                </div>
                                <div>
                                    <div className="text-xs text-slate-500">Open</div>
                                    <div className="text-xl font-bold text-blue-700">{systemInfo.counts.open_invoices}</div>
                                </div>
                                <div>
                                    <div className="text-xs text-slate-500">Buyers</div>
                                    <div className="text-xl font-bold text-slate-900">{systemInfo.counts.buyers}</div>
                                </div>
                            </div>
                            <div className="mt-4 border-t border-slate-100 pt-3">
                                <div className="text-xs font-semibold text-slate-500">Discount Offers by Status</div>
                                <div className="mt-2 flex flex-wrap gap-2">
                                    {Object.entries(systemInfo.counts.discount_offers_by_status).map(([st, cnt]) => (
                                        <span
                                            key={st}
                                            className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700"
                                        >
                                            {st}: <strong>{cnt}</strong>
                                        </span>
                                    ))}
                                </div>
                            </div>
                        </div>

                        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm md:col-span-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <h3 className="text-sm font-semibold text-slate-900">
                                    Models & Validation Caveats
                                </h3>
                                <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                                    preliminary, in-sample caveats
                                </span>
                            </div>
                            <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
                                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 text-xs text-slate-700">
                                    <div className="font-semibold text-slate-900">
                                        Payment Risk ({systemInfo.payment_model.model_id} · {systemInfo.payment_model.version})
                                    </div>
                                    <div className="mt-2 flex flex-wrap gap-4">
                                        <span>Threshold: <strong>{systemInfo.payment_model.threshold}</strong></span>
                                        <span>ROC-AUC: <strong>{systemInfo.payment_model.test_metrics.roc_auc?.toFixed(3) ?? "—"}</strong></span>
                                        <span>Brier: <strong>{systemInfo.payment_model.test_metrics.brier?.toFixed(3) ?? "—"}</strong></span>
                                        <span>Recall: <strong>{systemInfo.payment_model.test_metrics.recall?.toFixed(3) ?? "—"}</strong></span>
                                    </div>
                                    <div className="mt-2 text-slate-500">{systemInfo.payment_model.metrics_label}</div>
                                </div>
                                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 text-xs text-slate-700">
                                    <div className="font-semibold text-slate-900">
                                        Cash Forecast ({systemInfo.forecast_model.model_version})
                                    </div>
                                    <p className="mt-2 leading-relaxed text-slate-600">
                                        {systemInfo.forecast_model.accuracy_note}
                                    </p>
                                </div>
                            </div>
                        </div>
                    </div>
                )}

                {!loading && !error && activeTab === "users" && (
                    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
                        <table className="w-full min-w-[700px] border-collapse text-left text-sm">
                            <thead>
                                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-600">
                                    <th className="px-4 py-3">ID</th>
                                    <th className="px-4 py-3">Username</th>
                                    <th className="px-4 py-3">Email</th>
                                    <th className="px-4 py-3">Role</th>
                                    <th className="px-4 py-3">Active</th>
                                    <th className="px-4 py-3">Created</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200">
                                {users.map((u) => {
                                    const isSelf = u.username === currentUsername;
                                    return (
                                        <tr key={u.id} className="hover:bg-slate-50/70">
                                            <td className="px-4 py-3 text-xs text-slate-500">#{u.id}</td>
                                            <td className="px-4 py-3 font-medium text-slate-900">
                                                {u.username}
                                                {isSelf && (
                                                    <span className="ml-2 rounded bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700">
                                                        You
                                                    </span>
                                                )}
                                            </td>
                                            <td className="px-4 py-3 text-xs text-slate-600">{u.email || "—"}</td>
                                            <td className="px-4 py-3">
                                                <select
                                                    disabled={isSelf}
                                                    value={u.role}
                                                    onChange={(e) => {
                                                        const nextRole = e.target.value as
                                                            | "admin"
                                                            | "finance_manager"
                                                            | "analyst";
                                                        if (nextRole !== u.role) {
                                                            setRoleTarget({ user: u, newRole: nextRole });
                                                            setRoleReason("");
                                                        }
                                                    }}
                                                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400"
                                                >
                                                    <option value="admin">admin</option>
                                                    <option value="finance_manager">finance_manager</option>
                                                    <option value="analyst">analyst</option>
                                                </select>
                                            </td>
                                            <td className="px-4 py-3">
                                                <span
                                                    className={`inline-flex rounded-full px-2 py-0.5 text-xs font-semibold ${
                                                        u.is_active
                                                            ? "bg-emerald-100 text-emerald-800"
                                                            : "bg-slate-100 text-slate-600"
                                                    }`}
                                                >
                                                    {u.is_active ? "Active" : "Inactive"}
                                                </span>
                                            </td>
                                            <td className="px-4 py-3 text-xs text-slate-500">
                                                {formatDateTime(u.created_at)}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>

            {/* Edit Assumption Modal */}
            {editRule && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
                    <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-slate-900">
                            Edit Assumption — <span className="font-mono text-blue-700">{editRule.key}</span>
                        </h3>
                        <p className="mt-1 text-xs text-slate-500">
                            Default: <span className="font-mono">{formatRuleValue(editRule.default)}</span> · {editRule.spec_reference}
                        </p>

                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
                                Value
                            </label>
                            {editRule.key === "forecast.include_pipeline" ? (
                                <select
                                    value={editBoolValue ? "true" : "false"}
                                    onChange={(e) => setEditBoolValue(e.target.value === "true")}
                                    className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                                >
                                    <option value="true">true</option>
                                    <option value="false">false</option>
                                </select>
                            ) : (
                                <input
                                    type="number"
                                    step="0.001"
                                    value={editValue}
                                    onChange={(e) => setEditValue(e.target.value)}
                                    className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                                />
                            )}
                        </div>

                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
                                Reason (required)
                            </label>
                            <textarea
                                value={editReason}
                                onChange={(e) => setEditReason(e.target.value)}
                                rows={3}
                                placeholder="Explain why this assumption is being changed..."
                                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                            />
                        </div>

                        <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
                            <button
                                type="button"
                                disabled={editSaving || !editReason.trim()}
                                onClick={() => void submitRuleUpdate(true)}
                                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                            >
                                <RotateCcw className="h-3.5 w-3.5" />
                                Reset to default
                            </button>
                            <div className="flex gap-2">
                                <button
                                    type="button"
                                    onClick={() => setEditRule(null)}
                                    className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                                >
                                    Cancel
                                </button>
                                <button
                                    type="button"
                                    disabled={editSaving || !editReason.trim()}
                                    onClick={() => void submitRuleUpdate(false)}
                                    className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
                                >
                                    {editSaving ? "Saving..." : "Save"}
                                </button>
                            </div>
                        </div>
                    </div>
                </div>
            )}

            {/* Confirm User Role Modal */}
            {roleTarget && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
                    <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-slate-900">
                            Confirm Role Change — {roleTarget.user.username}
                        </h3>
                        <p className="mt-1 text-sm text-slate-600">
                            Change role from <strong>{roleTarget.user.role}</strong> to{" "}
                            <strong>{roleTarget.newRole}</strong>.
                        </p>
                        <textarea
                            value={roleReason}
                            onChange={(e) => setRoleReason(e.target.value)}
                            rows={3}
                            placeholder="Reason for role change (required for audit log)..."
                            className="mt-4 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                        />
                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => setRoleTarget(null)}
                                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                            >
                                Cancel
                            </button>
                            <button
                                type="button"
                                disabled={roleSaving || !roleReason.trim()}
                                onClick={() => void submitRoleChange()}
                                className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
                            >
                                {roleSaving ? "Saving..." : "Confirm Change"}
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {/* Urgency Override Modal */}
            {overrideOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
                    <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-slate-900">
                            Set Manual Urgency Override
                        </h3>
                        <p className="mt-1 text-xs text-slate-500">
                            Recorded to the audit log. Choose None to revert to the forecast status.
                        </p>
                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
                                Override Status
                            </label>
                            <select
                                value={overrideValue}
                                onChange={(e) =>
                                    setOverrideValue(
                                        e.target.value as "NONE" | "URGENT" | "WATCH" | "HEALTHY"
                                    )
                                }
                                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                            >
                                <option value="NONE">None (use forecast)</option>
                                <option value="URGENT">URGENT</option>
                                <option value="WATCH">WATCH</option>
                                <option value="HEALTHY">HEALTHY</option>
                            </select>
                        </div>
                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600">
                                Reason (required)
                            </label>
                            <textarea
                                value={overrideReason}
                                onChange={(e) => setOverrideReason(e.target.value)}
                                rows={3}
                                placeholder="e.g., Simulated stress test or treasury directive..."
                                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                            />
                        </div>
                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => setOverrideOpen(false)}
                                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                            >
                                Cancel
                            </button>
                            <button
                                type="button"
                                disabled={overrideSaving || !overrideReason.trim()}
                                onClick={() => void submitOverride()}
                                className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
                            >
                                {overrideSaving ? "Saving..." : "Save Override"}
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
