import {repositoryAPI} from "../core/repository-api.js";
import {reviewAPI} from "../core/review-api.js";

let workspace = null;
let root = null;
let generation = 0;
let running = false;

const writers = new Set(["owner", "admin", "member"]);
const levels = ["high", "medium", "low", "info"];

function node(tag, cls = "", text = "") {
    const element = document.createElement(tag);
    element.className = cls;
    element.textContent = text;
    return element;
}

function button(label, action, primary = false) {
    const element = node(
        "button",
        primary ? "dm-primary" : "dm-secondary",
        label
    );

    element.type = "button";
    element.addEventListener("click", action);
    return element;
}

function select(label, options = []) {
    const element = node("select", "dr-input");
    element.setAttribute("aria-label", label);

    for (const [value, title] of options) {
        element.add(new Option(title, value));
    }

    return element;
}

function field(label, control) {
    const element = node("label", "dr-field");
    element.append(node("span", "", label), control);
    return element;
}

function panel(title) {
    const element = node("section", "dr-panel");
    element.append(node("h2", "", title));
    return element;
}

function active(version) {
    return version === generation &&
        root?.isConnected &&
        location.hash === "#review";
}

function status(text) {
    const element = root?.querySelector(".dr-status");
    if (element) element.textContent = text;
}


let reviewConsentDialog = null;

function confirmAIReview() {
    if (reviewConsentDialog?.open) {
        return Promise.resolve(false);
    }

    return new Promise(resolve => {
        const dialog = document.createElement("dialog");

        dialog.className = "dr-consent-dialog";
        dialog.id = "dm-review-consent-dialog";
        dialog.setAttribute(
            "aria-labelledby",
            "dr-consent-title"
        );

        dialog.innerHTML = `
            <div class="dr-modal-content">
                <div class="dr-modal-top">
                    <div class="dr-modal-icon" aria-hidden="true">
                        <svg width="23" height="23"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            stroke-width="1.6"
                            stroke-linecap="round"
                            stroke-linejoin="round">
                            <path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z"/>
                            <path d="M20 2v4M18 4h4"/>
                        </svg>
                    </div>
                    <button type="button"
                        class="dr-modal-close"
                        aria-label="Close consent dialog">
                        <svg width="19" height="19"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            stroke-width="1.7">
                            <path d="M6 6l12 12M18 6L6 18"/>
                        </svg>
                    </button>
                </div>

                <div class="dr-modal-heading">
                    <div class="dr-modal-eyebrow">
                        DEVMIND INTELLIGENCE
                    </div>
                    <h2 id="dr-consent-title">
                        Enable AI review.
                    </h2>
                    <p>
                        Enhance your code review with contextual
                        intelligence powered by Groq.
                    </p>
                </div>

                <div class="dr-modal-information">
                    <div class="dr-modal-feature">
                        <div class="dr-feature-icon">
                            <svg width="19" height="19"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                stroke-width="1.7"
                                stroke-linecap="round"
                                stroke-linejoin="round">
                                <path d="M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/>
                                <path d="m9 12 2 2 4-4"/>
                            </svg>
                        </div>
                        <div>
                            <strong>Privacy-conscious analysis</strong>
                            <p>
                                Eligible source excerpts are screened
                                before transmission. Sensitive
                                information may still remain.
                            </p>
                        </div>
                    </div>

                    <div class="dr-modal-feature">
                        <div class="dr-feature-icon">
                            <svg width="19" height="19"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                stroke-width="1.7"
                                stroke-linejoin="round">
                                <path d="m13 2-9 12h7l-1 8 10-12h-7l1-8Z"/>
                            </svg>
                        </div>
                        <div>
                            <strong>Shared AI allowance</strong>
                            <p>
                                An attempted AI review may consume
                                one credit, even if generation fails.
                            </p>
                        </div>
                    </div>
                </div>

                <label class="dr-modal-consent">
                    <input type="checkbox"
                        class="dr-modal-agreement">
                    <span>
                        I understand and consent to sending
                        eligible source excerpts to Groq
                        for this review.
                    </span>
                </label>

                <div class="dr-modal-actions">
                    <button type="button"
                        class="dr-modal-cancel">
                        Cancel
                    </button>
                    <button type="button"
                        class="dr-modal-approve" disabled>
                        Enable AI review
                    </button>
                </div>

                <p class="dr-modal-footer">
                    Your consent applies to this review only.
                </p>
            </div>
        `;

        let settled = false;

        const previousFocus = document.activeElement;
        const agreement = dialog.querySelector(
            ".dr-modal-agreement"
        );
        const approve = dialog.querySelector(
            ".dr-modal-approve"
        );

        function finish(approved = false) {
            if (settled) return;
            settled = true;

            if (dialog.open) dialog.close();

            dialog.remove();

            if (reviewConsentDialog === dialog) {
                reviewConsentDialog = null;
            }

            if (previousFocus?.isConnected) {
                previousFocus.focus();
            }

            resolve(approved);
        }

        agreement.addEventListener("change", () => {
            approve.disabled = !agreement.checked;
        });

        approve.addEventListener("click", () => {
            if (agreement.checked) finish(true);
        });

        dialog.querySelector(".dr-modal-close")
            .addEventListener("click", () => finish(false));

        dialog.querySelector(".dr-modal-cancel")
            .addEventListener("click", () => finish(false));

        dialog.addEventListener("cancel", event => {
            event.preventDefault();
            finish(false);
        });

        dialog.addEventListener("close", () => finish(false));

        dialog.addEventListener("click", event => {
            if (event.target === dialog) finish(false);
        });

        reviewConsentDialog = dialog;
        document.body.append(dialog);

        try {
            dialog.showModal();
            agreement.focus();
        } catch {
            finish(false);
        }
    });
}

