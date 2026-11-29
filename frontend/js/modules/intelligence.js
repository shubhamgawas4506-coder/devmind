import {dependencyGraph} from "./dependency-graph.js";
import {repositoryAPI} from "../core/repository-api.js";
import {analysisAPI} from "../core/analysis-api.js";

let workspace = null;
let root = null;
let generation = 0;
let running = false;

const format = value =>
    value === null || value === undefined
        ? "Unavailable" : Number(value).toLocaleString();

function node(tag, cls = "", text = "") {
    const element = document.createElement(tag);
    element.className = cls;
    element.textContent = text;
    return element;
}

function button(label, action, primary = false) {
    const element = node(
        "button", primary ? "dm-primary" : "dm-secondary", label
    );
    element.type = "button";
    element.addEventListener("click", action);
    return element;
}

function current(version) {
    return generation === version &&
        root?.isConnected &&
        location.hash === "#intelligence";
}

function panel(title) {
    const element = node("section", "di-panel");
    element.append(node("h2", "", title));
    return element;
}

function select(label) {
    const element = node("select", "di-select");
    element.setAttribute("aria-label", label);
    return element;
}

function metric(label, value) {
    const element = node("article", "di-metric");
    element.append(
        node("small", "", label),
        node("strong", "", value)
    );
    return element;
}

export function unmountIntelligence() {
    generation++;
    root = null;
}

export function mountIntelligence(container) {
    root = container;
    const version = ++generation;

    root.innerHTML = `
        <div class="page-heading">
            <div>
                <div class="eyebrow">Repository intelligence</div>
                <h1>Engineering intelligence</h1>
                <p>Understand your codebase through evidence-backed static analysis.</p>
            </div>
        </div>
        <div class="di-toolbar"></div>
        <p class="di-message" role="status" aria-live="polite"></p>
        <div class="di-results"></div>
    `;

    loadRepositories(version);
}

function message(text) {
    const target = root?.querySelector(".di-message");
    if (target) target.textContent = text;
}

async function loadRepositories(version) {
    if (!workspace) {
        message("Select or create a workspace to begin.");
        return;
    }

    message("Loading repositories...");

    try {
        const repositories = await repositoryAPI.list(workspace.id);
        if (!current(version)) return;

        if (!repositories.length) {
            message("Import a repository before running analysis.");
            const link = node("a", "dm-secondary", "Import repository");
            link.href = "#repositories";
            root.querySelector(".di-toolbar").append(link);
            return;
        }

        const picker = select("Repository");
        for (const repo of repositories) {
            picker.add(new Option(repo.name, repo.id));
        }

        const toolbar = root.querySelector(".di-toolbar");
        const history = select("Analysis history");
        const run = button("Run analysis", async () => {
            if (running || !current(version)) return;

            running = true;
            requestVersion++;
            picker.disabled = true;
            history.disabled = true;
            run.disabled = true;
            refresh.disabled = true;

            const repository = picker.value;
            const workspaceId = workspace.id;

            message("Analyzing repository. Source code is not executed.");

            try {
                await analysisAPI.run(workspaceId, repository);

                if (current(version)) {
                    await loadHistory(picker, history, version);
                }
            } catch (error) {
                if (current(version)) message(error.message);
            } finally {
                running = false;
                picker.disabled = false;
                history.disabled = false;
                run.disabled = false;
                refresh.disabled = false;

                if (!current(version) &&
                    root?.isConnected &&
                    location.hash === "#intelligence") {
                    mountIntelligence(root);
                }
            }
        }, true);

        const refresh = button("Refresh history", () =>
            loadHistory(picker, history, version)
        );

        run.hidden = !["owner", "admin", "member"]
            .includes(workspace.role);

        run.disabled = running;

        toolbar.append(picker, history, run, refresh);

        picker.addEventListener("change", () =>
            loadHistory(picker, history, version)
        );

        history.addEventListener("change", () =>
            loadDetails(picker, history, version)
        );

        await loadHistory(picker, history, version);

    } catch (error) {
        if (current(version)) message(error.message);
    }
}

let requestVersion = 0;

