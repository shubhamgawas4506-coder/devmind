let current = null;

function el(tag, cls, value) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (value !== undefined) node.textContent = value;
    return node;
}

function button(label, action) {
    const node = el("button", "button button-small", label);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
}

function format(value, suffix = "") {
    return value == null
        ? "Unavailable"
        : Number(value).toLocaleString() + suffix;
}

function uptime(seconds) {
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor(seconds % 86400 / 3600);
    const minutes = Math.floor(seconds % 3600 / 60);
    return `${days}d ${hours}h ${minutes}m ${seconds % 60}s`;
}

function panel(title, note) {
    const node = el("section", "dm-mon-panel");
    node.append(el("h2", "", title));
    if (note) node.append(el("p", "dm-mon-muted", note));
    return node;
}

function metric(label, value, note) {
    const node = el("article", "dm-mon-metric");
    node.append(
        el("span", "dm-mon-muted", label),
        el("strong", "", value),
        el("small", "dm-mon-muted", note)
    );
    return node;
}

function table(headers, rows) {
    const wrapper = el("div", "dm-mon-table-wrap");
    const node = el("table", "dm-mon-table");
    const head = el("thead");
    const tr = el("tr");

    headers.forEach(value => tr.append(el("th", "", value)));
    head.append(tr);

    const body = el("tbody");

    rows.forEach(values => {
        const row = el("tr");
        values.forEach(value => row.append(el("td", "", value)));
        body.append(row);
    });

    node.append(head, body);
    wrapper.append(node);
    return wrapper;
}

function performanceChart(history) {
    const chart = el("div", "dm-mon-chart");
    const max = Math.max(
        1, ...history.map(item => item.average_ms ?? 0)
    );

    history.forEach(item => {
        const column = el("div", "dm-mon-column");
        const track = el("div", "dm-mon-track");
        const bar = el("div", "dm-mon-bar");

        if (item.average_ms !== null) {
            bar.style.height =
                Math.max(2, item.average_ms / max * 100) + "%";
        } else {
            bar.style.height = "0%";
        }

        const label = new Date(
            item.timestamp * 1000
        ).toLocaleTimeString([], {
            hour: "2-digit", minute: "2-digit"
        });

        const description =
            `${label}: ${format(item.average_ms, " ms")}; ` +
            `${item.requests} requests`;

        column.title = description;
        column.setAttribute("aria-label", description);

        track.append(bar);
        column.append(track, el("small", "", label));
        chart.append(column);
    });

    return chart;
}

function render(state, data) {
    const m = data.metrics;
    const a = data.ai_usage;
    const cards = el("div", "dm-mon-grid");

    cards.append(
        metric("Backend", "Online", "Live response"),
        metric("Uptime", uptime(m.uptime_seconds), "Current process"),
        metric("API requests", format(m.total_requests), "Since process start"),
        metric("Average latency", format(m.average_ms, " ms"), "Retained 60-minute sample"),
        metric("P95 latency", format(m.p95_ms, " ms"), "95th percentile"),
        metric("Server error rate", format(m.error_rate, "%"), "HTTP 5xx only"),
        metric("PostgreSQL", data.database.status, format(data.database.latency_ms, " ms")),
        metric("Available RAM", format(data.available_ram_mb, " MB"), "System-wide free memory"),
        metric("AI allowance", a.daily_remaining == null
            ? "Unavailable"
            : `${a.daily_remaining} / ${a.daily_limit}`,
            "Shared daily requests remaining"),
        metric("Client errors", format(m.window_client_errors), "HTTP 4xx in retained sample")
    );

    const chart = panel(
        "API performance",
        "Average response time in five-minute intervals. Empty intervals have no samples."
    );
    chart.append(performanceChart(m.history));

    const warnings = panel("Reliability warnings");

    if (!data.warnings.length) {
        warnings.append(el(
            "p", "dm-mon-good",
            "No configured warning thresholds exceeded."
        ));
    } else {
        data.warnings.forEach(message => warnings.append(
            el("p", "dm-mon-warning", message)
        ));
    }

    const endpoints = panel(
        "Slow endpoints",
        "Ranked by measured average response time."
    );

    endpoints.append(m.slow_endpoints.length
        ? table(
            ["Endpoint", "Requests", "Average", "Maximum"],
            m.slow_endpoints.map(item => [
                item.endpoint,
                item.requests,
                format(item.average_ms, " ms"),
                format(item.maximum_ms, " ms")
            ])
        )
        : el("p", "dm-mon-muted", "No API traffic recorded yet.")
    );

    const errors = panel(
        "Recent HTTP errors",
        "Sanitized route templates only. No request bodies or credentials."
    );

    errors.append(m.recent_errors.length
        ? table(
            ["Time", "Method", "Endpoint", "Status", "Latency"],
            m.recent_errors.map(item => [
                new Date(item.timestamp * 1000).toLocaleTimeString(),
                item.method,
                item.route,
                item.status,
                format(item.duration_ms, " ms")
            ])
        )
        : el("p", "dm-mon-muted", "No recorded HTTP errors.")
    );

    const persistent = data.persistent || {};

    const history = panel(
        "Historical performance",
        "Latest retained hourly snapshots, stored for up to 30 days."
    );

    const rows = (persistent.history || []).slice(-24).reverse();

    history.append(rows.length
        ? table(
            ["Sample time", "Requests", "Average", "P95", "Error rate"],
            rows.map(item => [
                new Date(item.sampled_at * 1000).toLocaleString(),
                item.requests,
                format(item.average_ms, " ms"),
                format(item.p95_ms, " ms"),
                format(item.error_rate, "%")
            ])
        )
        : el("p", "dm-mon-muted",
            persistent.status === "unavailable"
                ? "Persistent storage unavailable."
                : "No historical samples yet.")
    );

    const incidents = panel(
        "Incident history",
        "Recorded reliability warnings, grouped by hour."
    );

    incidents.append((persistent.incidents || []).length
        ? table(
            ["Last observed", "Incident", "Observations"],
            persistent.incidents.map(item => [
                new Date(item.last_seen * 1000).toLocaleString(),
                item.message,
                item.observations
            ])
        )
        : el("p", "dm-mon-muted",
            "No retained incidents.")
    );

    state.body.replaceChildren(
        cards, chart, warnings, endpoints, errors,
        history, incidents
    );

    state.status.textContent =
        "Updated " + new Date(data.generated_at).toLocaleTimeString() +
        " | " + m.window_requests + " retained requests";
}