export function unmountReview() {
    if (reviewConsentDialog?.open) {
        reviewConsentDialog.close();
    }
    generation++;
    root = null;
}

export function mountReview(container) {
    if (reviewConsentDialog?.open) {
        reviewConsentDialog.close();
    }
    root = container;
    const version = ++generation;

    root.innerHTML = `
        <div class="page-heading dr-heading">
            <div>
                <div class="eyebrow">Engineering / Reliability</div>
                <h1>Code review.</h1>
                <p>Inspect risks, understand findings and improve software quality.</p>
            </div>
        </div>
        <div class="dr-intro">
            <span class="dr-indicator"></span>
            Local-first analysis
            <span class="dr-intro-divider"></span>
            Optional AI assistance
        </div>
        <p class="dr-status" role="status" aria-live="polite"></p>
        <div class="dr-configuration"></div>
        <div class="dr-results"></div>
    `;

    initialize(version);
}

async function initialize(version) {
    if (!workspace) {
        status("Select a workspace to begin.");
        return;
    }

    const w = workspace.id;
    const writable = writers.has(workspace.role);

    status("Loading repositories...");

    try {
        const repositories = await repositoryAPI.list(w);
        if (!active(version)) return;

        if (!repositories.length) {
            status("Import a repository before running a review.");

            const link = node("a", "dm-secondary", "Import repository");
            link.href = "#repositories";
            root.querySelector(".dr-configuration").append(link);
            return;
        }

        const configuration = panel("Review configuration");

        const repository = select(
            "Repository",
            repositories.map(item => [item.id, item.name])
        );

        const scope = select("Review scope", [
            ["repository", "Entire repository"],
            ["files", "Selected files"],
            ["diff", "Compare previous source"]
        ]);

        const history = select("Review history");
        const fileArea = node("div", "dr-file-area");
        const baselineArea = node("div", "dr-baselines");

        const consent = node("input");
        consent.type = "checkbox";

        const consentLabel = node("label", "dr-consent");
        const consentText = node("div");

        consentText.append(
            node("strong", "", "Enable AI-assisted review"),
            node("p", "", "Allow eligible source excerpts to be sent to Groq. " +
                "Attempts may consume shared AI credits, even if generation fails. " +
                "Secret screening is heuristic and cannot guarantee removal of all sensitive information.")
        );

        consentLabel.append(consent, consentText);

        let files = [];
        let selected = new Set();
        let baselines = new Map();
        let requestVersion = 0;
        let fileVersion = 0;
        let loadingFiles = false;

        const results = root.querySelector(".dr-results");

        function resetConsent() {
            consent.checked = false;
        }

        function updateRun() {
            run.disabled = running || loadingFiles || !writable;
        }

        function clearSelection() {
            selected = new Set();
            baselines = new Map();
            fileArea.replaceChildren();
            baselineArea.replaceChildren();
            resetConsent();
        }

        async function loadFiles() {
            const token = ++fileVersion;
            const r = repository.value;

            loadingFiles = true;
            updateRun();

            fileArea.replaceChildren(
                node("p", "dr-muted", "Loading repository files...")
            );

            try {
                const collected = [];

                for (let offset = 0; offset < 1500; offset += 500) {
                    const page = await repositoryAPI.files(w, r, offset);

                    if (!active(version) || token !== fileVersion) return;

                    collected.push(...page);
                    if (page.length < 500) break;
                }

                files = collected;
                renderFiles();
            } catch (error) {
                if (active(version) && token === fileVersion) {
                    files = [];
                    fileArea.replaceChildren(
                        node("p", "dr-warning", error.message)
                    );
                }
            } finally {
                if (token === fileVersion) {
                    loadingFiles = false;
                    updateRun();
                }
            }
        }

        function renderBaselines() {
            baselineArea.replaceChildren();

            if (scope.value !== "diff") return;

            baselineArea.append(node(
                "p", "dr-muted",
                "Supply the previous contents of each selected file. " +
                "This compares source snapshots, not native Git commits."
            ));

            for (const path of selected) {
                const input = node("textarea", "dr-input dr-baseline");
                input.rows = 7;
                input.spellcheck = false;
                input.placeholder = "Paste previous source here";
                input.value = baselines.get(path) || "";

                const confirmed = node("input");
                confirmed.type = "checkbox";
                confirmed.checked = baselines.has(path);

                const confirmLabel = node("label", "dr-check");
                confirmLabel.append(
                    confirmed,
                    node("span", "", "Previous source supplied")
                );

                input.addEventListener("input", () => {
                    baselines.delete(path);
                    confirmed.checked = false;
                    resetConsent();
                });

                confirmed.addEventListener("change", () => {
                    if (confirmed.checked) {
                        baselines.set(path, input.value);
                    } else {
                        baselines.delete(path);
                    }
                    resetConsent();
                });

                baselineArea.append(
                    field(path, input),
                    confirmLabel
                );
            }
        }

        function renderFiles() {
            fileArea.replaceChildren();

            const search = node("input", "dr-input");
            search.type = "search";
            search.placeholder = "Search repository files";
            search.setAttribute("aria-label", "Search repository files");

            const count = node("p", "dr-muted");
            const list = node("div", "dr-file-list");

            function render() {
                const limit = scope.value === "diff" ? 20 : 100;

                count.textContent =
                    `${selected.size} / ${limit} files selected`;

                list.replaceChildren();

                const matches = files.filter(item =>
                    item.path.toLowerCase().includes(
                        search.value.toLowerCase()
                    )
                );

                for (const item of matches.slice(0, 200)) {
                    const checkbox = node("input");
                    checkbox.type = "checkbox";
                    checkbox.checked = selected.has(item.path);

                    const label = node("label", "dr-check");
                    label.append(
                        checkbox,
                        node("span", "", item.path)
                    );

                    checkbox.addEventListener("change", () => {
                        if (checkbox.checked && selected.size >= limit) {
                            checkbox.checked = false;
                            status(`Select at most ${limit} files.`);
                            return;
                        }

                        if (checkbox.checked) {
                            selected.add(item.path);
                        } else {
                            selected.delete(item.path);
                            baselines.delete(item.path);
                        }

                        count.textContent =
                            `${selected.size} / ${limit} files selected`;

                        resetConsent();
                        renderBaselines();
                    });

                    list.append(label);
                }

                if (!matches.length) {
                    list.append(node("p", "dr-muted", "No matching files."));
                }

                if (matches.length > 200) {
                    list.append(node(
                        "p", "dr-muted",
                        "Showing first 200 matches. Refine your search."
                    ));
                }
            }

            search.addEventListener("input", render);
            fileArea.append(search, count, list);
            render();
        }

        async function loadDetails() {
            const token = ++requestVersion;
            const r = repository.value;
            const id = history.value;

            results.replaceChildren();
            if (!id) return;

            status("Loading saved review...");

            try {
                const report = await reviewAPI.details(w, r, id);

                if (!active(version) || token !== requestVersion) return;

                renderReport(results, report, w, r, version);
                status("Saved review loaded.");
            } catch (error) {
                if (active(version) && token === requestVersion) {
                    status(error.message);
                }
            }
        }

        async function loadHistory(preferred = "") {
            const token = ++requestVersion;
            const r = repository.value;

            history.replaceChildren();
            results.replaceChildren();

            try {
                const data = await reviewAPI.history(w, r);

                if (!active(version) || token !== requestVersion) return;

                for (const item of data.reviews) {
                    history.add(new Option(
                        new Date(item.created_at).toLocaleString() +
                        " / " + item.scope + " / " + item.status,
                        item.id
                    ));
                }

                if (!data.reviews.length) {
                    history.add(new Option("No saved reviews", ""));
                    status("Ready to run your first review.");
                    return;
                }

                if (data.reviews.some(item => item.id === preferred)) {
                    history.value = preferred;
                }

                await loadDetails();
            } catch (error) {
                if (active(version) && token === requestVersion) {
                    status(error.message);
                }
            }
        }

        const run = button("Run code review", async () => {
            if (running || !active(version) || !writable) return;

            const r = repository.value;
            const paths = [...selected];
            const payload = {
                scope: scope.value,
                allow_cloud: consent.checked
            };

            if (scope.value !== "repository") {
                if (!paths.length) {
                    status("Select at least one source file.");
                    return;
                }

                payload.paths = paths;
            }

            if (scope.value === "diff") {
                if (paths.some(path => !baselines.has(path))) {
                    status("Supply and confirm every previous source file.");
                    return;
                }

                payload.before_sources = Object.fromEntries(
                    paths.map(path => [path, baselines.get(path)])
                );

                const encoder = new TextEncoder();
                const sizes = Object.values(payload.before_sources)
                    .map(value => encoder.encode(value).length);

                if (sizes.some(size => size > 512 * 1024) ||
                    sizes.reduce((a, b) => a + b, 0) > 1024 * 1024) {
                    status("Previous source exceeds the allowed size.");
                    return;
                }
            }

            if (payload.allow_cloud) {
                const approved = await confirmAIReview();

                if (!approved || !active(version) || running) {
                    return;
                }
            }

            running = true;
            requestVersion++;
            resetConsent();

            const controls = [...configuration.querySelectorAll(
                "button, input, select, textarea"
            )];

            const disabledStates = controls.map(item => item.disabled);
            controls.forEach(item => item.disabled = true);

            status(payload.allow_cloud
                ? "Running static analysis and optional AI review..."
                : "Running local static review...");

            run.textContent = "Review in progress...";
            results.replaceChildren();

            try {
                if (payload.scope === "diff") {
                    const hash = await reviewAPI.sourceHash(w, r, paths);

                    if (!active(version)) return;

                    if (!/^[a-f0-9]{64}$/.test(hash.source_hash || "")) {
                        throw new Error("Current source hash unavailable.");
                    }

                    payload.expected_source_hash = hash.source_hash;
                }

                const report = await reviewAPI.run(w, r, payload);

                if (!active(version)) return;

                await loadHistory(report.id);
            } catch (error) {
                if (active(version)) status(error.message);
            } finally {
                running = false;

                controls.forEach((item, index) => {
                    item.disabled = disabledStates[index];
                });

                run.textContent = "Run code review";
                updateRun();

                if (!active(version) && root?.isConnected &&
                    location.hash === "#review") {
                    mountReview(root);
                }
            }
        }, true);

        const refresh = button("Refresh history", () => loadHistory());

        repository.addEventListener("change", () => {
            fileVersion++;
            files = [];
            clearSelection();

            if (scope.value !== "repository") {
                loadFiles();
            } else {
                loadingFiles = false;
                updateRun();
            }

            loadHistory();
        });

        scope.addEventListener("change", () => {
            fileVersion++;
            clearSelection();

            if (scope.value !== "repository") {
                loadFiles();
            } else {
                loadingFiles = false;
                updateRun();
            }
        });

        history.addEventListener("change", loadDetails);

        const grid = node("div", "dr-config-grid");
        grid.append(
            field("Repository", repository),
            field("Review scope", scope)
        );

        const actions = node("div", "dr-actions");
        actions.append(run, refresh);

        configuration.append(
            grid,
            fileArea,
            baselineArea,
            consentLabel,
            actions,
            field("Saved review history", history)
        );

        if (!writable) {
            run.hidden = true;
            consentLabel.hidden = true;
            scope.disabled = true;

            configuration.append(node(
                "p", "dr-muted",
                "Viewer access: you can inspect saved reviews but cannot run new ones."
            ));
        }

        root.querySelector(".dr-configuration").append(configuration);

        updateRun();
        await loadHistory();

    } catch (error) {
        if (active(version)) status(error.message);
    }
}

