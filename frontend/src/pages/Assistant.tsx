import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
    AlertCircle,
    ArrowLeft,
    BookOpen,
    Bot,
    ChevronDown,
    ChevronRight,
    Database,
    Info,
    RefreshCw,
    Send,
    ShieldAlert,
    Sparkles,
    Trash2,
} from "lucide-react";
import {
    ApiError,
    postAssistantChat,
    type AssistantChatResponse,
    type AssistantCitation,
    type AssistantHistoryTurn,
} from "../api";

interface ChatMessage {
    id: string;
    role: "user" | "assistant";
    content: string;
    response?: AssistantChatResponse;
}

interface SuggestedChip {
    label: string;
    prefillOnly?: boolean;
}

const SUGGESTED_QUESTIONS: SuggestedChip[] = [
    { label: "What is the maximum discount for a Tier B buyer?" },
    { label: "When does an offer need human approval?" },
    { label: "What is our current liquidity status?" },
    { label: "Explain invoice <id>", prefillOnly: true },
    { label: "Can I trust the 30-day forecast?" },
];

function formatINR(value: unknown): string {
    if (value === null || value === undefined || value === "") return "—";
    const num = Number(value);
    if (Number.isNaN(num)) return String(value);
    return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 2,
    }).format(num);
}

function formatPct(pctStr: unknown, rawNum?: unknown): string {
    if (typeof pctStr === "string" && pctStr.trim() !== "") return pctStr;
    if (rawNum !== null && rawNum !== undefined && !Number.isNaN(Number(rawNum))) {
        return `${(Number(rawNum) * 100).toFixed(1)}%`;
    }
    return "—";
}

function CitationCard({ citation }: { citation: AssistantCitation }) {
    const [open, setOpen] = useState(false);

    return (
        <div className="rounded-xl border border-slate-800 bg-slate-950/60">
            <button
                type="button"
                onClick={() => setOpen((prev) => !prev)}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-slate-800/60"
            >
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <BookOpen className="h-3.5 w-3.5 shrink-0 text-blue-400" />
                    <span className="font-semibold text-slate-200">
                        {citation.document_name}
                    </span>
                    {citation.section && (
                        <span className="truncate text-slate-400">
                            · {citation.section}
                        </span>
                    )}
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium text-slate-300">
                        v{citation.version}
                    </span>
                </div>
                {open ? (
                    <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                ) : (
                    <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                )}
            </button>
            {open && (
                <div className="border-t border-slate-800 bg-slate-950/90 px-3 py-2.5 text-xs leading-relaxed text-slate-300 whitespace-pre-wrap">
                    {citation.snippet}
                </div>
            )}
        </div>
    );
}

