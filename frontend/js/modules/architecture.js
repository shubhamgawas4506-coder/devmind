import {repositoryAPI} from "../core/repository-api.js";
import {analysisAPI} from "../core/analysis-api.js";
import {dependencyGraph} from "./dependency-graph.js";

let root = null;
let workspace = null;
let generation = 0;
let request = 0;

function el(tag, cls = "", text = "") {
    const item = document.createElement(tag);
    item.className = cls;
    item.textContent = String(text);
    return item;
}

function button(text, action) {
    const item = el("button", "dm-secondary", text);
    item.type = "button";
    item.addEventListener("click", action);
    return item;
}

function panel(title) {
    const item = el("section", "da-panel");
    item.append(el("h2", "", title));
    return item;
}

function metric(label, value) {
    const item = el("article", "da-metric");
    item.append(el("small", "", label), el("strong", "", value));
    return item;
}

function alive(version) {
    return generation === version && root?.isConnected &&
        location.hash === "#architecture";
}

function download(name, content, type) {
    const url = URL.createObjectURL(new Blob([content], {type}));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function unmountArchitecture() {
    generation++;
    request++;
    root = null;
}

export function mountArchitecture(container) {
    root = container;
    const version = ++generation;

    root.innerHTML = `
        <div class="page-heading">
            <div>
                <div class="eyebrow">Engineering / Architecture</div>
                <h1>System architecture</h1>
                <p>Explore module dependencies, coupling and structural relationships.</p>
            </div>
        </div>
        <div class="da-toolbar"></div>
        <p class="da-status" role="status" aria-live="polite"></p>
        <div class="da-results"></div>
    `;

    loadRepositories(version);
}

function status(text) {
    const item = root?.querySelector(".da-status");
    if (item) item.textContent = text;
}

async function loadRepositories(version) {
    const workspaceId = workspace?.id ||
        document.querySelector("#dm-workspace-select")?.value;

    if (!workspaceId) {
        status("Select a workspace to explore architecture.");
        return;
    }

    status("Loading repositories...");

    try {
        const repos = await repositoryAPI.list(workspaceId);
        if (!alive(version)) return;

        if (!repos.length) {
            status("Import a repository to begin.");
            return;
        }

        const picker = el("select", "da-input");
        picker.setAttribute("aria-label", "Architecture repository");

        for (const repo of repos) {
            picker.add(new Option(repo.name, repo.id));
        }

        const toolbar = root.querySelector(".da-toolbar");

        const refresh = button("Refresh", () => loadReport());
        const intelligence = el("a", "dm-secondary", "Run static analysis");
        intelligence.href = "#intelligence";

        toolbar.append(picker, refresh, intelligence);

        async function loadReport() {
            const ticket = ++request;
            const repository = picker.value;
            const name = picker.selectedOptions[0]?.textContent || "Repository";

            root.querySelector(".da-results").replaceChildren();
            status("Loading architecture report...");

            try {
                const records = await analysisAPI.history(
                    workspaceId, repository
                );

                if (!alive(version) || ticket !== request) return;

                const latest = records[0];

                if (!latest) {
                    status("No analysis found. Run static analysis first.");
                    return;
                }

                const report = await analysisAPI.details(
                    workspaceId, repository, latest.id
                );

                if (!alive(version) || ticket !== request) return;

                renderReport(report, name);
                status("Stored analysis: " +
                    new Date(report.created_at).toLocaleString());
            } catch (error) {
                if (alive(version) && ticket === request) {
                    status(error.message);
                }
            }
        }

        picker.addEventListener("change", loadReport);
        await loadReport();
    } catch (error) {
        if (alive(version)) status(error.message);
    }
}

function renderReport(report, name) {
    const target = root.querySelector(".da-results");
    const result = report.result || {};
    const graph = result.architecture;

    target.replaceChildren();

    if (!graph || !Array.isArray(graph.nodes) ||
        !Array.isArray(graph.edges)) {
        const empty = panel("Architecture unavailable");
        empty.append(el("p", "da-muted",
            "This analysis does not contain a supported dependency graph. " +
            "Run a new analysis from Engineering Intelligence."));
        target.append(empty);
        return;
    }

    const nodes = graph.nodes.slice(0, 1500);
    const byPath = new Map(nodes.map(item => [item.path, item]));
    const edges = graph.edges.slice(0, 50000).filter(
        edge => byPath.has(edge.source) && byPath.has(edge.target)
    );

    const cycles = graph.cycles || [];
    const packages = graph.external_packages || [];
    const incoming = new Map(nodes.map(item => [item.path, new Set()]));
    const outgoing = new Map(nodes.map(item => [item.path, new Set()]));

    for (const edge of edges) {
        incoming.get(edge.target).add(edge.source);
        outgoing.get(edge.source).add(edge.target);
    }

    const ranked = nodes.map(item => {
        const fanIn = incoming.get(item.path).size;
        const fanOut = outgoing.get(item.path).size;

        return {
            ...item,
            fan_in: fanIn,
            fan_out: fanOut,
            coupling: fanIn + fanOut
        };
    }).sort((a, b) => b.coupling - a.coupling ||
        a.path.localeCompare(b.path));

    const candidates = ranked.filter(item =>
        item.fan_in === 0 && item.fan_out > 0
    );

    const isolated = ranked.filter(item => item.coupling === 0);

    const overview = panel(name);
    overview.append(el("p", "da-muted",
        "Static Python architecture snapshot | " +
        result.architecture_status +
        " | Analysis engine " + report.engine_version));

    const metrics = el("div", "da-metrics");
    for (const [label, value] of [
        ["Modules", nodes.length],
        ["Import references", edges.length],
        ["Circular groups", cycles.length],
        ["External candidates", packages.length],
        ["Root candidates", candidates.length],
        ["Isolated modules", isolated.length]
    ]) {
        metrics.append(metric(label, value));
    }

    const exportData = {
        repository: name,
        analysis_id: report.id,
        analyzed_at: report.created_at,
        architecture_status: result.architecture_status,
        modules: ranked,
        edges,
        cycles,
        external_packages: packages,
        root_candidates: candidates.map(item => item.path),
        isolated_modules: isolated.map(item => item.path),
        limitation: "Static import analysis; runtime behavior not verified."
    };

    const actions = el("div", "da-toolbar");
    actions.append(button("Export architecture JSON", () => {
        download("devmind-architecture.json",
            JSON.stringify(exportData, null, 2), "application/json");
    }));

    overview.append(metrics, actions);

    if (report.status !== "completed" || result.summary?.truncated) {
        overview.append(el("p", "da-warning",
            "Analysis coverage is limited. Unsupported files and unresolved " +
            "relationships may affect this architecture snapshot."));
    }

    target.append(overview);

    const explorer = panel("Dependency explorer");
    const controls = el("div", "da-toolbar");
    const search = el("input", "da-input");
    search.type = "search";
    search.placeholder = "Search module or path";
    search.setAttribute("aria-label", "Search architecture modules");

    const picker = el("select", "da-input");
    picker.setAttribute("aria-label", "Select architecture module");

    const zoom = el("input", "da-zoom");
    zoom.type = "range";
    zoom.min = "75";
    zoom.max = "200";
    zoom.value = "100";
    zoom.setAttribute("aria-label", "Dependency graph zoom");

    const zoomLabel = el("span", "da-muted", "100%");
    const viewport = el("div", "da-viewport");
    const canvas = el("div", "da-canvas");
    const detail = el("div", "da-detail");

    viewport.append(canvas);
    controls.append(search, picker);
    explorer.append(controls, viewport, detail);

    function resizeGraph() {
        canvas.style.width = zoom.value + "%";
        zoomLabel.textContent = zoom.value + "%";
    }

    zoom.addEventListener("input", resizeGraph);

    function populate(preferred) {
        const query = search.value.trim().toLowerCase();
        const matches = ranked.filter(item =>
            (item.path + " " + (item.module || ""))
                .toLowerCase().includes(query)
        );

        picker.replaceChildren();

        for (const item of matches) {
            picker.add(new Option(item.path, item.path));
        }

        if (matches.some(item => item.path === preferred)) {
            picker.value = preferred;
        }

        renderModule();
    }

    function navigate(path) {
        search.value = "";
        populate(path);
    }

    function renderModule() {
        canvas.replaceChildren();
        detail.replaceChildren();

        const path = picker.value;
        const item = byPath.get(path);

        if (!item) {
            detail.append(el("p", "da-muted", "No matching module."));
            return;
        }

        canvas.append(dependencyGraph(
            {...graph, nodes, edges}, path, navigate
        ));

        const title = el("h3", "", item.module || item.path);
        const info = el("p", "da-muted", item.path);
        detail.append(title, info);

        const columns = el("div", "da-columns");

        for (const [label, paths] of [
            ["Imported by", incoming.get(path)],
            ["Imports", outgoing.get(path)]
        ]) {
            const column = el("div", "da-module-list");
            column.append(el("h3", "", label + " (" + paths.size + ")"));

            for (const next of [...paths].sort().slice(0, 100)) {
                column.append(button(next, () => navigate(next)));
            }

            if (!paths.size) {
                column.append(el("p", "da-muted", "None detected"));
            }

            if (paths.size > 100) {
                column.append(el("p", "da-muted", "Showing first 100 modules."));
            }

            columns.append(column);
        }

        detail.append(columns);
        resizeGraph();
    }

    picker.addEventListener("change", renderModule);
    search.addEventListener("input", () => populate(picker.value));

    target.append(explorer);
    populate(ranked[0]?.path);

    const coupling = panel("Module coupling");
    coupling.append(el("p", "da-muted",
        "Ranked by unique incoming and outgoing module dependencies. " +
        "High coupling is an inspection signal, not proof of poor design."));

    const tableWrap = el("div", "da-table-wrap");
    const table = el("table", "da-table");
    const head = el("thead");
    const header = el("tr");

    for (const label of ["Module", "Incoming", "Outgoing", "Coupling"]) {
        header.append(el("th", "", label));
    }

    head.append(header);
    table.append(head);

    const body = el("tbody");

    for (const item of ranked.slice(0, 100)) {
        const row = el("tr");
        const cell = el("td");

        cell.append(button(item.module || item.path, () => {
            navigate(item.path);
            explorer.scrollIntoView({behavior: "smooth"});
        }));

        row.append(cell, el("td", "", item.fan_in),
            el("td", "", item.fan_out), el("td", "", item.coupling));
        body.append(row);
    }

    table.append(body);
    tableWrap.append(table);
    coupling.append(tableWrap);

    if (ranked.length > 100) {
        coupling.append(el("p", "da-muted", "Showing top 100 modules."));
    }

    target.append(coupling);

    const structure = panel("Structural insights");

    structure.append(el("h3", "", "Circular dependency groups"));

    for (const cycle of cycles.slice(0, 50)) {
        structure.append(el("p", "da-warning", cycle.join(" / ")));
    }

    if (!cycles.length) {
        structure.append(el("p", "da-muted", "No static cycles detected."));
    }

    structure.append(el("h3", "", "Possible dependency roots"));
    structure.append(el("p", "da-muted",
        "Modules with outgoing imports and no detected incoming imports. " +
        "These are not confirmed application entry points."));

    for (const item of candidates.slice(0, 30)) {
        structure.append(button(item.path, () => {
            navigate(item.path);
            explorer.scrollIntoView({behavior: "smooth"});
        }));
    }

    if (!candidates.length) {
        structure.append(el("p", "da-muted", "None detected."));
    }

    structure.append(el("h3", "", "External package candidates"));
    structure.append(el("p", "da-muted",
        packages.slice(0, 100).join(", ") || "None detected"));

    structure.append(el("h3", "", "Analysis limitations"));
    structure.append(el("p", "da-muted",
        "Static imports are not runtime traces. Dynamic imports, " +
        "unsupported languages and unresolved dependencies may be missing. " +
        "This is a historical analysis snapshot, not a live execution map."));

    target.append(structure);
}

document.addEventListener("devmind:workspace-changed", event => {
    const next = event.detail?.workspace;
    const changed = workspace?.id !== next?.id;
    workspace = next;

    if (changed && root?.isConnected &&
        location.hash === "#architecture") {
        mountArchitecture(root);
    }
});
