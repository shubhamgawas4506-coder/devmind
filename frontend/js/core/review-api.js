import {AccountError} from "./account-api.js";

const base = (w, r) =>
    `/api/v1/workspaces/${encodeURIComponent(w)}/repositories/${encodeURIComponent(r)}/reviews`;

async function request(path, payload) {
    const method = payload === undefined ? "GET" : "POST";
    const headers = {Accept: "application/json"};

    if (method === "POST") {
        const cookie = document.cookie.split(";")
            .map(value => value.trim())
            .find(value => value.startsWith("devmind_csrf="));

        if (!cookie) {
            throw new AccountError(403, "Sign in again to continue.");
        }

        headers["Content-Type"] = "application/json";
        headers["X-CSRF-Token"] =
            cookie.slice("devmind_csrf=".length);
    }

    let response;

    try {
        response = await fetch(path, {
            method,
            headers,
            credentials: "same-origin",
            cache: "no-store",
            redirect: "error",
            signal: AbortSignal.timeout(
                method === "POST" ? 240000 : 30000
            ),
            body: payload === undefined
                ? undefined : JSON.stringify(payload)
        });
    } catch {
        throw new AccountError(
            0,
            "Request interrupted. Refresh review history before retrying."
        );
    }

    if (response.status === 401) {
        location.replace("/auth");
        throw new AccountError(401, "Session expired.");
    }

    if (!response.ok) {
        const messages = {
            403: "Permission denied or session verification failed.",
            404: "Repository, source file or review not found.",
            409: "Review conflict, changed source or review capacity reached.",
            413: "Review request is too large.",
            422: "Invalid review scope or source baseline.",
            429: "Review rate limit reached. Please wait."
        };

        throw new AccountError(
            response.status,
            messages[response.status] || "Review request failed."
        );
    }

    return response.json();
}

export const reviewAPI = {
    history: (w, r) => request(base(w, r)),
    details: (w, r, id) =>
        request(base(w, r) + "/" + encodeURIComponent(id)),
    run: (w, r, payload) =>
        request(base(w, r), payload),
    sourceHash: (w, r, paths) =>
        request(base(w, r) + "/source-hash", {
            scope: "files",
            paths,
            allow_cloud: false
        })
};