async function loadHistory(picker, history, version) {
    if (!current(version)) return;

    const request = ++requestVersion;
    const repository = picker.value;

    root.querySelector(".di-results").replaceChildren();
    history.replaceChildren();
    message("Loading analysis history...");

    try {
        const records = await analysisAPI.history(
            workspace.id, repository
        );

        if (!current(version) ||
            request !== requestVersion) return;

        for (const record of records) {
            const label = new Date(record.created_at)
                .toLocaleString() + " / " + record.status;

            history.add(new Option(label, record.id));
        }

        if (!records.length) {
            message("No analysis yet. Run analysis to generate a report.");
            return;
        }

        await loadDetails(picker, history, version);

    } catch (error) {
        if (current(version) && request === requestVersion) {
            message(error.message);
        }
    }
}

async function loadDetails(picker, history, version) {
    if (!history.value || !current(version)) return;

    const request = ++requestVersion;

    root.querySelector(".di-results").replaceChildren();
    message("Loading report...");

    try {
        const report = await analysisAPI.details(
            workspace.id, picker.value, history.value
        );

        if (!current(version) ||
            request !== requestVersion) return;

        renderReport(report);
        const labels = {
            completed: "Analysis completed",
            partial: "Analysis completed with limited coverage",
            unsupported: "No supported Python source files",
            failed: "Analysis failed"
        };

        message(labels[report.status] || "Analysis status unavailable");

    } catch (error) {
        if (current(version) && request === requestVersion) {
            message(error.message);
        }
    }
}

function renderReport(report) {
    const result = report.result;
    const summary = report.summary;
    const target = root.querySelector(".di-results");

    target.replaceChildren();

    const header = panel("Analysis report");

    header.append(node(
        "p", "di-muted",
        `Engine ${report.engine_version} | ${format(report.duration_ms)} ms | ` +
        new Date(report.created_at).toLocaleString()
    ));

    header.append(button("Download JSON", () => {
        const blob = new Blob(
            [JSON.stringify(report, null, 2)],
            {type: "application/json"}
        );

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = `devmind-analysis-${report.id}.json`;
        link.click();

        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }));

    target.append(header);

    if (report.status === "failed") {
        const failure = panel("Analysis could not complete");

        failure.append(
            node("p", "di-warning",
                result?.error || "Analysis stopped unexpectedly."),
            node("p", "di-muted",
                "This failed attempt is stored in analysis history. " +
                "You can run another analysis using the toolbar.")
        );

        target.append(failure);
        return;
    }

    const metrics = node("div", "di-metrics");

    for (const [label, value] of [
        ["Analyzed files", format(summary.analyzed_files)],
        ["Security findings", format(summary.security_findings)],
        ["Quality findings", format(summary.quality_findings)],
        ["Functions", format(summary.functions)],
        ["Classes", format(summary.classes)],
        ["Average complexity", format(summary.average_complexity)],
        ["Dependency edges", format(summary.dependency_edges)],
        ["Documentation", summary.documentation_coverage == null
            ? "Unavailable"
            : format(summary.documentation_coverage) + "%"]
    ]) {
        metrics.append(metric(label, value));
    }

    target.append(metrics);

    const coverage = panel("Analysis coverage");

    coverage.append(node(
        "p", "",
        `${summary.analyzed_files} of ${summary.total_files} imported files analyzed.`
    ));

    const progress = document.createElement("progress");
    progress.max = Math.max(summary.total_files, 1);
    progress.value = summary.analyzed_files;
    progress.setAttribute("aria-label", "Analysis coverage");

    coverage.append(progress);

    coverage.append(node(
        "p", "di-muted",
        `${summary.unsupported_files} unsupported files | ` +
        `${summary.failed_files} failed files | Python static analysis`
    ));

    if (summary.truncated) {
        coverage.append(node(
            "p", "di-warning",
            "Some report data was limited. Results are not exhaustive."
        ));
    }

    coverage.append(node(
        "p", "di-muted",
        "Static findings are potential issues, not confirmed vulnerabilities. " +
        "A report with zero findings does not establish that code is secure."
    ));

    target.append(
        coverage,
        findingsPanel(result.findings || []),
        architecturePanel(result),
        symbolRelationshipsPanel(result.symbol_graph),
        symbolsPanel(result.files || [])
    );
}

