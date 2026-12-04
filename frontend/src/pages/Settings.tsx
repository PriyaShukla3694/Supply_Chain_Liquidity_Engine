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
    Trash2,
    UserPlus,
    Users,
    X,
} from "lucide-react";
import {
    createSettingsUser,
    deleteSettingsUser,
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
    "USER_CREATED",
    "USER_REMOVED",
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

    // Add user modal
    const [addUserOpen, setAddUserOpen] = useState(false);
    const [newUsername, setNewUsername] = useState("");
    const [newEmail, setNewEmail] = useState("");
    const [newPassword, setNewPassword] = useState("");
    const [newUserRole, setNewUserRole] = useState<"admin" | "finance_manager" | "analyst">("analyst");
    const [addUserSaving, setAddUserSaving] = useState(false);

    // Remove user modal
    const [removeTarget, setRemoveTarget] = useState<SettingsUserItem | null>(null);
    const [removeReason, setRemoveReason] = useState("");
    const [removeSaving, setRemoveSaving] = useState(false);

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

    const submitCreateUser = async () => {
        const token = localStorage.getItem("access_token");
        if (!token) return;
        if (newUsername.trim().length < 2) {
            setToast({ type: "error", message: "Username must be at least 2 characters." });
            return;
        }
        if (newPassword.length < 6) {
            setToast({ type: "error", message: "Password must be at least 6 characters." });
            return;
        }

        setAddUserSaving(true);
        try {
            const created = await createSettingsUser(token, {
                username: newUsername.trim(),
                email: newEmail.trim() || null,
                password: newPassword,
                role: newUserRole,
            });
            setAddUserOpen(false);
            setNewUsername("");
            setNewEmail("");
            setNewPassword("");
            setNewUserRole("analyst");
            setToast({
                type: "success",
                message: `Added user ${created.username} (${created.role}).`,
            });
            await loadAll();
        } catch (err) {
            setToast({
                type: "error",
                message: err instanceof Error ? err.message : "Failed to create user.",
            });
        } finally {
            setAddUserSaving(false);
        }
    };

    const submitRemoveUser = async () => {
        if (!removeTarget) return;
        const token = localStorage.getItem("access_token");
        if (!token) return;

        setRemoveSaving(true);
        try {
            await deleteSettingsUser(token, removeTarget.id, removeReason);
            setToast({
                type: "success",
                message: `Removed user ${removeTarget.username}.`,
            });
            setRemoveTarget(null);
            setRemoveReason("");
            await loadAll();
        } catch (err) {
            setToast({
                type: "error",
                message: err instanceof Error ? err.message : "Failed to remove user.",
            });
        } finally {
            setRemoveSaving(false);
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
            <div className="min-h-screen bg-slate-950 text-slate-100">
                <div className="mx-auto max-w-3xl px-6 py-16">
                    <Link
                        to="/"
                        className="mb-6 inline-flex items-center gap-1.5 text-sm font-medium text-blue-400 hover:text-blue-300"
                    >
                        <ArrowLeft className="h-4 w-4" />
                        Back to Dashboard
                    </Link>
                    <div className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-8 text-center">
                        <ShieldAlert className="mx-auto h-10 w-10 text-amber-400" />
                        <h1 className="mt-4 text-xl font-bold text-white">
                            Admin access required
                        </h1>
                        <p className="mt-2 text-sm text-slate-300">
                            System settings, business rules, audit logs, and user role management are restricted to administrators.
                        </p>
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-slate-950 text-slate-100">
            <div className="mx-auto max-w-7xl px-6 py-8">
                {/* Header */}
                <div className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-6">
                    <div>
                        <Link
                            to="/"
                            className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-blue-400 hover:text-blue-300"
                        >
                            <ArrowLeft className="h-4 w-4" />
                            Back to Dashboard
                        </Link>
                        <h1 className="text-2xl font-bold tracking-tight text-white">
                            Admin Settings & Governance
                        </h1>
                        <p className="mt-1 text-sm text-slate-400">
                            Manage optimizer assumptions, urgency overrides, audit trails, system diagnostics, and user roles.
                        </p>
                    </div>

                    <button
                        type="button"
                        onClick={() => void loadAll()}
                        disabled={loading}
                        className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-blue-500 disabled:opacity-60"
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
                            type="button"
                            onClick={() => setToast(null)}
                            className="ml-4 rounded p-1 hover:bg-white/10"
                            aria-label="Dismiss notification"
                        >
                            <X className="h-4 w-4" />
                        </button>
                    </div>
                )}

                {/* Urgency Override Card */}
                {forecast && (
                    <div className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-blue-500/25 bg-blue-500/[0.06] px-5 py-4">
                        <div className="flex flex-wrap items-center gap-3 text-sm">
                            <SlidersHorizontal className="h-4 w-4 text-blue-400" />
                            <span className="font-semibold text-slate-200">Urgency Override:</span>
                            <span
                                className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-bold ${
                                    forecast.effective_status === "URGENT"
                                        ? "bg-red-500/15 text-red-300"
                                        : forecast.effective_status === "WATCH"
                                          ? "bg-amber-500/15 text-amber-300"
                                          : "bg-emerald-500/15 text-emerald-300"
                                }`}
                            >
                                {forecast.override_active
                                    ? `Override: ${forecast.effective_status}`
                                    : `None (Forecast: ${forecast.forecast_status})`}
                            </span>
                            {forecast.override_active && forecast.override_reason && (
                                <span className="text-xs text-slate-300">
                                    Reason: <strong className="text-white">{forecast.override_reason}</strong>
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
                            className="rounded-xl border border-blue-500/30 bg-blue-500/10 px-3.5 py-1.5 text-xs font-semibold text-blue-300 hover:bg-blue-500/20"
                        >
                            Set / Clear Override
                        </button>
                    </div>
                )}

                {/* Tabs */}
                <div className="mb-6 flex flex-wrap gap-2 border-b border-slate-800">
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
                                    ? "border-blue-400 text-blue-400"
                                    : "border-transparent text-slate-400 hover:text-slate-200"
                            }`}
                        >
                            <Icon className="h-4 w-4" />
                            {label}
                        </button>
                    ))}
                </div>

                {loading && (
                    <div className="rounded-2xl border border-slate-800 bg-slate-900 p-10 text-center text-sm text-slate-400">
                        Loading settings...
                    </div>
                )}

                {!loading && error && (
                    <div className="rounded-2xl border border-red-500/30 bg-red-500/10 p-6 text-red-200">
                        <div className="flex items-center gap-2 font-semibold">
                            <AlertCircle className="h-5 w-5 text-red-400" />
                            Could not load settings
                        </div>
                        <p className="mt-2 text-sm text-red-300">{error}</p>
                        <button
                            type="button"
                            onClick={() => void loadAll()}
                            className="mt-4 rounded-xl bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-500"
                        >
                            Try Again
                        </button>
                    </div>
                )}

                {!loading && !error && activeTab === "rules" && (
                    <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900">
                        <table className="w-full min-w-[900px] border-collapse text-left text-sm">
                            <thead>
                                <tr className="border-b border-slate-800 bg-slate-950/60 text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    <th className="px-4 py-3">Key</th>
                                    <th className="px-4 py-3">Value</th>
                                    <th className="px-4 py-3">Default</th>
                                    <th className="px-4 py-3">Source</th>
                                    <th className="px-4 py-3">Spec Reference</th>
                                    <th className="px-4 py-3">Last Updated</th>
                                    <th className="px-4 py-3">Action</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800">
                                {rules.map((r) => (
                                    <tr key={r.key} className="hover:bg-slate-800/40">
                                        <td className="px-4 py-3 font-mono text-xs font-semibold text-slate-100">
                                            {r.key}
                                        </td>
                                        <td className="px-4 py-3 font-mono text-xs text-blue-400">
                                            {formatRuleValue(r.value)}
                                        </td>
                                        <td className="px-4 py-3 font-mono text-xs text-slate-400">
                                            {formatRuleValue(r.default)}
                                        </td>
                                        <td className="px-4 py-3">
                                            <span
                                                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                                                    r.source === "locked"
                                                        ? "bg-slate-800 text-slate-300"
                                                        : "border border-blue-500/30 bg-blue-500/10 text-blue-300"
                                                }`}
                                            >
                                                {r.source === "locked" && <Lock className="h-3 w-3" />}
                                                {r.source === "locked" ? "Locked" : "Assumption"}
                                            </span>
                                        </td>
                                        <td className="px-4 py-3 text-xs text-slate-300">
                                            {r.spec_reference}
                                        </td>
                                        <td className="px-4 py-3 text-xs text-slate-400">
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
                                                    className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-500"
                                                >
                                                    <Pencil className="h-3 w-3" />
                                                    Edit
                                                </button>
                                            ) : (
                                                <span className="inline-flex items-center gap-1 text-xs text-slate-500">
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
                        <div className="flex flex-wrap items-end gap-3 rounded-2xl border border-slate-800 bg-slate-900 p-4">
                            <div>
                                <label className="block text-xs font-semibold text-slate-400">Action</label>
                                <select
                                    value={auditAction}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditAction(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
                                >
                                    {AUDIT_ACTION_OPTIONS.map((a) => (
                                        <option key={a} value={a}>
                                            {a || "All actions"}
                                        </option>
                                    ))}
                                </select>
                            </div>
                            <div>
                                <label className="block text-xs font-semibold text-slate-400">User</label>
                                <select
                                    value={auditUserId}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditUserId(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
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
                                <label className="block text-xs font-semibold text-slate-400">From</label>
                                <input
                                    type="date"
                                    value={auditFrom}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditFrom(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
                                />
                            </div>
                            <div>
                                <label className="block text-xs font-semibold text-slate-400">To</label>
                                <input
                                    type="date"
                                    value={auditTo}
                                    onChange={(e) => {
                                        setAuditOffset(0);
                                        setAuditTo(e.target.value);
                                    }}
                                    className="mt-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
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
                                className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
                            >
                                Clear filters
                            </button>
                        </div>

                        <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900">
                            <table className="w-full min-w-[900px] border-collapse text-left text-sm">
                                <thead>
                                    <tr className="border-b border-slate-800 bg-slate-950/60 text-xs font-semibold uppercase tracking-wider text-slate-400">
                                        <th className="w-10 px-3 py-3" />
                                        <th className="px-4 py-3">Timestamp</th>
                                        <th className="px-4 py-3">User</th>
                                        <th className="px-4 py-3">Action</th>
                                        <th className="px-4 py-3">Entity</th>
                                        <th className="px-4 py-3">Transition</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-800">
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
                                                    className="cursor-pointer hover:bg-slate-800/40"
                                                >
                                                    <td className="px-3 py-3 text-slate-400">
                                                        {isExp ? (
                                                            <ChevronDown className="h-4 w-4 text-blue-400" />
                                                        ) : (
                                                            <ChevronRight className="h-4 w-4" />
                                                        )}
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-slate-400 tabular-nums">
                                                        {formatDateTime(entry.created_at)}
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-slate-200">
                                                        {entry.user_email || `User #${entry.user_id ?? "—"}`}
                                                    </td>
                                                    <td className="px-4 py-3">
                                                        <span className="rounded border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 font-mono text-xs font-semibold text-blue-300">
                                                            {entry.action}
                                                        </span>
                                                    </td>
                                                    <td className="px-4 py-3 text-xs text-slate-300">
                                                        {entry.entity_type} {entry.entity_id ? `#${entry.entity_id}` : ""}
                                                    </td>
                                                    <td className="px-4 py-3 font-mono text-xs text-slate-400">
                                                        {entry.old_status != null || entry.new_status != null
                                                            ? `${String(entry.old_status ?? "null")} → ${String(entry.new_status ?? "null")}`
                                                            : "—"}
                                                    </td>
                                                </tr>
                                                {isExp && (
                                                    <tr className="bg-slate-950/60">
                                                        <td colSpan={6} className="px-8 py-3">
                                                            <div className="text-xs font-semibold text-slate-400">
                                                                Payload Summary
                                                            </div>
                                                            <pre className="mt-1 overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs text-slate-200">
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
                                            <td colSpan={6} className="px-4 py-8 text-center text-sm text-slate-400">
                                                No audit log entries match the selected filters.
                                            </td>
                                        </tr>
                                    )}
                                </tbody>
                            </table>
                        </div>

                        {auditData && auditData.total > 0 && (
                            <div className="flex items-center justify-between text-xs text-slate-400">
                                <span>
                                    Showing {auditOffset + 1}–
                                    {Math.min(auditOffset + auditLimit, auditData.total)} of {auditData.total}
                                </span>
                                <div className="flex gap-2">
                                    <button
                                        type="button"
                                        disabled={auditOffset === 0}
                                        onClick={() => setAuditOffset((o) => Math.max(0, o - auditLimit))}
                                        className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                                    >
                                        Previous
                                    </button>
                                    <button
                                        type="button"
                                        disabled={auditOffset + auditLimit >= auditData.total}
                                        onClick={() => setAuditOffset((o) => o + auditLimit)}
                                        className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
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
                        <div className="rounded-2xl border border-slate-800 bg-slate-900 p-5">
                            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                                Business Date & Schema
                                <Activity className="h-4 w-4 text-blue-400" />
                            </div>
                            <div className="mt-3 text-2xl font-bold text-white">
                                {systemInfo.business_as_of_date}
                            </div>
                            <div className="mt-1 text-xs text-slate-400">
                                Source: <span className="font-mono text-slate-200">{systemInfo.business_as_of_source}</span>
                            </div>
                            <div className="mt-4 border-t border-slate-800 pt-3 text-xs text-slate-400">
                                Alembic head: <strong className="font-mono text-slate-100">{systemInfo.alembic_head || "—"}</strong>
                            </div>
                            <div className="mt-1 text-xs text-slate-400">
                                Embeddings: <span className="font-mono text-slate-200">{systemInfo.ai_models.embedding_model}</span>
                            </div>
                            <div className="mt-1 text-xs text-slate-400">
                                LLM: <span className="font-mono text-slate-200">{systemInfo.ai_models.llm_model}</span>
                            </div>
                        </div>

                        <div className="rounded-2xl border border-slate-800 bg-slate-900 p-5">
                            <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
                                Data Counts
                                <Database className="h-4 w-4 text-blue-400" />
                            </div>
                            <div className="mt-3 grid grid-cols-3 gap-3">
                                <div>
                                    <div className="text-xs text-slate-400">Invoices</div>
                                    <div className="text-xl font-bold text-white">{systemInfo.counts.invoices}</div>
                                </div>
                                <div>
                                    <div className="text-xs text-slate-400">Open</div>
                                    <div className="text-xl font-bold text-blue-400">{systemInfo.counts.open_invoices}</div>
                                </div>
                                <div>
                                    <div className="text-xs text-slate-400">Buyers</div>
                                    <div className="text-xl font-bold text-white">{systemInfo.counts.buyers}</div>
                                </div>
                            </div>
                            <div className="mt-4 border-t border-slate-800 pt-3">
                                <div className="text-xs font-semibold text-slate-400">Discount Offers by Status</div>
                                <div className="mt-2 flex flex-wrap gap-2">
                                    {Object.entries(systemInfo.counts.discount_offers_by_status).map(([st, cnt]) => (
                                        <span
                                            key={st}
                                            className="rounded-md border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs font-medium text-slate-200"
                                        >
                                            {st}: <strong className="text-white">{cnt}</strong>
                                        </span>
                                    ))}
                                </div>
                            </div>
                        </div>

                        <div className="rounded-2xl border border-slate-800 bg-slate-900 p-5 md:col-span-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <h3 className="text-sm font-semibold text-white">
                                    Models & Validation Caveats
                                </h3>
                                <span className="rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-xs font-semibold text-amber-300">
                                    preliminary, in-sample caveats
                                </span>
                            </div>
                            <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
                                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 text-xs text-slate-300">
                                    <div className="font-semibold text-white">
                                        Payment Risk ({systemInfo.payment_model.model_id} · {systemInfo.payment_model.version})
                                    </div>
                                    <div className="mt-2 flex flex-wrap gap-4">
                                        <span>Threshold: <strong className="text-white">{systemInfo.payment_model.threshold}</strong></span>
                                        <span>ROC-AUC: <strong className="text-white">{systemInfo.payment_model.test_metrics.roc_auc?.toFixed(3) ?? "—"}</strong></span>
                                        <span>Brier: <strong className="text-white">{systemInfo.payment_model.test_metrics.brier?.toFixed(3) ?? "—"}</strong></span>
                                        <span>Recall: <strong className="text-white">{systemInfo.payment_model.test_metrics.recall?.toFixed(3) ?? "—"}</strong></span>
                                    </div>
                                    <div className="mt-2 text-slate-400">{systemInfo.payment_model.metrics_label}</div>
                                </div>
                                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 text-xs text-slate-300">
                                    <div className="font-semibold text-white">
                                        Cash Forecast ({systemInfo.forecast_model.model_version})
                                    </div>
                                    <p className="mt-2 leading-relaxed text-slate-400">
                                        {systemInfo.forecast_model.accuracy_note}
                                    </p>
                                </div>
                            </div>
                        </div>
                    </div>
                )}

                {!loading && !error && activeTab === "users" && (
                    <div className="space-y-4">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                            <p className="text-xs text-slate-400">
                                Manage company users, roles, and account access.
                            </p>
                            <button
                                type="button"
                                onClick={() => {
                                    setNewUsername("");
                                    setNewEmail("");
                                    setNewPassword("");
                                    setNewUserRole("analyst");
                                    setAddUserOpen(true);
                                }}
                                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-500"
                            >
                                <UserPlus className="h-3.5 w-3.5" />
                                Add User
                            </button>
                        </div>

                        <div className="overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900">
                            <table className="w-full min-w-[780px] border-collapse text-left text-sm">
                                <thead>
                                    <tr className="border-b border-slate-800 bg-slate-950/60 text-xs font-semibold uppercase tracking-wider text-slate-400">
                                        <th className="px-4 py-3">ID</th>
                                        <th className="px-4 py-3">Username</th>
                                        <th className="px-4 py-3">Email</th>
                                        <th className="px-4 py-3">Role</th>
                                        <th className="px-4 py-3">Active</th>
                                        <th className="px-4 py-3">Created</th>
                                        <th className="px-4 py-3">Actions</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-800">
                                    {users.map((u) => {
                                        const isSelf = u.username === currentUsername;
                                        return (
                                            <tr key={u.id} className="hover:bg-slate-800/40">
                                                <td className="px-4 py-3 text-xs text-slate-400">#{u.id}</td>
                                                <td className="px-4 py-3 font-medium text-slate-100">
                                                    {u.username}
                                                    {isSelf && (
                                                        <span className="ml-2 rounded border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 text-[11px] font-semibold text-blue-300">
                                                            You
                                                        </span>
                                                    )}
                                                </td>
                                                <td className="px-4 py-3 text-xs text-slate-300">{u.email || "—"}</td>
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
                                                        className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs font-medium text-slate-100 disabled:cursor-not-allowed disabled:bg-slate-800 disabled:text-slate-500"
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
                                                                ? "bg-emerald-500/15 text-emerald-300"
                                                                : "bg-slate-800 text-slate-400"
                                                        }`}
                                                    >
                                                        {u.is_active ? "Active" : "Inactive"}
                                                    </span>
                                                </td>
                                                <td className="px-4 py-3 text-xs text-slate-400">
                                                    {formatDateTime(u.created_at)}
                                                </td>
                                                <td className="px-4 py-3">
                                                    <button
                                                        type="button"
                                                        disabled={isSelf || !u.is_active}
                                                        onClick={() => {
                                                            setRemoveTarget(u);
                                                            setRemoveReason("");
                                                        }}
                                                        className="inline-flex items-center gap-1 rounded-lg border border-red-500/30 bg-red-500/10 px-2.5 py-1 text-xs font-semibold text-red-300 hover:bg-red-500/20 disabled:cursor-not-allowed disabled:opacity-40"
                                                    >
                                                        <Trash2 className="h-3 w-3" />
                                                        Remove
                                                    </button>
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    </div>
                )}
            </div>

            {/* Edit Assumption Modal */}
            {editRule && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
                    <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-white">
                            Edit Assumption — <span className="font-mono text-blue-400">{editRule.key}</span>
                        </h3>
                        <p className="mt-1 text-xs text-slate-400">
                            Default: <span className="font-mono text-slate-200">{formatRuleValue(editRule.default)}</span> · {editRule.spec_reference}
                        </p>

                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                Value
                            </label>
                            {editRule.key === "forecast.include_pipeline" ? (
                                <select
                                    value={editBoolValue ? "true" : "false"}
                                    onChange={(e) => setEditBoolValue(e.target.value === "true")}
                                    className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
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
                                    className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                                />
                            )}
                        </div>

                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                Reason (required)
                            </label>
                            <textarea
                                value={editReason}
                                onChange={(e) => setEditReason(e.target.value)}
                                rows={3}
                                placeholder="Explain why this assumption is being changed..."
                                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
                            />
                        </div>

                        <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
                            <button
                                type="button"
                                disabled={editSaving || !editReason.trim()}
                                onClick={() => void submitRuleUpdate(true)}
                                className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700 disabled:opacity-50"
                            >
                                <RotateCcw className="h-3.5 w-3.5" />
                                Reset to default
                            </button>
                            <div className="flex gap-2">
                                <button
                                    type="button"
                                    onClick={() => setEditRule(null)}
                                    className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
                                >
                                    Cancel
                                </button>
                                <button
                                    type="button"
                                    disabled={editSaving || !editReason.trim()}
                                    onClick={() => void submitRuleUpdate(false)}
                                    className="rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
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
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
                    <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-white">
                            Confirm Role Change — {roleTarget.user.username}
                        </h3>
                        <p className="mt-1 text-sm text-slate-400">
                            Change role from <strong className="text-slate-200">{roleTarget.user.role}</strong> to{" "}
                            <strong className="text-slate-200">{roleTarget.newRole}</strong>.
                        </p>
                        <textarea
                            value={roleReason}
                            onChange={(e) => setRoleReason(e.target.value)}
                            rows={3}
                            placeholder="Reason for role change (required for audit log)..."
                            className="mt-4 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
                        />
                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => setRoleTarget(null)}
                                className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
                            >
                                Cancel
                            </button>
                            <button
                                type="button"
                                disabled={roleSaving || !roleReason.trim()}
                                onClick={() => void submitRoleChange()}
                                className="rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
                            >
                                {roleSaving ? "Saving..." : "Confirm Change"}
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {/* Add User Modal */}
            {addUserOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
                    <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-white">Add New User</h3>
                        <p className="mt-1 text-xs text-slate-400">
                            Create a user account for your company and assign their initial role.
                        </p>

                        <div className="mt-4 space-y-3">
                            <div>
                                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    Username (required)
                                </label>
                                <input
                                    type="text"
                                    value={newUsername}
                                    onChange={(e) => setNewUsername(e.target.value)}
                                    placeholder="e.g., priya_analyst"
                                    className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
                                />
                            </div>
                            <div>
                                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    Email (optional)
                                </label>
                                <input
                                    type="email"
                                    value={newEmail}
                                    onChange={(e) => setNewEmail(e.target.value)}
                                    placeholder="user@company.com"
                                    className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
                                />
                            </div>
                            <div>
                                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    Password (min 6 chars)
                                </label>
                                <input
                                    type="password"
                                    value={newPassword}
                                    onChange={(e) => setNewPassword(e.target.value)}
                                    placeholder="••••••••"
                                    className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
                                />
                            </div>
                            <div>
                                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                    Role
                                </label>
                                <select
                                    value={newUserRole}
                                    onChange={(e) =>
                                        setNewUserRole(
                                            e.target.value as "admin" | "finance_manager" | "analyst"
                                        )
                                    }
                                    className="mt-1 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                                >
                                    <option value="analyst">analyst</option>
                                    <option value="finance_manager">finance_manager</option>
                                    <option value="admin">admin</option>
                                </select>
                            </div>
                        </div>

                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => setAddUserOpen(false)}
                                className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
                            >
                                Cancel
                            </button>
                            <button
                                type="button"
                                disabled={
                                    addUserSaving ||
                                    newUsername.trim().length < 2 ||
                                    newPassword.length < 6
                                }
                                onClick={() => void submitCreateUser()}
                                className="rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
                            >
                                {addUserSaving ? "Creating..." : "Create User"}
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {/* Remove User Modal */}
            {removeTarget && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
                    <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-white">
                            Remove User — {removeTarget.username}
                        </h3>
                        <p className="mt-1 text-sm text-slate-400">
                            Deactivating this account immediately revokes login and API access while preserving audit history.
                        </p>
                        <textarea
                            value={removeReason}
                            onChange={(e) => setRemoveReason(e.target.value)}
                            rows={3}
                            placeholder="Optional reason for audit log..."
                            className="mt-4 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
                        />
                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => setRemoveTarget(null)}
                                className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
                            >
                                Cancel
                            </button>
                            <button
                                type="button"
                                disabled={removeSaving}
                                onClick={() => void submitRemoveUser()}
                                className="rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-500 disabled:opacity-50"
                            >
                                {removeSaving ? "Removing..." : "Confirm Remove"}
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {/* Urgency Override Modal */}
            {overrideOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm">
                    <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
                        <h3 className="text-lg font-semibold text-white">
                            Set Manual Urgency Override
                        </h3>
                        <p className="mt-1 text-xs text-slate-400">
                            Recorded to the audit log. Choose None to revert to the forecast status.
                        </p>
                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                Override Status
                            </label>
                            <select
                                value={overrideValue}
                                onChange={(e) =>
                                    setOverrideValue(
                                        e.target.value as "NONE" | "URGENT" | "WATCH" | "HEALTHY"
                                    )
                                }
                                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                            >
                                <option value="NONE">None (use forecast)</option>
                                <option value="URGENT">URGENT</option>
                                <option value="WATCH">WATCH</option>
                                <option value="HEALTHY">HEALTHY</option>
                            </select>
                        </div>
                        <div className="mt-4">
                            <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                                Reason (required)
                            </label>
                            <textarea
                                value={overrideReason}
                                onChange={(e) => setOverrideReason(e.target.value)}
                                rows={3}
                                placeholder="e.g., Simulated stress test or treasury directive..."
                                className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
                            />
                        </div>
                        <div className="mt-5 flex justify-end gap-3">
                            <button
                                type="button"
                                onClick={() => setOverrideOpen(false)}
                                className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
                            >
                                Cancel
                            </button>
                            <button
                                type="button"
                                disabled={overrideSaving || !overrideReason.trim()}
                                onClick={() => void submitOverride()}
                                className="rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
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
