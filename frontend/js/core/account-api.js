export class AccountError extends Error {
    constructor(status, message) {
        super(message);
        this.status = status;
    }
}

function csrfToken() {
    const cookie = document.cookie
        .split(";")
        .map(value => value.trim())
        .find(value => value.startsWith("devmind_csrf="));

    return cookie ? cookie.slice("devmind_csrf=".length) : "";
}

export async function accountRequest(path, method = "GET", payload) {
    const headers = {"Accept": "application/json"};

    if (payload !== undefined) {
        headers["Content-Type"] = "application/json";
    }

    const isAuthEntry = path === "/auth/login" ||
                        path === "/auth/register";

    if (method !== "GET" && !isAuthEntry) {
        const token = csrfToken();

        if (!token) {
            throw new AccountError(
                403, "Session verification is missing. Sign in again."
            );
        }

        headers["X-CSRF-Token"] = token;
    }

    let response;

    try {
        response = await fetch("/api/v1" + path, {
            method,
            headers,
            credentials: "same-origin",
            cache: "no-store",
        signal: AbortSignal.timeout(15000),
            redirect: "error",
            body: payload === undefined
                ? undefined
                : JSON.stringify(payload)
        });
    } catch {
        throw new AccountError(0, "Unable to reach DevMind. Try again.");
    }

    if (!response.ok) {
        const messages = {
            401: isAuthEntry
                ? "Incorrect email or password."
                : "Your session has expired. Sign in again.",
            403: "This action is not permitted or session verification failed.",
            404: "The requested resource was not found.",
            409: "This account or membership already exists.",
            422: "Please check the information you entered.",
            429: "Too many attempts. Please wait before trying again."
        };

        if (response.status === 401 && !isAuthEntry &&
            location.pathname === "/workspace") {
            location.replace("/auth");
        }

        throw new AccountError(
            response.status,
            messages[response.status] ||
                "The request could not be completed."
        );
    }

    return response.json();
}

export const accountAPI = {
    register: payload => accountRequest("/auth/register", "POST", payload),
    login: payload => accountRequest("/auth/login", "POST", payload),
    me: () => accountRequest("/auth/me"),
    logout: () => accountRequest("/auth/logout", "POST"),
    workspaces: () => accountRequest("/workspaces"),
    createWorkspace: payload =>
        accountRequest("/workspaces", "POST", payload),
    updateWorkspace: (id, payload) =>
        accountRequest(`/workspaces/${encodeURIComponent(id)}`, "PATCH", payload),
    deleteWorkspace: id =>
        accountRequest(`/workspaces/${encodeURIComponent(id)}`, "DELETE"),
    members: id =>
        accountRequest(`/workspaces/${encodeURIComponent(id)}/members`),
    addMember: (id, payload) =>
        accountRequest(`/workspaces/${encodeURIComponent(id)}/members`, "POST", payload),
    updateMember: (id, user, payload) =>
        accountRequest(
            `/workspaces/${encodeURIComponent(id)}/members/${encodeURIComponent(user)}`,
            "PATCH", payload
        ),
    removeMember: (id, user) =>
        accountRequest(
            `/workspaces/${encodeURIComponent(id)}/members/${encodeURIComponent(user)}`,
            "DELETE"
        )
};
