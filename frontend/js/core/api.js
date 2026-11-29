export async function request(path, options = {}) {
    const response = await fetch(path, {
        ...options,
        credentials: "same-origin",
        cache: "no-store",
        signal: options.signal || AbortSignal.timeout(8000),
        headers: {
            Accept: "application/json",
            ...options.headers
        }
    });

    if (!response.ok) {
        throw new Error(`Request failed (${response.status})`);
    }

    return response.json();
}

export const api = {
    health: () => request("/api/v1/system/health"),
    providers: () => request("/api/v1/system/providers")
};
