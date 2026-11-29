import {AccountError} from "./account-api.js";

const enc = encodeURIComponent;

async function request(path, method = "GET", payload, signal) {
    const headers = {"Accept": "application/json"};

    if (method !== "GET") {
        const cookie = document.cookie.split(";")
            .map(item => item.trim())
            .find(item => item.startsWith("devmind_csrf="));

        if (!cookie) {
            throw new AccountError(403, "Sign in again.");
        }

        headers["X-CSRF-Token"] =
            cookie.slice("devmind_csrf=".length);
    }

    if (payload !== undefined) {
        headers["Content-Type"] = "application/json";
    }

    const timeout = AbortSignal.timeout(
        path.endsWith("/messages") ? 240000 : 30000
    );

    const response = await fetch("/api/v1" + path, {
        method,
        headers,
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        signal: signal
            ? AbortSignal.any([signal, timeout])
            : timeout,
        body: payload === undefined
            ? undefined : JSON.stringify(payload)
    });

    if (!response.ok) {
        if (response.status === 401) {
            location.replace("/auth");
        }

        const messages = {
            403: "Permission or session verification failed.",
            404: "Conversation no longer available.",
            409: "Conversation changed or its storage limit was reached.",
            413: "Request is too large.",
            422: "Please check your question.",
            429: "Assistant is busy or rate limited. Try again shortly.",
            503: "Assistant response unavailable."
        };

        throw new AccountError(
            response.status,
            messages[response.status] || "Assistant request failed."
        );
    }

    return response.status === 204
        ? null : response.json();
}

const base = w =>
    `/workspaces/${enc(w)}/assistant/chats`;

const chat = (w, id) =>
    `${base(w)}/${enc(id)}`;

export const assistantAPI = {
    list: w => request(base(w)),
    create: (w, payload) =>
        request(base(w), "POST", payload),
    detail: (w, id) => request(chat(w, id)),
    rename: (w, id, title) =>
        request(chat(w, id), "PATCH", {title}),
    remove: (w, id) =>
        request(chat(w, id), "DELETE"),
    send: (w, id, payload, signal) =>
        request(chat(w, id) + "/messages", "POST", payload, signal)
};