function renderReport(target, report, w, r, version) {
    target.replaceChildren();

    const summary = report.summary || {};
    const findings = Array.isArray(report.findings)
        ? report.findings : [];

    const header = panel("Review report");

    header.append(node(
        "p", "dr-muted",
        `${report.scope} scope | ${report.status} | ` +
        `Engine ${report.engine_version} | ${report.duration_ms} ms`
    ));

    header.append(node(
        "p", "dr-muted",
        new Date(report.created_at).toLocaleString()
    ));

    header.append(button("Export review JSON", () => {
        const blob = new Blob(
            [JSON.stringify(report, null, 2)],
            {type: "application/json"}
        );

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `devmind-review-${report.id}.json`;
        link.click();

        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }));

    const metrics = node("div", "dr-metrics");

    const values = [
        ["Total findings", findings.length],
        ...levels.map(level => [
            level === "info" ? "Informational" : level,
            findings.filter(item => item.severity === level).length
        ]),
        ["AI findings", findings.filter(item => item.origin === "ai").length]
    ];

    for (const [label, value] of values) {
        const card = node("article", "dr-metric");

        card.append(
            node("span", "", label),
            node("strong", "", String(value))
        );

        metrics.append(card);
    }

    const coverage = panel("Analysis coverage");

    for (const [label, value] of [
        ["Reviewed files", summary.reviewed_files],
        ["Analyzed files", summary.analyzed_files],
        ["Unsupported files", summary.unsupported_files],
        ["Failed files", summary.failed_files],
        ["AI status", summary.ai_status || "Not requested"],
        ["AI provider", summary.ai_provider],
        ["AI model", summary.ai_model],
        ["Context windows", summary.ai_context_windows],
        ["Context bytes", summary.ai_context_bytes],
        ["Excluded cloud files", summary.ai_excluded_files],
        ["Retrieval", summary.ai_retrieval_status],
        ["Credits remaining at review time", summary.daily_remaining]
    ]) {
        if (value === undefined || value === null) continue;

        const row = node("div", "dr-data-row");

        row.append(
            node("span", "", label),
            node("strong", "", String(value))
        );

        coverage.append(row);
    }

    coverage.append(node(
        "p", "dr-muted",
        "Findings are potential issues, not independently confirmed defects. " +
        "AI review uses bounded source excerpts. Zero findings does not establish code safety."
    ));

    if (summary.ai_requested &&
        !["completed", "partial"].includes(summary.ai_status)) {
        coverage.append(node(
            "p", "dr-warning",
            "AI enhancement did not complete. Stored static results remain available."
        ));
    }

    if (report.scope === "diff") {
        coverage.append(node(
            "p", "dr-warning",
            "Diff review covers added or changed current lines. " +
            "Deletion-only effects are not analyzed."
        ));
    }

    const section = panel("Review findings");
    const filters = node("div", "dr-filters");

    const severity = select("Filter severity", [
        ["all", "All severities"],
        ...levels.map(level => [level, level])
    ]);

    const origin = select("Filter origin", [
        ["all", "All origins"],
        ["static", "Static analysis"],
        ["ai", "AI assisted"]
    ]);

    const category = select("Filter category", [
        ["all", "All categories"],
        ["security", "Security"],
        ["quality", "Quality"]
    ]);

    const search = node("input", "dr-input");
    search.type = "search";
    search.placeholder = "Search findings";
    search.setAttribute("aria-label", "Search findings");

    filters.append(severity, origin, category, search);

    const count = node("p", "dr-muted");
    const list = node("div", "dr-findings");

    let page = 0;
    const pagination = node("div", "dr-actions");

    const previous = button("Previous", () => {
        page--;
        render();
    });

    const next = button("Next", () => {
        page++;
        render();
    });

    pagination.append(previous, next);

    function render() {
        const query = search.value.toLowerCase();

        const filtered = findings.filter(item =>
            (severity.value === "all" || item.severity === severity.value) &&
            (origin.value === "all" || item.origin === origin.value) &&
            (category.value === "all" || item.category === category.value) &&
            `${item.path} ${item.message} ${item.rule_id}`
                .toLowerCase().includes(query)
        );

        const pages = Math.max(1, Math.ceil(filtered.length / 25));
        page = Math.max(0, Math.min(page, pages - 1));

        count.textContent =
            `${filtered.length} matching findings | Page ${page + 1} of ${pages}`;

        previous.disabled = page === 0;
        next.disabled = page >= pages - 1;

        list.replaceChildren();

        for (const item of filtered.slice(page * 25, page * 25 + 25)) {
            const card = node("article", "dr-finding");
            card.dataset.severity = levels.includes(item.severity)
                ? item.severity : "info";

            const tags = node("div", "dr-finding-tags");

            tags.append(
                node("span", "dr-severity", String(item.severity).toUpperCase()),
                node("span", "", item.origin === "ai" ? "AI assisted" : "Static"),
                node("span", "", item.rule_id)
            );

            const source = node("div", "dr-source");

            card.append(
                tags,
                node("h3", "", item.message),
                node("code", "dr-path",
                    `${item.path}:${item.start_line}-${item.end_line}`),
                node("p", "dr-muted", `Confidence: ${item.confidence}`),
                node("h4", "", "Suggested remediation"),
                node("p", "", item.remediation),
                button("Inspect current source", async () => {
                    source.replaceChildren(
                        node("p", "dr-muted", "Loading source...")
                    );

                    try {
                        let file = null;

                        for (let offset = 0; offset < 1500; offset += 500) {
                            const batch = await repositoryAPI.files(w, r, offset);

                            if (!active(version) || !source.isConnected) return;

                            file = batch.find(entry => entry.path === item.path);

                            if (file || batch.length < 500) break;
                        }

                        if (!file) throw new Error("Current source file unavailable.");

                        const data = await repositoryAPI.source(w, r, file.id);

                        if (!active(version) || !source.isConnected) return;

                        if (typeof data.content !== "string") {
                            throw new Error("Source content unavailable.");
                        }

                        const bytes = new TextEncoder().encode(data.content);

                        let verified = false;

                        if (globalThis.crypto?.subtle) {
                            const digest = await crypto.subtle.digest("SHA-256", bytes);

                            const hash = [...new Uint8Array(digest)]
                                .map(value => value.toString(16).padStart(2, "0"))
                                .join("");

                            verified = hash === item.source_fingerprint;
                        }

                        if (!active(version) || !source.isConnected) return;

                        source.replaceChildren(node(
                            "p",
                            verified ? "dr-muted" : "dr-warning",
                            verified
                                ? "Current file matches the reviewed source fingerprint."
                                : "Current source is changed or unverified. Historical line references may differ."
                        ));

                        const lines = data.content.split(/\r\n|\n|\r/);
                        const start = Math.max(1, item.start_line - 4);
                        const end = Math.min(
                            lines.length,
                            item.end_line + 4,
                            start + 119
                        );

                        const pre = node("pre", "dr-code");

                        for (let line = start; line <= end; line++) {
                            const row = node(
                                "div",
                                line >= item.start_line && line <= item.end_line
                                    ? "dr-code-highlight" : ""
                            );

                            row.textContent =
                                String(line).padStart(5) + "  " + lines[line - 1];

                            pre.append(row);
                        }

                        source.append(pre);

                    } catch (error) {
                        if (active(version) && source.isConnected) {
                            source.replaceChildren(
                                node("p", "dr-warning", error.message)
                            );
                        }
                    }
                }),
                source
            );

            list.append(card);
        }

        if (!filtered.length) {
            list.append(node(
                "p", "dr-empty", "No matching stored findings."
            ));
        }
    }

    for (const control of [severity, origin, category, search]) {
        control.addEventListener(
            control === search ? "input" : "change",
            () => {
                page = 0;
                render();
            }
        );
    }

    section.append(filters, count, list, pagination);
    target.append(header, metrics, coverage, section);
    render();
}

document.addEventListener("devmind:workspace-changed", event => {
    workspace = event.detail.workspace;

    if (root?.isConnected && location.hash === "#review") {
        mountReview(root);
    }
});