function findingsPanel(findings) {
    const section = panel("Security and quality findings");
    const controls = node("div", "di-toolbar");
    const severity = select("Severity");
    const category = select("Category");
    const confidence = select("Confidence");

    for (const value of ["all", "high", "medium", "low"]) {
        confidence.add(new Option(
            value === "all" ? "All confidence levels" : value,
            value
        ));
    }

    const distribution = node("div", "di-distribution");

    for (const level of ["high", "medium", "low"]) {
        const total = findings.filter(
            item => item.severity === level
        ).length;

        const row = node("div", "di-distribution-row");
        const track = node("div", "di-distribution-track");
        const bar = node("div", "di-distribution-bar " + level);

        bar.style.width = (
            findings.length ? total / findings.length * 100 : 0
        ) + "%";

        track.append(bar);

        row.append(
            node("span", "", level),
            track,
            node("strong", "", String(total))
        );

        distribution.append(row);
    }

    for (const value of ["all", "high", "medium", "low"]) {
        severity.add(new Option(
            value === "all" ? "All severities" : value,
            value
        ));
    }

    for (const value of ["all", "security", "quality"]) {
        category.add(new Option(
            value === "all" ? "All categories" : value,
            value
        ));
    }

    const search = node("input", "di-select");
    search.type = "search";
    search.placeholder = "Search files or findings";
    search.setAttribute("aria-label", "Search findings");

    const list = node("div", "di-list");
    const count = node("p", "di-muted");

    function render() {
        const query = search.value.toLowerCase();
        const filtered = findings.filter(item =>
            (severity.value === "all" ||
                item.severity === severity.value) &&
            (category.value === "all" ||
                item.category === category.value) &&
            (confidence.value === "all" ||
                item.confidence === confidence.value) &&
            `${item.path} ${item.message} ${item.rule_id}`
                .toLowerCase().includes(query)
        );

        list.replaceChildren();

        count.textContent =
            `${filtered.length} matching stored findings. Showing up to 100.`;

        for (const item of filtered.slice(0, 100)) {
            const card = node("article", "di-finding");

            if (["high", "medium", "low"].includes(item.severity)) {
                card.dataset.severity = item.severity;
            }

            card.append(
                node("small", "di-severity",
                    `${item.severity.toUpperCase()} / ${item.rule_id}`),
                node("h3", "", item.message),
                node("code", "", `${item.path}:${item.line}`),
                node("p", "", item.remediation),
                node("small", "di-muted",
                    `Confidence: ${item.confidence}` +
                    (item.cwe ? ` | ${item.cwe}` : ""))
            );

            list.append(card);
        }

        if (!filtered.length) {
            list.append(node("p", "di-muted", "No matching stored findings."));
        }
    }

    severity.addEventListener("change", render);
    category.addEventListener("change", render);
    confidence.addEventListener("change", render);
    search.addEventListener("input", render);

    controls.append(severity, category, confidence, search);

    section.append(
        node("p", "di-muted", "Severity distribution of stored findings"),
        distribution, controls, count, list
    );
    render();

    return section;
}

function architecturePanel(result) {
    const section = panel("Dependency architecture");
    const graph = result.architecture;

    section.append(node(
        "p", "di-muted",
        "Architecture status: " + result.architecture_status
    ));

    if (!graph) {
        section.append(node("p", "", "Dependency data is unavailable."));
        return section;
    }

    const controls = node("div", "di-toolbar");
    const picker = select("Dependency module");
    const output = node("div", "di-dependencies");
    const visualization = node("div", "di-visualization");
    const search = node("input", "di-select");

    search.type = "search";
    search.placeholder = "Find a module...";
    search.setAttribute("aria-label", "Search dependency modules");

    picker.add(new Option("Select a module", ""));

    for (const item of graph.nodes) {
        picker.add(new Option(item.path, item.path));
    }

    function render() {
        output.replaceChildren();
        visualization.replaceChildren();

        if (!picker.value) {
            output.append(node(
                "p", "di-muted",
                "Select a module to inspect incoming and outgoing dependencies."
            ));
            return;
        }

        const path = picker.value;

        visualization.append(dependencyGraph(
            graph, path, next => {
                search.value = "";
                populateModules(next);
                render();
            }
        ));

        const outgoing = graph.edges.filter(edge => edge.source === path);
        const incoming = graph.edges.filter(edge => edge.target === path);

        for (const [label, edges, field] of [
            ["Imported by", incoming, "source"],
            ["Imports", outgoing, "target"]
        ]) {
            const column = node("div", "di-dependency-column");
            const modules = [...new Set(
                edges.map(edge => edge[field])
            )].sort();

            column.append(node(
                "h3", "", label + ` (${modules.length} modules)`
            ));

            column.append(node(
                "small", "di-muted",
                `${edges.length} static import references`
            ));

            for (const module of modules.slice(0, 100)) {
                column.append(button(module, () => {
                    search.value = "";
                    populateModules(module);
                    render();
                }));
            }

            if (!edges.length) {
                column.append(node("p", "di-muted", "None detected"));
            }

            if (modules.length > 100) {
                column.append(node("small", "", "Showing first 100 modules."));
            }

            output.append(column);

            if (label === "Imported by") {
                output.append(node("div", "di-central", path));
            }
        }
    }

    function populateModules(preferred = picker.value) {
        const query = search.value.trim().toLowerCase();

        const matches = graph.nodes.filter(
            item => item.path.toLowerCase().includes(query)
        );

        picker.replaceChildren(new Option("Select a module", ""));

        for (const item of matches) {
            picker.add(new Option(item.path, item.path));
        }

        if (matches.some(item => item.path === preferred)) {
            picker.value = preferred;
        } else if (matches.length) {
            picker.value = matches[0].path;
        }
    }

    search.addEventListener("input", () => {
        populateModules();
        render();
    });

    picker.addEventListener("change", render);

    controls.append(search, picker);
    section.append(controls, visualization, output);

    if (graph.nodes.length) {
        const initial = [...graph.nodes].sort(
            (a, b) => (b.fan_in + b.fan_out) -
                (a.fan_in + a.fan_out)
        )[0];

        populateModules(initial.path);
    }

    section.append(node("h3", "", "Circular dependency groups"));

    for (const cycle of graph.cycles.slice(0, 50)) {
        section.append(node("p", "di-cycle", cycle.join(" / ")));
    }

    if (!graph.cycles.length) {
        section.append(node("p", "di-muted", "No static cycles detected."));
    }

    section.append(node("h3", "", "External package candidates"));
    section.append(node(
        "p", "di-muted",
        graph.external_packages.slice(0, 100).join(", ") ||
        "None detected"
    ));

    section.append(node(
        "small", "di-muted",
        "Static import relationships only. Runtime dependencies may differ."
    ));

    render();
    return section;
}

