import {AccountError} from "./account-api.js";

async function request(path, method = "GET", payload) {
    const headers = {"Accept": "application/json"};
    let body;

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

    if (payload instanceof FormData) {
        body = payload;
    } else if (payload !== undefined) {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify(payload);
    }

    let response;

    try {
        response = await fetch("/api/v1" + path, {
            method,
            headers,
            body,
            credentials: "same-origin",
            cache: "no-store",
            redirect: "error",
            signal: AbortSignal.timeout(
                path.includes("/import/") ? 180000 : 15000
            )
        });
    } catch {
        throw new AccountError(
            0,
            "Request interrupted. Refresh before retrying an import."
        );
    }

    if (!response.ok) {
        if (response.status === 401) {
            location.replace("/auth");
        }

        const messages = {
            401: "Your session has expired.",
            403: "You do not have permission for this action.",
            404: "Repository or workspace not found.",
            409: "Repository or workspace storage limit reached.",
            413: "The uploaded archive is too large.",
            415: "Only ZIP archives are supported.",
            422: "Import or validation failed. Check the repository, branch, credentials or archive.",
            429: "Too many requests. Try again later."
        };

        let message = messages[response.status] ||
            "The repository request failed.";

        if (response.status === 422) {
            try {
                const payload = await response.json();
                const detail = payload?.error?.message;

                if (typeof detail === "string" &&
                    detail.length <= 300 &&
                    detail !== "Request could not be completed") {
                    message = detail;
                }
            } catch {
                // Preserve the safe fallback message.
            }
        }

        throw new AccountError(response.status, message);
    }

    return response.json();
}

const encode = encodeURIComponent;

const base = workspace =>
    `/workspaces/${encode(workspace)}/repositories`;

const repo = (workspace, repository) =>
    `${base(workspace)}/${encode(repository)}`;

export const repositoryAPI = {
    list: workspace =>
        request(base(workspace) + "?limit=100"),

    details: (workspace, repository) =>
        request(repo(workspace, repository)),

    importZip: (workspace, payload) =>
        request(base(workspace) + "/import/zip", "POST", payload),

    importGitHub: (workspace, payload) =>
        request(base(workspace) + "/import/github", "POST", payload),

    update: (workspace, repository, payload) =>
        request(repo(workspace, repository), "PATCH", payload),

    remove: (workspace, repository) =>
        request(repo(workspace, repository), "DELETE"),

    files: (workspace, repository, offset = 0) =>
        request(
            repo(workspace, repository) +
            `/files?limit=500&offset=${offset}`
        ),

    source: (workspace, repository, file) =>
        request(
            repo(workspace, repository) +
            `/files/${encode(file)}`
        ),

    statistics: (workspace, repository) =>
        request(repo(workspace, repository) + "/statistics")
};
