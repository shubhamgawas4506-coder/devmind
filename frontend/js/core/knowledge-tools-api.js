async function request(workspace, repository, endpoint, method = "GET", payload) {
    const headers = {Accept: "application/json"};

    if (method !== "GET") {
        const cookie = document.cookie.split(";")
            .map(item => item.trim())
            .find(item => item.startsWith("devmind_csrf="));

        if (!cookie) throw new Error("Sign in again to continue.");

        headers["X-CSRF-Token"] = cookie.slice("devmind_csrf=".length);
    }

    if (payload !== undefined) {
        headers["Content-Type"] = "application/json";
    }

    const base = "/api/v1/workspaces/" +
        encodeURIComponent(workspace) + "/repositories/" +
        encodeURIComponent(repository);

    const response = await fetch(base + endpoint, {
        method,
        headers,
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(60000),
        body: payload === undefined ? undefined : JSON.stringify(payload)
    });

    if (!response.ok) {
        if (response.status === 401) location.replace("/auth");

        const messages = {
            403: "Access denied or session verification failed.",
            404: "Repository or memory record not found.",
            409: "Memory capacity reached or conflicting operation.",
            422: "Check the information you entered.",
            429: "Too many requests. Please wait."
        };

        throw new Error(messages[response.status] ||
            "Request failed (" + response.status + ").");
    }

    return response.status === 204 ? null : response.json();
}

export const knowledgeToolsAPI = {
    documentation: (w, r) => request(w, r, "/documentation"),
    memories: (w, r) => request(w, r, "/memory"),
    create: (w, r, data) => request(w, r, "/memory", "POST", data),
    update: (w, r, id, data) =>
        request(w, r, "/memory/" + encodeURIComponent(id), "PATCH", data),
    remove: (w, r, id) =>
        request(w, r, "/memory/" + encodeURIComponent(id), "DELETE")
};
