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
        <div className="rounded-lg border border-slate-200 bg-slate-50/70">
            <button
                type="button"
                onClick={() => setOpen((prev) => !prev)}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-slate-100/70"
            >
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <BookOpen className="h-3.5 w-3.5 shrink-0 text-blue-700" />
                    <span className="font-semibold text-slate-800">
                        {citation.document_name}
                    </span>
                    {citation.section && (
                        <span className="truncate text-slate-600">
                            · {citation.section}
                        </span>
                    )}
                    <span className="rounded bg-slate-200/80 px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                        v{citation.version}
                    </span>
                </div>
                {open ? (
                    <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                ) : (
                    <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                )}
            </button>
            {open && (
                <div className="border-t border-slate-200 bg-white px-3 py-2.5 text-xs leading-relaxed text-slate-600 whitespace-pre-wrap">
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
        <div className="mt-3 rounded-lg border border-blue-200/80 bg-blue-50/40">
            <button
                type="button"
                onClick={() => setOpen((prev) => !prev)}
                className="flex w-full items-center justify-between px-3 py-2 text-left text-xs font-semibold text-blue-900 hover:bg-blue-50"
            >
                <span className="inline-flex items-center gap-1.5">
                    <Database className="h-3.5 w-3.5 text-blue-700" />
                    Data used
                </span>
                {open ? (
                    <ChevronDown className="h-3.5 w-3.5 text-blue-700" />
                ) : (
                    <ChevronRight className="h-3.5 w-3.5 text-blue-700" />
                )}
            </button>

            {open && (
                <div className="border-t border-blue-200/70 bg-white px-3 py-3 text-xs text-slate-700 space-y-3">
                    {intent === "explain_recommendation" && (
                        <>
                            {outcome === "recommended" ? (
                                <>
                                    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                                        <div className="rounded-md bg-slate-50 p-2">
                                            <div className="text-[11px] text-slate-500">Tier / Cap</div>
                                            <div className="mt-0.5 font-semibold text-slate-900">
                                                Tier {String(data.buyer_tier ?? "—")} ({String(data.tier_cap_pct ?? "—")})
                                            </div>
                                        </div>
                                        <div className="rounded-md bg-slate-50 p-2">
                                            <div className="text-[11px] text-slate-500">P(late)</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-900">
                                                {formatPct(data.p_late_pct, data.p_late)}
                                            </div>
                                        </div>
                                        <div className="rounded-md bg-slate-50 p-2">
                                            <div className="text-[11px] text-slate-500">P(accept)</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-900">
                                                {formatPct(data.p_accept_pct, data.p_accept)}
                                            </div>
                                        </div>
                                        <div className="rounded-md bg-slate-50 p-2">
                                            <div className="text-[11px] text-slate-500">Discount ({chosenRate || "—"})</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-900">
                                                {formatINR(data.discount_amount)}
                                            </div>
                                        </div>
                                        <div className="rounded-md bg-slate-50 p-2">
                                            <div className="text-[11px] text-slate-500">Approval</div>
                                            <div className="mt-0.5 font-semibold text-slate-900">
                                                {data.requires_approval ? "Required" : "Not required"}
                                            </div>
                                        </div>
                                        <div className="rounded-md bg-slate-50 p-2">
                                            <div className="text-[11px] text-slate-500">Budget Remaining</div>
                                            <div className="mt-0.5 font-semibold tabular-nums text-slate-900">
                                                {formatINR(budget?.remaining_budget)}
                                            </div>
                                        </div>
                                        <div className="rounded-md bg-slate-50 p-2 col-span-2">
                                            <div className="text-[11px] text-slate-500">Urgency</div>
                                            <div className="mt-0.5 font-semibold text-slate-900">
                                                {String(urgency?.effective_status ?? "—")}{" "}
                                                <span className="font-normal text-slate-500">
                                                    (source: {String(urgency?.urgency_source ?? "—")})
                                                </span>
                                            </div>
                                        </div>
                                    </div>

                                    {gridRows.length > 0 && (
                                        <div className="overflow-hidden rounded-md border border-slate-200">
                                            <table className="w-full text-left text-xs">
                                                <thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                                                    <tr>
                                                        <th className="px-2.5 py-1.5">Grid Rate</th>
                                                        <th className="px-2.5 py-1.5 text-right">EBV</th>
                                                        <th className="px-2.5 py-1.5 text-right">P(accept)</th>
                                                    </tr>
                                                </thead>
                                                <tbody className="divide-y divide-slate-100">
                                                    {gridRows.map((row, idx) => {
                                                        const rate = String(row.rate_pct ?? "");
                                                        const isChosen = chosenRate !== "" && rate === chosenRate;
                                                        return (
                                                            <tr
                                                                key={idx}
                                                                className={
                                                                    isChosen
                                                                        ? "bg-blue-50 font-semibold text-blue-900"
                                                                        : "text-slate-700"
                                                                }
                                                            >
                                                                <td className="px-2.5 py-1.5">
                                                                    {rate}
                                                                    {isChosen && (
                                                                        <span className="ml-2 rounded bg-blue-700 px-1.5 py-0.5 text-[10px] font-semibold text-white">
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
                                            <span className="text-slate-500">Outcome: </span>
                                            <strong className="text-slate-900">{outcome || "—"}</strong>
                                        </div>
                                        <div>
                                            <span className="text-slate-500">Budget Remaining: </span>
                                            <strong className="tabular-nums text-slate-900">
                                                {formatINR(budget?.remaining_budget)}
                                            </strong>
                                        </div>
                                        <div>
                                            <span className="text-slate-500">Urgency: </span>
                                            <strong className="text-slate-900">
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
                                                    className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700"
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
                            <div className="rounded-md bg-slate-50 p-2">
                                <div className="text-[11px] text-slate-500">Forecast Status</div>
                                <div className="mt-0.5 font-semibold text-slate-900">
                                    {String(data.forecast_status ?? "—")}
                                </div>
                            </div>
                            <div className="rounded-md bg-slate-50 p-2">
                                <div className="text-[11px] text-slate-500">Effective Status</div>
                                <div className="mt-0.5 font-semibold text-slate-900">
                                    {String(data.effective_status ?? "—")}
                                    {data.urgency_source ? (
                                        <span className="ml-1 font-normal text-slate-500">
                                            ({String(data.urgency_source)})
                                        </span>
                                    ) : null}
                                </div>
                            </div>
                            <div className="rounded-md bg-slate-50 p-2">
                                <div className="text-[11px] text-slate-500">7-Day Net</div>
                                <div className="mt-0.5 font-semibold tabular-nums text-slate-900">
                                    {formatINR(data.net_7d)}
                                </div>
                            </div>
                            <div className="rounded-md bg-slate-50 p-2">
                                <div className="text-[11px] text-slate-500">30-Day Net</div>
                                <div className="mt-0.5 font-semibold tabular-nums text-slate-900">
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
        <div className="flex min-h-screen flex-col bg-white text-slate-900">
            {/* Header */}
            <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
                <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3.5 sm:px-6">
                    <div className="flex items-center gap-3">
                        <Link
                            to="/"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                            <ArrowLeft className="h-3.5 w-3.5" />
                            Dashboard
                        </Link>
                        <div className="flex items-center gap-2">
                            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-700 text-white">
                                <Bot className="h-4 w-4" />
                            </div>
                            <div>
                                <h1 className="text-base font-bold text-slate-900">
                                    AI Assistant
                                </h1>
                                <p className="text-xs text-slate-500">
                                    Policy Q&amp;A, discount explanations &amp; liquidity insights
                                </p>
                            </div>
                        </div>
                    </div>

                    <div className="flex items-center gap-2.5">
                        {role && (
                            <span className="hidden rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-600 sm:inline-flex">
                                Role: {role}
                            </span>
                        )}
                        <button
                            type="button"
                            onClick={handleClearChat}
                            disabled={messages.length === 0 && !errorState}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                            <Trash2 className="h-3.5 w-3.5" />
                            Clear chat
                        </button>
                    </div>
                </div>
            </header>

            {/* Analyst role banner */}
            {isAnalyst && (
                <div className="border-b border-amber-200 bg-amber-50 px-4 py-2.5">
                    <div className="mx-auto flex max-w-5xl items-center gap-2 text-xs font-medium text-amber-900">
                        <Info className="h-4 w-4 shrink-0 text-amber-700" />
                        <span>Policy questions only</span>
                        <span className="text-amber-700">
                            — Invoice recommendation explanations and live liquidity data require Admin or Finance Manager access.
                        </span>
                    </div>
                </div>
            )}

            {/* Main chat area */}
            <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col px-4 py-6 sm:px-6">
                {messages.length === 0 ? (
                    <div className="flex flex-1 flex-col items-center justify-center py-10 text-center">
                        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-50 text-blue-700 border border-blue-100">
                            <Sparkles className="h-6 w-6" />
                        </div>
                        <h2 className="mt-4 text-lg font-bold text-slate-900">
                            Ask the Treasury &amp; Policy Assistant
                        </h2>
                        <p className="mt-1.5 max-w-lg text-sm text-slate-500">
                            Ask about early-payment discount rules, invoice eligibility, or company liquidity status.
                        </p>

                        <div className="mt-6 flex max-w-2xl flex-wrap justify-center gap-2">
                            {SUGGESTED_QUESTIONS.map((chip) => (
                                <button
                                    key={chip.label}
                                    type="button"
                                    onClick={() => handleChipClick(chip)}
                                    disabled={sending}
                                    className="rounded-full border border-blue-200 bg-blue-50/60 px-3.5 py-2 text-xs font-medium text-blue-800 transition-colors hover:bg-blue-100/70 disabled:opacity-50"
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
                                        <div className="max-w-[82%] rounded-2xl rounded-br-sm bg-blue-700 px-4 py-3 text-sm text-white shadow-sm whitespace-pre-wrap">
                                            {msg.content}
                                        </div>
                                    </div>
                                );
                            }

                            const resp = msg.response;

                            return (
                                <div key={msg.id} className="flex justify-start">
                                    <div className="w-full max-w-[90%] rounded-2xl rounded-bl-sm border border-slate-200 bg-white p-4 shadow-sm">
                                        {/* Refused badge */}
                                        {resp?.refused && (
                                            <div className="mb-2.5 inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                                                <ShieldAlert className="h-3.5 w-3.5" />
                                                Not found in policy documents
                                            </div>
                                        )}

                                        {/* Answer */}
                                        <div className="text-sm leading-6 text-slate-800 whitespace-pre-wrap">
                                            {msg.content}
                                        </div>

                                        {/* Metadata badges */}
                                        {resp && (
                                            <div className="mt-3 flex flex-wrap items-center gap-1.5">
                                                <span className="rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-800">
                                                    {resp.intent}
                                                </span>
                                                <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                                                    {resp.model_used}
                                                </span>
                                                <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-600">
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
                                        <div className="mt-3 border-t border-slate-100 pt-2 text-[11px] text-slate-400">
                                            {resp?.disclaimer ||
                                                "AI-generated explanation; the optimizer and policy documents are the source of truth"}
                                        </div>
                                    </div>
                                </div>
                            );
                        })}

                        {sending && (
                            <div className="flex justify-start">
                                <div className="inline-flex items-center gap-2 rounded-2xl rounded-bl-sm border border-slate-200 bg-slate-50 px-4 py-3 text-xs font-medium text-slate-500">
                                    <RefreshCw className="h-3.5 w-3.5 animate-spin text-blue-700" />
                                    Thinking...
                                </div>
                            </div>
                        )}

                        <div ref={bottomRef} />
                    </div>
                )}

                {/* Error banner */}
                {errorState && (
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
                        <div className="flex items-center gap-2">
                            <AlertCircle className="h-4 w-4 shrink-0 text-red-600" />
                            <span>{errorState.message}</span>
                        </div>
                        {errorState.retryText && (
                            <button
                                type="button"
                                onClick={() => void sendQuestion(errorState.retryText!, true)}
                                disabled={sending}
                                className="inline-flex items-center gap-1 rounded-md border border-red-300 bg-white px-2.5 py-1 text-xs font-semibold text-red-700 hover:bg-red-100/60"
                            >
                                <RefreshCw className="h-3 w-3" />
                                Retry
                            </button>
                        )}
                    </div>
                )}

                {/* Input bar */}
                <div className="sticky bottom-0 border-t border-slate-200 bg-white pt-3 pb-2">
                    <div className="flex items-end gap-2 rounded-xl border border-slate-300 bg-white p-2 focus-within:border-blue-600 focus-within:ring-2 focus-within:ring-blue-100">
                        <textarea
                            ref={inputRef}
                            rows={2}
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            onKeyDown={handleKeyDown}
                            placeholder="Ask a question... (Enter to send, Shift+Enter for newline)"
                            disabled={sending}
                            className="flex-1 resize-none bg-transparent px-2 py-1 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:opacity-60"
                        />
                        <button
                            type="button"
                            onClick={() => void sendQuestion(input)}
                            disabled={sending || !input.trim()}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-45"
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
