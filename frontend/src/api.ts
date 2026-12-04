const API_BASE_URL = (
    import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export interface LoginResponse {
    access_token: string;
    token_type: string;
}

export interface UserProfile {
    id?: number;
    username: string;
    email?: string | null;
    role: string;
    company_id?: number | null;
}

export interface DashboardSummary {
    eligible_invoice_value: string;
    eligible_invoice_count: number;
    historical_late_rate: number;
    weekly_discount_budget: string;
    total_buyers: number;
    buyer_tiers: Record<
        string,
        {
            count: number;
            percentage: number;
        }
    >;
    currency: string;
}

export interface DashboardInvoice {
    invoice_id: number;
    buyer_id: string;
    invoice_amount: string;
    formatted_amount: string;
    invoice_date: string;
    due_date: string;
    days_until_due: number;
    tier: string | null;
    invoice_status: string;
    disputed: boolean;
    eligibility_status: string;
}

export class ApiError extends Error {
    status: number;
    detail?: string;

    constructor(status: number, message: string, detail?: string) {
        super(message);
        this.name = "ApiError";
        this.status = status;
        this.detail = detail;
    }
}

export function logout(): void {
    const hadAuth = Boolean(
        localStorage.getItem("access_token") ||
        localStorage.getItem("username") ||
        localStorage.getItem("role")
    );

    localStorage.removeItem("access_token");
    localStorage.removeItem("username");
    localStorage.removeItem("role");
    localStorage.removeItem("token");
    localStorage.removeItem("user_profile");

    if (hadAuth) {
        window.dispatchEvent(new CustomEvent("auth:logout"));
    }
}

export function handleUnauthorized(): void {
    if (!localStorage.getItem("access_token")) {
        return;
    }

    logout();
}

async function getErrorMessage(
    response: Response,
    fallback: string
): Promise<string> {
    const error = await response.json().catch(() => null);
    return error?.detail || fallback;
}

export async function authFetch(
    url: string,
    token: string,
    init?: RequestInit
): Promise<Response> {
    const headers = new Headers(init?.headers);

    if (token) {
        headers.set("Authorization", `Bearer ${token}`);
    }

    const response = await fetch(url, {
        ...init,
        headers,
    });

    if (response.status === 401) {
        handleUnauthorized();

        const detail = await getErrorMessage(
            response,
            "Session expired. Please log in again."
        );

        throw new ApiError(401, detail, detail);
    }

    return response;
}

export async function login(
    username: string,
    password: string
): Promise<LoginResponse> {
    const formData = new URLSearchParams();

    formData.append("username", username);
    formData.append("password", password);

    const response = await fetch(`${API_BASE_URL}/login`, {
        method: "POST",
        headers: {
            "Content-Type": "application/x-www-form-urlencoded",
        },
        body: formData,
    });

    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Login failed");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export async function getCurrentUser(
    token: string
): Promise<UserProfile> {
    const response = await authFetch(`${API_BASE_URL}/users/me`, token);

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to fetch current user"
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export async function getDashboardSummary(
    token: string
): Promise<DashboardSummary> {
    const response = await authFetch(
        `${API_BASE_URL}/dashboard/summary`,
        token
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to load dashboard summary."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export async function getDashboardInvoices(
    token: string,
    limit = 10
): Promise<DashboardInvoice[]> {
    const response = await authFetch(
        `${API_BASE_URL}/dashboard/invoices?limit=${limit}`,
        token
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to load invoices."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export interface BuyerScore {
    buyer_id: string;
    resolved_invoice_count: number;
    late_rate: number;
    avg_days_late: number;
    late_rate_last_5_settled: number;
    open_exposure: number;
    overdue_open_exposure: number;
    credit_limit: number;
    as_of_date: string;
    reliability_score: number | null;
    financial_score: number | null;
    liquidity_score: number | null;
    overall_score: number | null;
    tier: "A" | "B" | "C" | null;
    tier_basis: "scored" | "cold_start" | "scoring_blocked";
    status:
    | "calculated"
    | "provisional"
    | "credit_limit_decision_required";
}

export async function getBuyerScore(
    token: string,
    buyerId: string,
    asOfDate?: string
): Promise<BuyerScore> {
    const params = asOfDate
        ? `?as_of_date=${encodeURIComponent(asOfDate)}`
        : "";

    const response = await authFetch(
        `${API_BASE_URL}/buyers/${encodeURIComponent(buyerId)}/score${params}`,
        token
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to load buyer score."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export async function calculateAndPersistBuyerScore(
    token: string,
    buyerId: string,
    asOfDate?: string
): Promise<BuyerScore> {
    const params = asOfDate
        ? `?as_of_date=${encodeURIComponent(asOfDate)}`
        : "";

    const response = await authFetch(
        `${API_BASE_URL}/buyers/${encodeURIComponent(buyerId)}/score${params}`,
        token,
        {
            method: "POST",
        }
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to calculate and persist buyer score."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export interface BuyerItem {
    buyer_id: string;
    tier?: string | null;
    credit_limit?: number | string | null;
    primary_supplier_id?: string;
    behavioural_segment?: string | null;
    blacklisted?: boolean;
}

export interface BuyersPage {
    items: BuyerItem[];
    total: number;
    page: number;
    page_size: number;
}

export async function getBuyers(
    token: string,
    page = 1,
    pageSize = 20
): Promise<BuyersPage> {
    const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
    });

    const response = await authFetch(
        `${API_BASE_URL}/buyers?${params.toString()}`,
        token
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            response.status === 404
                ? "Buyers list API abhi backend mein available nahi hai."
                : `Buyers load nahi hue (${response.status}).`
        );

        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    const data = await response.json();

    if (!Array.isArray(data) && Array.isArray(data.items)) {
        return {
            items: data.items,
            total: Number(data.total ?? data.items.length),
            page: Number(data.page ?? page),
            page_size: Number(data.page_size ?? pageSize),
        };
    }

    if (Array.isArray(data)) {
        return {
            items: data,
            total: data.length,
            page: 1,
            page_size: data.length || pageSize,
        };
    }

    throw new Error("Backend se buyers list ka format unexpected hai.");
}

export interface Invoice {
    invoice_id: number;
    buyer_id: string;
    supplier_id: string;
    invoice_date: string;
    due_date: string;
    payment_terms_days: number;
    invoice_amount: number | string;
    currency: string;
    disputed: boolean;
    invoice_status: string;
    settled_date: string | null;
    days_late: number | null;
    is_late: boolean | null;
    days_until_due: number | null;
    overdue_days: number;
    created_at: string | null;
    updated_at: string | null;
}

export interface InvoiceMetric {
    count: number;
    total_amount: number | string;
}

export interface InvoiceSummary {
    open: InvoiceMetric;
    overdue: InvoiceMetric;
    settled: InvoiceMetric;
    disputed: InvoiceMetric;
    open_count: number;
    open_total: number | string;
    overdue_count: number;
    overdue_total: number | string;
    settled_count: number;
    settled_total: number | string;
    disputed_count: number;
    disputed_total: number | string;
}

export interface InvoiceBuyer {
    buyer_id: string;
    country_code: string | null;
    tier: string | null;
    credit_limit: number | string | null;
    blacklisted: boolean | null;
}

export interface InvoicePayment {
    payment_id: number;
    invoice_id: number;
    payment_date: string;
    payment_amount: number | string;
    payment_method: string | null;
    reference_number: string | null;
    status: string;
    discount_applied: number | string;
    created_at: string | null;
}

export interface InvoiceDetail extends Invoice {
    buyer: InvoiceBuyer | null;
    payments: InvoicePayment[];
}

export interface InvoicesPage {
    items: Invoice[];
    total: number;
    page: number;
    page_size: number;
}

export interface InvoiceFilters {
    buyer_id?: string;
    supplier_id?: string;
    invoice_status?: "open" | "settled";
    is_late?: boolean;
    disputed?: boolean;
    invoice_date_from?: string;
    invoice_date_to?: string;
    due_date_from?: string;
    due_date_to?: string;
    min_amount?: number;
    max_amount?: number;
    sort_by?: "invoice_date" | "due_date" | "invoice_amount";
    order?: "asc" | "desc";
}

export async function getInvoicesSummary(
    token: string
): Promise<InvoiceSummary> {
    const response = await authFetch(
        `${API_BASE_URL}/invoices/summary`,
        token
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to load invoice summary."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export async function getInvoices(
    token: string,
    page = 1,
    pageSize = 20,
    filters: InvoiceFilters = {}
): Promise<InvoicesPage> {
    const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
    });

    Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== null && value !== "") {
            params.set(key, String(value));
        }
    });

    const response = await authFetch(
        `${API_BASE_URL}/invoices?${params.toString()}`,
        token
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to load invoices."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

export async function getInvoiceDetail(
    token: string,
    invoiceId: number
): Promise<InvoiceDetail> {
    const response = await authFetch(
        `${API_BASE_URL}/invoices/${encodeURIComponent(invoiceId)}`,
        token
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to load invoice details."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

// --- Late Payment Prediction API ---
export interface LatePaymentPredictionRequest {
    invoice_id: number;
    invoice_amount: number; // INR amount (backend will convert if >1000)
    invoice_month: number; // 1-12 derived from invoice_date
    invoice_dow: number; // 0=Mon … 6=Sun derived from invoice_date
    has_history: 0 | 1; // 1 if buyer historical features are available
    outstanding_amount_at_invoice: number; // source scale (₹000) – unknown set to 0
    outstanding_count_at_invoice: number; // unknown set to 0
    buyer_hist_late_rate?: number | null;
    buyer_hist_avg_delay_days?: number | null;
    buyer_hist_delay_std?: number | null;
    buyer_hist_max_delay?: number | null;
    country_code?: string | null;
    paperless_bill?: string | null;
}

export interface LatePaymentPredictionResponse {
    late_probability: number; // 0‑1
    predicted_label: number; // 0=on‑time, 1=late
}

export async function predictInvoiceLatePayment(
    token: string,
    invoiceId: number,
    payload: LatePaymentPredictionRequest,
): Promise<LatePaymentPredictionResponse> {
    const url = `${API_BASE_URL}/invoices/${invoiceId}/predict`;
    const response = await authFetch(url, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    if (!response.ok) {
        const errMsg = await getErrorMessage(response, "Prediction request failed");
        throw new ApiError(response.status, errMsg, errMsg);
    }
    return response.json();
}

export interface AutoLatePaymentPredictionResponse {
    late_probability: number;
    predicted_label: number;
    threshold: number;
    model_name: string;
    model_version: string;
    features_used: Record<string, number | string | null>;
    calibrated: boolean;
    scored_at: string;
}

export async function predictInvoiceLatePaymentAuto(
    token: string,
    invoiceId: number,
): Promise<AutoLatePaymentPredictionResponse> {
    const url = `${API_BASE_URL}/invoices/${encodeURIComponent(invoiceId)}/predict/auto`;

    const response = await authFetch(url, token, {
        method: "POST",
    });

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to predict late-payment risk for this invoice.",
        );

        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}

// ---------- Discount Optimizer API ----------
export interface DiscountRecommendation {
    invoice_id: number;
    buyer_id: string;
    invoice_amount: string; // Decimal serialized as string
    days_until_due: number;
    buyer_tier: string;
    offered_rate_pct: string; // Decimal serialized as string
    discount_amount: string; // Decimal serialized as string
    net_payable_if_accepted: string; // Decimal serialized as string
    requires_approval: boolean;
    status: string;
    p_late?: number | null;
    on_time_probability?: number | null;
    expected_benefit?: string | null;
    discount_cost?: string | null;
    ebv?: string | null;
    p_accept?: string | null;
    delay_cost_factor_used?: string | null;
    reasons?: string[];
}

export interface ExcludedDiscountInvoice {
    invoice_id: number;
    buyer_id: string;
    reasons: string[];
}

export interface LiquidityContext {
    status: string;
    forecast_status: string;
    effective_status: string;
    net_7d?: string | null;
    net_30d?: string | null;
    buffer_gap?: string | null;
    urgency_source: string;
    override_active: boolean;
    override_reason?: string | null;
    accuracy_note: string;
}

export interface DiscountRecommendationsResponse {
    business_date: string; // ISO date string
    week_start: string;
    week_end: string;
    is_urgent: boolean;
    urgency_source?: string;
    override_active?: boolean;
    model_used?: boolean;
    eligible_invoice_value: string;
    weekly_budget: string;
    existing_allocation: string;
    new_recommendation_total: string;
    remaining_budget: string;
    recommendations: DiscountRecommendation[];
    excluded_invoices: ExcludedDiscountInvoice[];
    liquidity?: LiquidityContext | null;
}

export interface DiscountOfferCreateRequest {
    invoice_id: number;
    buyer_id: string;
}

export interface DiscountOfferResponse {
    offer_id: string;
    invoice_id: number;
    buyer_id: string;
    offer_date: string;
    deadline_date: string;
    invoice_amount: string;
    offered_rate_pct: string;
    discount_amount: string;
    net_payable_if_accepted: string;
    days_accelerated: number;
    status: string;
    recommended_by: string;
    requires_approval: boolean;
    recommendation_payload: Record<string, unknown>;
}

export async function getDiscountRecommendations(
    token: string
): Promise<DiscountRecommendationsResponse> {
    const response = await authFetch(
        `${API_BASE_URL}/discounts/recommendations`,
        token
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to load discount recommendations."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function createDiscountOffer(
    token: string,
    payload: DiscountOfferCreateRequest
): Promise<DiscountOfferResponse> {
    const response = await authFetch(
        `${API_BASE_URL}/discounts/offers`,
        token,
        {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        }
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to create discount offer."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function approveDiscountOffer(
    token: string,
    offerId: string
): Promise<DiscountOfferResponse> {
    const response = await authFetch(
        `${API_BASE_URL}/discounts/offers/${encodeURIComponent(offerId)}/approve`,
        token,
        { method: "PUT" }
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to approve discount offer."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function rejectDiscountOffer(
    token: string,
    offerId: string,
    reason?: string
): Promise<DiscountOfferResponse> {
    const init: RequestInit = reason?.trim()
        ? {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ reason: reason.trim() }),
          }
        : { method: "PUT" };

    const response = await authFetch(
        `${API_BASE_URL}/discounts/offers/${encodeURIComponent(offerId)}/reject`,
        token,
        init
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to reject discount offer."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function rejectDiscountRecommendation(
    token: string,
    payload: { invoice_id: number; buyer_id: string; reason: string }
): Promise<DiscountOfferResponse> {
    const response = await authFetch(
        `${API_BASE_URL}/discounts/recommendations/reject`,
        token,
        {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                invoice_id: payload.invoice_id,
                buyer_id: payload.buyer_id,
                reason: payload.reason.trim(),
            }),
        }
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to reject discount recommendation."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

// ---------- RAG API ----------
export interface RagCitation {
    index: number;
    document_name: string;
    document_type: string;
    version: string;
    chunk_index: number;
}

export interface RagSourceChunk {
    document_name: string;
    document_type: string;
    version: string;
    chunk_index: number;
    chunk_text: string;
    distance: number;
}

export interface RagAnswerResponse {
    answer: string;
    citations: RagCitation[];
    source_chunks: RagSourceChunk[];
}

export async function askRagQuestion(
    token: string,
    query: string,
    limit = 5,
): Promise<RagAnswerResponse> {
    const response = await authFetch(
        `${API_BASE_URL}/rag/answer`,
        token,
        {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                query,
                limit,
            }),
        },
    );

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to generate a policy explanation.",
        );

        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}


// ---------- Forecast API ----------
export interface ForecastDayPoint {
    date: string;
    open_invoice_inflow?: string | null;
    pipeline_inflow?: string | null;
    expected_inflow: string;
    expected_outflow: string;
    net: string;
    cumulative_balance: string;
}

export interface ForecastHorizonSummary {
    id?: number | null;
    company_id?: number | null;
    forecast_date?: string | null;
    horizon_days: number;
    expected_inflow: string;
    expected_outflow: string;
    net?: string | null;
    net_liquidity: string;
    min_balance?: string | null;
    liquidity_gap: string;
    status: string;
    confidence_score?: number | null;
    model_version?: string | null;
    created_at?: string | null;
}

export interface CashForecastResponse {
    company_id: number;
    as_of: string;
    opening_balance: string;
    min_cash_buffer: string;
    buffer_gap: string;
    avg_late_days: number;
    daily_outflow: string;
    include_pipeline: boolean;
    net_7d: string;
    net_30d: string;
    min_balance_30d: string;
    status: string;
    forecast_status: string;
    effective_status: string;
    model_used: boolean;
    model_version: string;
    override_active: boolean;
    override_reason?: string | null;
    urgency_source: string;
    assumptions: string[];
    series: ForecastDayPoint[];
    horizons?: ForecastHorizonSummary[] | null;
    accuracy_note: string;
}

export interface ForecastOverrideRequest {
    urgency_override: "URGENT" | "WATCH" | "HEALTHY" | null;
    reason: string;
}

export interface ForecastOverrideResponse {
    urgency_override: string | null;
    override_active: boolean;
    reason: string;
    updated_by: string;
}

export async function getForecast(token: string): Promise<CashForecastResponse> {
    const response = await authFetch(`${API_BASE_URL}/forecast`, token);
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to load cash flow forecast.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function refreshForecast(token: string): Promise<CashForecastResponse> {
    const response = await authFetch(`${API_BASE_URL}/forecast/refresh`, token, {
        method: "POST",
    });
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to refresh cash flow forecast.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function getLatestForecast(token: string): Promise<CashForecastResponse> {
    const response = await authFetch(`${API_BASE_URL}/forecast/latest`, token);
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to load latest persisted forecast.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function setForecastOverride(
    token: string,
    payload: ForecastOverrideRequest
): Promise<ForecastOverrideResponse> {
    const response = await authFetch(`${API_BASE_URL}/forecast/override`, token, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to update forecast override.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

// ---------- Settings API ----------
export interface BusinessRuleItem {
    key: string;
    value: unknown;
    default: unknown;
    editable: boolean;
    source: "locked" | "assumption";
    spec_reference: string;
    updated_by?: string | null;
    updated_at?: string | null;
}

export interface BusinessRulesResponse {
    rules: BusinessRuleItem[];
}

export interface AuditLogEntry {
    id: number;
    user_id?: number | null;
    user_email?: string | null;
    action: string;
    entity_type: string;
    entity_id?: string | null;
    old_status?: unknown;
    new_status?: unknown;
    payload_summary: string;
    created_at: string;
}

export interface AuditLogsResponse {
    total: number;
    limit: number;
    offset: number;
    items: AuditLogEntry[];
}

export interface AuditLogFilters {
    action?: string;
    user_id?: number;
    from?: string;
    to?: string;
    limit?: number;
    offset?: number;
}

export interface SystemInfoResponse {
    business_as_of_date: string;
    business_as_of_source: string;
    payment_model: {
        model_id: string;
        version: string;
        threshold: number;
        preliminary: boolean;
        metrics_label: string;
        test_metrics: {
            roc_auc?: number | null;
            brier?: number | null;
            recall?: number | null;
        };
    };
    forecast_model: {
        model_version: string;
        accuracy_note: string;
    };
    counts: {
        invoices: number;
        open_invoices: number;
        buyers: number;
        discount_offers_by_status: Record<string, number>;
    };
    alembic_head?: string | null;
    ai_models: {
        embedding_model: string;
        llm_model: string;
    };
}

export interface SettingsUserItem {
    id: number;
    username: string;
    email?: string | null;
    role: "admin" | "finance_manager" | "analyst" | string;
    is_active: boolean;
    created_at: string;
}

export interface SettingsUsersResponse {
    users: SettingsUserItem[];
}

export async function getBusinessRules(token: string): Promise<BusinessRulesResponse> {
    const response = await authFetch(`${API_BASE_URL}/settings/business-rules`, token);
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to load business rules.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function updateBusinessRule(
    token: string,
    key: string,
    payload: { value: unknown; reason: string }
): Promise<BusinessRuleItem> {
    const response = await authFetch(
        `${API_BASE_URL}/settings/business-rules/${encodeURIComponent(key)}`,
        token,
        {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        }
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to update business rule.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function getAuditLogs(
    token: string,
    filters: AuditLogFilters = {}
): Promise<AuditLogsResponse> {
    const params = new URLSearchParams();
    if (filters.action) params.set("action", filters.action);
    if (filters.user_id != null) params.set("user_id", String(filters.user_id));
    if (filters.from) params.set("from", filters.from);
    if (filters.to) params.set("to", filters.to);
    if (filters.limit != null) params.set("limit", String(filters.limit));
    if (filters.offset != null) params.set("offset", String(filters.offset));

    const qs = params.toString();
    const response = await authFetch(
        `${API_BASE_URL}/settings/audit-logs${qs ? `?${qs}` : ""}`,
        token
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to load audit logs.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function getSystemInfo(token: string): Promise<SystemInfoResponse> {
    const response = await authFetch(`${API_BASE_URL}/settings/system-info`, token);
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to load system info.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function getSettingsUsers(token: string): Promise<SettingsUsersResponse> {
    const response = await authFetch(`${API_BASE_URL}/settings/users`, token);
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to load users.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function updateUserRole(
    token: string,
    userId: number,
    payload: { role: "admin" | "finance_manager" | "analyst"; reason: string }
): Promise<SettingsUserItem> {
    const response = await authFetch(
        `${API_BASE_URL}/settings/users/${userId}/role`,
        token,
        {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        }
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to update user role.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function createSettingsUser(
    token: string,
    payload: {
        username: string;
        email?: string | null;
        password: string;
        role: "admin" | "finance_manager" | "analyst";
    }
): Promise<SettingsUserItem> {
    const response = await authFetch(`${API_BASE_URL}/settings/users`, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to create user.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export async function deleteSettingsUser(
    token: string,
    userId: number,
    reason?: string
): Promise<SettingsUserItem> {
    const qs = reason?.trim() ? `?reason=${encodeURIComponent(reason.trim())}` : "";
    const response = await authFetch(
        `${API_BASE_URL}/settings/users/${userId}${qs}`,
        token,
        {
            method: "DELETE",
        }
    );
    if (!response.ok) {
        const errorMsg = await getErrorMessage(response, "Unable to remove user.");
        throw new ApiError(response.status, errorMsg, errorMsg);
    }
    return response.json();
}

export type AssistantIntent =
    | "policy_qa"
    | "explain_recommendation"
    | "liquidity_status"
    | "action_request";

export type AssistantRetrievalMode = "reranked" | "vector_only";

export interface AssistantHistoryTurn {
    role: "user" | "assistant";
    content: string;
}

export interface AssistantChatRequest {
    message: string;
    history?: AssistantHistoryTurn[];
}

export interface AssistantCitation {
    document_name: string;
    section: string | null;
    version: string;
    snippet: string;
}

export interface AssistantChatResponse {
    answer: string;
    intent: AssistantIntent;
    refused: boolean;
    citations: AssistantCitation[];
    data_used: Record<string, unknown> | null;
    model_used: string;
    retrieval_mode: AssistantRetrievalMode;
    disclaimer: string;
}

export async function postAssistantChat(
    token: string,
    payload: AssistantChatRequest
): Promise<AssistantChatResponse> {
    const response = await authFetch(`${API_BASE_URL}/assistant/chat`, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            message: payload.message,
            history: (payload.history ?? []).slice(-6),
        }),
    });

    if (!response.ok) {
        const errorMsg = await getErrorMessage(
            response,
            "Unable to get a response from the assistant."
        );
        throw new ApiError(response.status, errorMsg, errorMsg);
    }

    return response.json();
}
