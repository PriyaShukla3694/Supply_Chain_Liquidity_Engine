import test from "node:test";
import assert from "node:assert/strict";
import { ApiError, postAssistantChat } from "../src/api.ts";

function installMockStorage(): void {
    const store = new Map<string, string>();
    Object.defineProperty(globalThis, "localStorage", {
        configurable: true,
        value: {
            getItem: (k: string) => store.get(k) ?? null,
            setItem: (k: string, v: string) => void store.set(k, v),
            removeItem: (k: string) => void store.delete(k),
        },
    });
    Object.defineProperty(globalThis, "window", {
        configurable: true,
        value: {
            dispatchEvent: () => true,
        },
    });
}

test("postAssistantChat caps history to last 6 turns and sends bearer token", async () => {
    installMockStorage();
    let capturedUrl = "";
    let capturedAuth = "";
    let capturedBody: { message: string; history: Array<{ role: string; content: string }> } | null = null;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        capturedUrl = String(input);
        const headers = new Headers(init?.headers);
        capturedAuth = headers.get("Authorization") ?? "";
        capturedBody = JSON.parse(String(init?.body ?? "{}"));
        return new Response(
            JSON.stringify({
                answer: "Tier B max discount is 1.0%.",
                intent: "policy_qa",
                refused: false,
                citations: [],
                data_used: null,
                model_used: "openai/gpt-oss-120b",
                retrieval_mode: "reranked",
                disclaimer: "AI-generated explanation; the optimizer and policy documents are the source of truth",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
        );
    }) as typeof fetch;

    const history = Array.from({ length: 8 }, (_, idx) => ({
        role: (idx % 2 === 0 ? "user" : "assistant") as "user" | "assistant",
        content: `turn-${idx + 1}`,
    }));

    const res = await postAssistantChat("tok-123", {
        message: "What is the max discount for Tier B?",
        history,
    });

    assert.equal(capturedUrl, "http://localhost:8000/assistant/chat");
    assert.equal(capturedAuth, "Bearer tok-123");
    assert.ok(capturedBody);
    assert.equal(capturedBody.history.length, 6);
    assert.equal(capturedBody.history[0]?.content, "turn-3");
    assert.equal(res.intent, "policy_qa");
    assert.equal(res.refused, false);
});

test("postAssistantChat throws ApiError with status 403 and 503 on error responses", async () => {
    installMockStorage();

    globalThis.fetch = (async () =>
        new Response(JSON.stringify({ detail: "Forbidden" }), {
            status: 403,
            headers: { "Content-Type": "application/json" },
        })) as typeof fetch;

    await assert.rejects(
        () => postAssistantChat("tok-123", { message: "Explain invoice 900001148" }),
        (err: unknown) => err instanceof ApiError && err.status === 403
    );

    globalThis.fetch = (async () =>
        new Response(JSON.stringify({ detail: "LLM unavailable" }), {
            status: 503,
            headers: { "Content-Type": "application/json" },
        })) as typeof fetch;

    await assert.rejects(
        () => postAssistantChat("tok-123", { message: "What is the max discount?" }),
        (err: unknown) => err instanceof ApiError && err.status === 503
    );
});