function DataUsedPanel({
    intent,
    data,
}: {
    intent: AssistantChatResponse["intent"];
    data: Record<string, unknown>;
}) {
    const [open, setOpen] = useState(true);

    if (intent !== "explain_recommendation" && intent !== "liquidity_status") {
        return null;
    }

    const budget = (data.budget as Record<string, unknown> | undefined) ?? undefined;
    const urgency = (data.urgency as Record<string, unknown> | undefined) ?? undefined;
    const gridRows = Array.isArray(data.ebv_by_grid_rate)
        ? (data.ebv_by_grid_rate as Array<Record<string, unknown>>)
        : [];
    const chosenRate = typeof data.chosen_rate_pct === "string" ? data.chosen_rate_pct : "";
    const outcome = typeof data.outcome === "string" ? data.outcome : "";
    const exclusionReasons = Array.isArray(data.exclusion_reasons)
        ? (data.exclusion_reasons as string[])
        : [];

    return (
        <div className="mt-3 rounded-xl border border-blue-500/25 bg-blue-500/[0.06]">
            <button
                type="button"
                onClick={() => setOpen((prev) => !prev)}
                className="flex w-full items-center justify-between px-3 py-2 text-left text-xs font-semibold text-blue-300 hover:bg-blue-500/10"
            >
                <span className="inline-flex items-center gap-1.5">
                    <Database className="h-3.5 w-3.5 text-blue-400" />
                    Data used
                </span>
                {open ? (
                    <ChevronDown className="h-3.5 w-3.5 text-blue-400" />
                ) : (
                    <ChevronRight className="h-3.5 w-3.5 text-blue-400" />
                )}
            </button>

            {open && (
                <div className="border-t border-blue-500/20 bg-slate-950/70 px-3 py-3 text-xs text-slate-300 space-y-3">
                    {intent === "explain_recommendation" && (
                        <>
                            {outcome === "recommended" ? (
                                <>
                                    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                                        <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                            <div className="text-[11px] text-slate-400">Tier / Cap</div>
                                            <div className="mt-0.5 font-semibold text-slate-100">
                                                Tier {String(data.buyer_tier ?? "—")} ({String(data.tier_cap_pct ?? "—")})
                                            </div>
                                        </div>
                                        <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                            <div className="text-[11px] text-slate-400">P(late)</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-100">
                                                {formatPct(data.p_late_pct, data.p_late)}
                                            </div>
                                        </div>
                                        <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                            <div className="text-[11px] text-slate-400">P(accept)</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-100">
                                                {formatPct(data.p_accept_pct, data.p_accept)}
                                            </div>
                                        </div>
                                        <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                            <div className="text-[11px] text-slate-400">Discount ({chosenRate || "—"})</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-100">
                                                {formatINR(data.discount_amount)}
                                            </div>
                                        </div>
                                        <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                            <div className="text-[11px] text-slate-400">Approval</div>
                                            <div className="mt-0.5 font-semibold text-slate-100">
                                                {data.requires_approval ? "Required" : "Not required"}
                                            </div>
                                        </div>
                                        <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                            <div className="text-[11px] text-slate-400">Budget Remaining</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-100">
                                                {formatINR(budget?.remaining_budget)}
                                            </div>
                                        </div>
                                        <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2 col-span-2">
                                            <div className="text-[11px] text-slate-400">Urgency</div>
                                            <div className="mt-0.5 font-semibold text-slate-100">
                                                {String(urgency?.effective_status ?? "—")}{" "}
                                                <span className="font-normal text-slate-400">
                                                    (source: {String(urgency?.urgency_source ?? "—")})
                                                </span>
                                            </div>
                                        </div>
                                    </div>

                                    {gridRows.length > 0 && (
                                        <div className="overflow-hidden rounded-lg border border-slate-800">
                                            <table className="w-full text-left text-xs">
                                                <thead className="bg-slate-900 text-[11px] uppercase tracking-wide text-slate-400">
                                                    <tr>
                                                        <th className="px-2.5 py-1.5">Grid Rate</th>
                                                        <th className="px-2.5 py-1.5 text-right">EBV</th>
                                                        <th className="px-2.5 py-1.5 text-right">P(accept)</th>
                                                    </tr>
                                                </thead>
                                                <tbody className="divide-y divide-slate-800">
                                                    {gridRows.map((row, idx) => {
                                                        const rate = String(row.rate_pct ?? "");
                                                        const isChosen = chosenRate !== "" && rate === chosenRate;
                                                        return (
                                                            <tr
                                                                key={idx}
                                                                className={
                                                                    isChosen
                                                                        ? "bg-blue-500/15 font-semibold text-blue-200"
                                                                        : "text-slate-300"
                                                                }
                                                            >
                                                                <td className="px-2.5 py-1.5">
                                                                    {rate}
                                                                    {isChosen && (
                                                                        <span className="ml-2 rounded bg-blue-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                                                                            Chosen
                                                                        </span>
                                                                    )}
                                                                </td>
                                                                <td className="px-2.5 py-1.5 text-right tabular-nums">
                                                                    {formatINR(row.ebv)}
                                                                </td>
                                                                <td className="px-2.5 py-1.5 text-right tabular-nums">
                                                                    {formatPct(undefined, row.p_accept)}
                                                                </td>
                                                            </tr>
                                                        );
                                                    })}
                                                </tbody>
                                            </table>
                                        </div>
                                    )}
                                </>
                            ) : (
                                <div className="space-y-2">
                                    <div className="flex flex-wrap gap-4">
                                        <div>
                                            <span className="text-slate-400">Outcome: </span>
                                            <strong className="text-slate-100">{outcome || "—"}</strong>
                                        </div>
                                        <div>
                                            <span className="text-slate-400">Budget Remaining: </span>
                                            <strong className="tabular-nums text-slate-100">
                                                {formatINR(budget?.remaining_budget)}
                                            </strong>
                                        </div>
                                        <div>
                                            <span className="text-slate-400">Urgency: </span>
                                            <strong className="text-slate-100">
                                                {String(urgency?.effective_status ?? "—")} (
                                                {String(urgency?.urgency_source ?? "—")})
                                            </strong>
                                        </div>
                                    </div>
                                    {exclusionReasons.length > 0 && (
                                        <div className="flex flex-wrap gap-1.5">
                                            {exclusionReasons.map((reason, idx) => (
                                                <span
                                                    key={idx}
                                                    className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-200"
                                                >
                                                    {reason}
                                                </span>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            )}
                        </>
                    )}

                    {intent === "liquidity_status" && (
                        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                            <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                <div className="text-[11px] text-slate-400">Forecast Status</div>
                                <div className="mt-0.5 font-semibold text-slate-100">
                                    {String(data.forecast_status ?? "—")}
                                </div>
                            </div>
                            <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                <div className="text-[11px] text-slate-400">Effective Status</div>
                                <div className="mt-0.5 font-semibold text-slate-100">
                                    {String(data.effective_status ?? "—")}
                                    {data.urgency_source ? (
                                        <span className="ml-1 font-normal text-slate-400">
                                            ({String(data.urgency_source)})
                                        </span>
                                    ) : null}
                                </div>
                            </div>
                            <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                <div className="text-[11px] text-slate-400">7-Day Net</div>
                                <div className="mt-0.5 font-semibold tabular-nums text-slate-100">
                                    {formatINR(data.net_7d)}
                                </div>
                            </div>
                            <div className="rounded-lg border border-slate-800 bg-slate-900/80 p-2">
                                <div className="text-[11px] text-slate-400">30-Day Net</div>
                                <div className="mt-0.5 font-semibold tabular-nums text-slate-100">
                                    {formatINR(data.net_30d)}
                                </div>
                            </div>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}

export default function Assistant() {
    const [searchParams] = useSearchParams();
    const role = (localStorage.getItem("role") || "").toLowerCase();
    const isAnalyst = role === "analyst";

    const [messages, setMessages] = useState<ChatMessage[]>([]);
    const [input, setInput] = useState(() => {
        const invoiceParam = searchParams.get("invoice")?.trim();
        return invoiceParam ? `Explain invoice ${invoiceParam}` : "";
    });
    const [sending, setSending] = useState(false);
    const [errorState, setErrorState] = useState<{
        message: string;
        retryText?: string;
    } | null>(null);

    const inputRef = useRef<HTMLTextAreaElement | null>(null);
    const bottomRef = useRef<HTMLDivElement | null>(null);

    useEffect(() => {
        const invoiceParam = searchParams.get("invoice");
        if (invoiceParam && invoiceParam.trim() !== "") {
            window.setTimeout(() => {
                inputRef.current?.focus();
            }, 50);
        }
    }, [searchParams]);

    useEffect(() => {
        bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }, [messages, sending]);

    const sendQuestion = useCallback(
        async (rawText: string, isRetry = false) => {
            const trimmed = rawText.trim();
            if (!trimmed || sending) return;

            const token = localStorage.getItem("access_token");
            if (!token) {
                setErrorState({
                    message: "Your session has expired. Please log in again.",
                });
                return;
            }

            setErrorState(null);
            setSending(true);

            const historyTurns: AssistantHistoryTurn[] = messages
                .slice(-6)
                .map((m) => ({ role: m.role, content: m.content }));

            if (!isRetry) {
                const userMsg: ChatMessage = {
                    id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
                    role: "user",
                    content: trimmed,
                };
                setMessages((prev) => [...prev, userMsg]);
                setInput("");
            }

            try {
                const resp = await postAssistantChat(token, {
                    message: trimmed,
                    history: historyTurns,
                });
                const assistantMsg: ChatMessage = {
                    id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
                    role: "assistant",
                    content: resp.answer,
                    response: resp,
                };
                setMessages((prev) => [...prev, assistantMsg]);
            } catch (err) {
                if (err instanceof ApiError) {
                    if (err.status === 403) {
                        setErrorState({
                            message:
                                "This question needs the Admin or Finance Manager role",
                        });
                    } else if (err.status === 503) {
                        setErrorState({
                            message:
                                "The language model is unavailable; deterministic answers still work for invoice and liquidity questions",
                        });
                    } else {
                        setErrorState({
                            message: err.message || "Request failed.",
                            retryText: trimmed,
                        });
                    }
                } else {
                    setErrorState({
                        message:
                            "Network error while contacting the assistant. Please check your connection and try again.",
                        retryText: trimmed,
                    });
                }
            } finally {
                setSending(false);
            }
        },
        [messages, sending]
    );

    const handleClearChat = () => {
        setMessages([]);
        setErrorState(null);
    };

    const handleChipClick = (chip: SuggestedChip) => {
        if (chip.prefillOnly) {
            setInput(chip.label);
            inputRef.current?.focus();
            return;
        }
        void sendQuestion(chip.label);
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            void sendQuestion(input);
        }
    };

    return (
        <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
            {/* Header */}
            <header className="sticky top-0 z-20 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
                <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4 sm:px-6">
                    <div className="flex items-center gap-3">
                        <Link
                            to="/"
                            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs font-medium text-blue-400 hover:bg-slate-800 hover:text-blue-300"
                        >
                            <ArrowLeft className="h-3.5 w-3.5" />
                            Back to Dashboard
                        </Link>
                        <div className="flex items-center gap-2.5">
                            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-600 text-white">
                                <Bot className="h-4 w-4" />
                            </div>
                            <div>
                                <h1 className="text-base font-bold text-white">
                                    AI Assistant
                                </h1>
                                <p className="text-xs text-slate-400">
                                    Policy Q&amp;A, discount explanations &amp; liquidity insights
                                </p>
                            </div>
                        </div>
                    </div>

                    <div className="flex items-center gap-2.5">
                        {role && (
                            <span className="hidden rounded-full border border-slate-800 bg-slate-900 px-3 py-1 text-xs font-medium text-slate-300 sm:inline-flex">
                                Role: {role}
                            </span>
                        )}
                        <button
                            type="button"
                            onClick={handleClearChat}
                            disabled={messages.length === 0 && !errorState}
                            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                            <Trash2 className="h-3.5 w-3.5" />
                            Clear chat
                        </button>
                    </div>
                </div>
            </header>

            {/* Analyst role banner */}
            {isAnalyst && (
                <div className="border-b border-amber-500/20 bg-amber-500/10 px-4 py-2.5">
                    <div className="mx-auto flex max-w-6xl items-center gap-2 text-xs font-medium text-amber-200">
                        <Info className="h-4 w-4 shrink-0 text-amber-400" />
                        <span>Policy questions only</span>
                        <span className="text-amber-300/80">
                            — Invoice recommendation explanations and live liquidity data require Admin or Finance Manager access.
                        </span>
                    </div>
                </div>
            )}

            {/* Main chat area */}
            <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-4 py-6 sm:px-6">
                {messages.length === 0 ? (
                    <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/60 p-8 text-center">
                        <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-blue-500/30 bg-blue-500/10 text-blue-400">
                            <Sparkles className="h-6 w-6" />
                        </div>
                        <h2 className="mt-4 text-lg font-bold text-white">
                            Ask the Treasury &amp; Policy Assistant
                        </h2>
                        <p className="mt-1.5 max-w-lg text-sm text-slate-400">
                            Ask about early-payment discount rules, invoice eligibility, or company liquidity status.
                        </p>

                        <div className="mt-6 flex max-w-2xl flex-wrap justify-center gap-2">
                            {SUGGESTED_QUESTIONS.map((chip) => (
                                <button
                                    key={chip.label}
                                    type="button"
                                    onClick={() => handleChipClick(chip)}
                                    disabled={sending}
                                    className="rounded-full border border-blue-500/30 bg-blue-500/10 px-3.5 py-2 text-xs font-medium text-blue-300 transition-colors hover:bg-blue-500/20 disabled:opacity-50"
                                >
                                    {chip.label}
                                </button>
                            ))}
                        </div>
                    </div>
                ) : (
                    <div className="flex-1 space-y-5 pb-4">
                        {messages.map((msg) => {
                            if (msg.role === "user") {
                                return (
                                    <div key={msg.id} className="flex justify-end">
                                        <div className="max-w-[82%] rounded-2xl rounded-br-sm bg-blue-600 px-4 py-3 text-sm text-white shadow-sm whitespace-pre-wrap">
                                            {msg.content}
                                        </div>
                                    </div>
                                );
                            }

                            const resp = msg.response;

                            return (
                                <div key={msg.id} className="flex justify-start">
                                    <div className="w-full max-w-[90%] rounded-2xl rounded-bl-sm border border-slate-800 bg-slate-900 p-4 shadow-sm">
                                        {/* Refused badge */}
                                        {resp?.refused && (
                                            <div className="mb-2.5 inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-xs font-semibold text-amber-300">
                                                <ShieldAlert className="h-3.5 w-3.5" />
                                                Not found in policy documents
                                            </div>
                                        )}

                                        {/* Answer */}
                                        <div className="text-sm leading-6 text-slate-200 whitespace-pre-wrap">
                                            {msg.content}
                                        </div>

                                        {/* Metadata badges */}
                                        {resp && (
                                            <div className="mt-3 flex flex-wrap items-center gap-1.5">
                                                <span className="rounded-full border border-blue-500/30 bg-blue-500/10 px-2.5 py-0.5 text-[11px] font-medium text-blue-300">
                                                    {resp.intent}
                                                </span>
                                                <span className="rounded-full border border-slate-700 bg-slate-800 px-2.5 py-0.5 text-[11px] font-medium text-slate-300">
                                                    {resp.model_used}
                                                </span>
                                                <span className="rounded-full border border-slate-700 bg-slate-800 px-2.5 py-0.5 text-[11px] font-medium text-slate-400">
                                                    {resp.retrieval_mode}
                                                </span>
                                            </div>
                                        )}

                                        {/* Data used panel */}
                                        {resp?.data_used && (
                                            <DataUsedPanel
                                                intent={resp.intent}
                                                data={resp.data_used}
                                            />
                                        )}

                                        {/* Citations */}
                                        {resp && resp.citations.length > 0 && (
                                            <div className="mt-3 space-y-1.5">
                                                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                                                    Citations ({resp.citations.length})
                                                </div>
                                                {resp.citations.map((cit, idx) => (
                                                    <CitationCard
                                                        key={`${cit.document_name}-${idx}`}
                                                        citation={cit}
                                                    />
                                                ))}
                                            </div>
                                        )}

                                        {/* Disclaimer */}
                                        <div className="mt-3 border-t border-slate-800 pt-2 text-[11px] text-slate-500">
                                            {resp?.disclaimer ||
                                                "AI-generated explanation; the optimizer and policy documents are the source of truth"}
                                        </div>
                                    </div>
                                </div>
                            );
                        })}

                        {sending && (
                            <div className="flex justify-start">
                                <div className="inline-flex items-center gap-2 rounded-2xl rounded-bl-sm border border-slate-800 bg-slate-900 px-4 py-3 text-xs font-medium text-slate-400">
                                    <RefreshCw className="h-3.5 w-3.5 animate-spin text-blue-400" />
                                    Thinking...
                                </div>
                            </div>
                        )}

                        <div ref={bottomRef} />
                    </div>
                )}

                {/* Error banner */}
                {errorState && (
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-xs text-red-200">
                        <div className="flex items-center gap-2">
                            <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
                            <span>{errorState.message}</span>
                        </div>
                        {errorState.retryText && (
                            <button
                                type="button"
                                onClick={() => void sendQuestion(errorState.retryText!, true)}
                                disabled={sending}
                                className="inline-flex items-center gap-1 rounded-lg border border-red-500/40 bg-red-500/20 px-2.5 py-1 text-xs font-semibold text-red-200 hover:bg-red-500/30"
                            >
                                <RefreshCw className="h-3 w-3" />
                                Retry
                            </button>
                        )}
                    </div>
                )}

                {/* Input bar */}
                <div className="sticky bottom-0 border-t border-slate-800 bg-slate-950 pt-3 pb-2">
                    <div className="flex items-end gap-2 rounded-2xl border border-slate-800 bg-slate-900 p-2 focus-within:border-blue-500 focus-within:ring-2 focus-within:ring-blue-500/20">
                        <textarea
                            ref={inputRef}
                            rows={2}
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            onKeyDown={handleKeyDown}
                            placeholder="Ask a question... (Enter to send, Shift+Enter for newline)"
                            disabled={sending}
                            className="flex-1 resize-none bg-transparent px-2 py-1 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none disabled:opacity-60"
                        />
                        <button
                            type="button"
                            onClick={() => void sendQuestion(input)}
                            disabled={sending || !input.trim()}
                            className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                            <Send className="h-3.5 w-3.5" />
                            Send
                        </button>
                    </div>
                </div>
            </main>
        </div>
    );
}