async function refresh(state) {
    if (current !== state || state.busy) return;

    state.busy = true;
    state.refresh.disabled = true;
    state.controller = new AbortController();

    try {
        const response = await fetch("/api/v1/monitoring", {
            credentials: "same-origin",
            cache: "no-store",
            redirect: "error",
            signal: AbortSignal.any([
                state.controller.signal,
                AbortSignal.timeout(30000)
            ])
        });

        if (!response.ok) {
            throw new Error(response.status === 403
                ? "Monitoring requires the configured operator account."
                : `Monitoring unavailable (HTTP ${response.status}).`);
        }

        const data = await response.json();

        if (current !== state) return;

        state.data = data;
        state.export.disabled = false;
        render(state, data);

    } catch (error) {
        if (current !== state) return;

        state.data = null;
        state.export.disabled = true;
        state.body.replaceChildren(
            el("p", "dm-mon-warning", error.message)
        );
        state.status.textContent = "Live data unavailable";

    } finally {
        state.busy = false;
        state.refresh.disabled = false;
    }
}

export function unmountMonitoring() {
    if (!current) return;

    clearInterval(current.timer);
    current.controller?.abort();
    current = null;
}

export function mountMonitoring(root) {
    unmountMonitoring();

    const state = {
        busy: false,
        data: null,
        controller: null
    };

    current = state;

    const shell = el("div", "dm-mon");
    const heading = el("header", "dm-mon-heading");
    const title = el("div");

    title.append(
        el("div", "eyebrow", "DevMind Operations"),
        el("h1", "", "Monitoring"),
        el("p", "dm-mon-muted",
            "Live operational health and API reliability.")
    );

    const actions = el("div", "dm-mon-actions");

    state.refresh = button("Refresh now", () => refresh(state));

    state.export = button("Export report", () => {
        if (!state.data) return;

        const blob = new Blob(
            [JSON.stringify(state.data, null, 2)],
            {type: "application/json"}
        );

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = "devmind-monitoring.json";
        link.click();

        setTimeout(() => URL.revokeObjectURL(url), 1000);
    });

    state.export.disabled = true;

    const auto = el("label", "dm-mon-auto");
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = true;

    auto.append(check, document.createTextNode(" Auto-refresh"));

    actions.append(state.refresh, state.export, auto);
    heading.append(title, actions);

    state.status = el("p", "dm-mon-muted", "Collecting metrics...");
    state.status.setAttribute("role", "status");

    state.body = el("div", "dm-mon-body");

    shell.append(
        heading,
        el("p", "dm-mon-notice",
            "Live counters reset on restart. Historical snapshots are retained. " +
            "External applications are not monitored."),
        state.status,
        state.body
    );

    root.replaceChildren(shell);

    state.timer = setInterval(() => {
        if (check.checked && !document.hidden) refresh(state);
    }, 15000);

    refresh(state);
}
