export class AIError extends Error {
    constructor(status, code, attempts = []) {
        super(code);
        this.status = status;
        this.code = code;
        this.attempts = attempts;
    }
}

async function request(path, payload, signal) {
    const method = payload === undefined ? "GET" : "POST";
    const headers = {"Accept": "application/json"};

    if (method === "POST") {
        const cookie = document.cookie
            .split(";")
            .map(value => value.trim())
            .find(value => value.startsWith("devmind_csrf="));

        if (!cookie) {
            throw new AIError(403, "session_verification_required");
        }

        headers["Content-Type"] = "application/json";
        headers["X-CSRF-Token"] =
            cookie.slice("devmind_csrf=".length);
    }

    const timeout = AbortSignal.timeout(
        method === "GET" ? 15000 : 210000
    );

    let response;

    try {
        response = await fetch("/api/v1/ai" + path, {
            method,
            headers,
            credentials: "same-origin",
            cache: "no-store",
            redirect: "error",
            signal: signal
                ? AbortSignal.any([signal, timeout])
                : timeout,
            body: payload === undefined
                ? undefined
                : JSON.stringify(payload)
        });
    } catch {
        throw new AIError(
            0,
            signal?.aborted ? "cancelled" : "connection_or_timeout"
        );
    }

    if (response.status === 401) {
        location.replace("/auth");
        throw new AIError(401, "session_expired");
    }

    let data;

    try {
        data = await response.json();
    } catch {
        throw new AIError(response.status, "invalid_response");
    }

    if (!response.ok) {
        throw new AIError(
            response.status,
            data.error?.code || "request_failed",
            data.error?.attempts || []
        );
    }

    return data;
}

export const aiAPI = {
    providers: signal =>
        request("/providers", undefined, signal),

    generate: (payload, signal) =>
        request("/generate", payload, signal),

    embeddings: (payload, signal) =>
        request("/embeddings", payload, signal)
};