function symbolsPanel(files) {
    const section = panel("File and symbol explorer");
    const picker = select("Analyzed file");
    const output = node("div", "di-list");

    picker.add(new Option("Select a file", ""));

    for (const file of files) {
        picker.add(new Option(file.path, file.path));
    }

    picker.addEventListener("change", () => {
        output.replaceChildren();

        const file = files.find(item => item.path === picker.value);
        if (!file) return;

        output.append(node("p", "", "Status: " + file.status));

        if (file.syntax_error) {
            output.append(node(
                "p", "di-warning",
                `Syntax error at line ${file.syntax_error.line}`
            ));
        }

        for (const symbol of file.symbols || []) {
            const item = node("article", "di-finding");

            item.append(
                node("strong", "", symbol.qualified_name),
                node("p", "di-muted",
                    `${symbol.kind} | Lines ${symbol.line}-${symbol.end_line}`),
                node("small", "",
                    "Complexity: " + format(symbol.complexity))
            );

            output.append(item);
        }

        if (file.symbols_truncated) {
            output.append(node("p", "di-warning", "Symbol results limited."));
        }
    });

    section.append(picker, output);
    return section;
}

document.addEventListener("devmind:workspace-changed", event => {
    const next = event.detail.workspace;
    const changed = workspace?.id !== next?.id ||
        workspace?.role !== next?.role;

    workspace = next;

    if (changed && root?.isConnected &&
        location.hash === "#intelligence") {
        mountIntelligence(root);
    }
});


