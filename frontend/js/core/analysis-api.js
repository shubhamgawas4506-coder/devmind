import {AccountError} from "./account-api.js";

const base = (workspace, repository) =>
    `/api/v1/workspaces/${encodeURIComponent(workspace)}/repositories/${encodeURIComponent(repository)}/analyses`;

async function request(path, method = "GET") {
    const headers = {Accept: "application/json"};

    if (method !== "GET") {
        const cookie = document.cookie.split(";")
            .map(value => value.trim())
            .find(value => value.startsWith("devmind_csrf="));

        if (!cookie) {
            throw new AccountError(403, "Sign in again to continue.");
        }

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
                method === "POST" ? 180000 : 30000
            )
        });
    } catch {
        throw new AccountError(
            0, "Request interrupted. Refresh history before retrying."
        );
    }

    if (!response.ok) {
        if (response.status === 401) location.replace("/auth");

        const messages = {
            403: "You do not have permission for this action.",
            404: "Repository or analysis not found.",
            409: "Analysis capacity reached or another operation conflicts.",
            422: "This repository could not be analyzed.",
            429: "Too many analysis requests. Please wait."
        };

        throw new AccountError(
            response.status,
            messages[response.status] || "Analysis request failed."
        );
    }

    return response.json();
}

export const analysisAPI = {
    history: (w, r) => request(base(w, r)),
    latest: (w, r) => request(base(w, r) + "/latest"),
    details: (w, r, a) =>
        request(base(w, r) + "/" + encodeURIComponent(a)),
    run: (w, r) => request(base(w, r), "POST")
};