function symbolRelationshipsPanel(graph) {
    const section = panel("Symbol intelligence");

    if (!graph || !Array.isArray(graph.symbols) ||
        !Array.isArray(graph.edges)) {
        section.append(node(
            "p", "di-muted",
            "Run a new analysis to generate symbol relationships."
        ));
        return section;
    }

    const symbols = graph.symbols.slice(0, 5000);
    const edges = graph.edges.slice(0, 3000);
    const byId = new Map(
        symbols.map(item => [item.id, item])
    );

    const metrics = node("div", "di-metrics");

    metrics.append(
        metric("Symbols", format(symbols.length)),
        metric("Relationships", format(edges.length)),
        metric("Unresolved calls", format(graph.unresolved_calls)),
        metric("Cross-file edges", format(
            edges.filter(edge =>
                edge.source_path !== edge.target_path
            ).length
        ))
    );

    section.append(
        metrics,
        node(
            "p", "di-muted",
            "Explore statically inferred callers, callees, " +
            "class construction and inheritance. " +
            "Relationships are candidates, not runtime traces."
        )
    );

    if (graph.status !== "completed" || graph.truncated) {
        section.append(node(
            "p", "di-warning",
            "Symbol graph coverage is limited. Results are not exhaustive."
        ));
    }

    const controls = node("div", "di-toolbar");

    const search = node("input", "di-select");
    search.type = "search";
    search.placeholder = "Search symbol or file";
    search.setAttribute("aria-label", "Search repository symbols");

    const picker = select("Select repository symbol");
    const filter = select("Relationship direction");

    for (const [label, value] of [
        ["All relationships", "all"],
        ["Incoming relationships", "incoming"],
        ["Outgoing relationships", "outgoing"]
    ]) {
        filter.add(new Option(label, value));
    }

    controls.append(search, picker, filter);

    const results = node("div", "di-symbol-results");
    const selectionNote = node("p", "di-muted");

    section.append(controls, selectionNote, results);

    function renderSelection() {
        results.replaceChildren();

        const selected = byId.get(picker.value);

        if (!selected) {
            results.append(node(
                "p", "di-muted", "No matching symbol."
            ));
            return;
        }

        const selectedCard = node("div", "di-symbol-selected");

        selectedCard.append(
            node("strong", "", selected.id),
            node(
                "p", "di-muted",
                selected.kind + " | " +
                selected.path + ":" +
                selected.line + "-" + selected.end_line
            )
        );

        results.append(selectedCard);

        const incoming = edges.filter(
            edge => edge.target === selected.id
        );

        const outgoing = edges.filter(
            edge => edge.source === selected.id
        );

        results.append(node(
            "p", "di-muted",
            incoming.length + " incoming | " +
            outgoing.length + " outgoing relationships"
        ));

        const grid = node("div", "di-symbol-columns");

        function renderDirection(title, items, direction) {
            const column = node("div", "di-symbol-column");

            column.append(node("h3", "", title));

            if (!items.length) {
                column.append(node(
                    "p", "di-muted",
                    "No static relationships found."
                ));
            }

            const labels = {
                calls: direction === "incoming"
                    ? "Caller" : "Callee",
                constructs: direction === "incoming"
                    ? "Constructor caller" : "Constructed class",
                inherits: direction === "incoming"
                    ? "Subclass" : "Base class"
            };

            for (const edge of items.slice(0, 30)) {
                const id = direction === "incoming"
                    ? edge.source : edge.target;

                const related = byId.get(id);

                if (!related) continue;

                const card = node("article", "di-symbol-edge");

                const navigate = button(
                    related.symbol || related.id,
                    () => {
                        search.value = "";
                        refreshPicker(id);
                    }
                );

                card.append(
                    node(
                        "small", "di-muted",
                        labels[edge.relationship] ||
                        edge.relationship
                    ),
                    navigate,
                    node(
                        "small", "di-muted",
                        related.path + ":" + related.line
                    ),
                    node(
                        "small", "di-muted",
                        "Evidence: " +
                        edge.source_path + ":" + edge.line
                    )
                );

                column.append(card);
            }

            if (items.length > 30) {
                column.append(node(
                    "p", "di-muted",
                    "Showing 30 of " + items.length +
                    " relationships. Full data is in the JSON report."
                ));
            }

            grid.append(column);
        }

        if (filter.value !== "outgoing") {
            renderDirection(
                "Incoming", incoming, "incoming"
            );
        }

        if (filter.value !== "incoming") {
            renderDirection(
                "Outgoing", outgoing, "outgoing"
            );
        }

        results.append(grid);
    }

    function refreshPicker(preferred = picker.value) {
        const query = search.value.trim().toLowerCase();

        const matching = symbols.filter(item =>
            (item.id + " " + item.path)
                .toLowerCase().includes(query)
        );

        const visible = matching.slice(0, 250);

        const requested = matching.find(
            item => item.id === preferred
        );

        if (requested && !visible.includes(requested)) {
            visible.push(requested);
        }

        picker.replaceChildren();

        for (const item of visible) {
            picker.add(new Option(item.id, item.id));
        }

        if (visible.some(item => item.id === preferred)) {
            picker.value = preferred;
        }

        selectionNote.textContent =
            "Showing " + visible.length + " of " +
            matching.length + " matching symbols.";

        renderSelection();
    }

    search.addEventListener("input", () => refreshPicker());
    picker.addEventListener("change", renderSelection);
    filter.addEventListener("change", renderSelection);

    refreshPicker();

    return section;
}
