
import {repositoryAPI} from "../core/repository-api.js";
import {reviewAPI} from "../core/review-api.js";
import {assistantAPI} from "../core/assistant-api.js";

let current = null;

function el(tag, cls = "", text = "") {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    return node;
}

function button(text, action, primary = false) {
    const node = el("button", primary ? "de-btn de-primary" : "de-btn", text);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
}

function select(options) {
    const node = el("select", "de-input");
    for (const [value, title] of options) {
        const option = el("option", "", title);
        option.value = value;
        node.append(option);
    }
    return node;
}

function download(name, content, type = "text/plain") {
    const url = URL.createObjectURL(new Blob([content], {type}));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function alive(s, version = s.version) {
    return current === s && s.root.isConnected && s.version === version;
}

function panel(title, subtitle = "") {
    const node = el("section", "de-panel");
    node.append(el("h3", "", title));
    if (subtitle) node.append(el("p", "de-muted", subtitle));
    return node;
}

function empty(text) {
    return el("div", "de-empty", text);
}

async function perform(s, operation) {
    if (!alive(s) || s.busy) return;
    const version = s.version;
    s.busy = true;
    s.status.textContent = "Processing request...";
    s.root.setAttribute("aria-busy", "true");
    const controls = [...s.root.querySelectorAll("button, select, textarea, input")];
    const disabled = controls.map(node => node.disabled);
    controls.forEach(node => node.disabled = true);

    try {
        await operation(version);
        if (alive(s, version)) s.status.textContent = "Ready";
    } catch (error) {
        if (alive(s, version)) {
            s.status.textContent = error.message || "Request failed";
        }
    } finally {
        if (alive(s, version)) {
            s.busy = false;
            s.root.removeAttribute("aria-busy");
            controls.forEach((node, i) => node.disabled = disabled[i]);
        }
    }
}

export function unmountEngineeringSuite() {
    if (current) current.version++;
    current = null;
}

const definitions = {
    debugger: ["Debugger", "Investigate errors using repository evidence.", "01 / DIAGNOSTICS"],
    security: ["Security", "Inspect security findings and remediation guidance.", "02 / SECURITY"],
    patches: ["Patch Workspace", "Review and validate changes before exporting.", "03 / CHANGE CONTROL"]
};

export async function mountEngineeringSuite(root, page) {
    unmountEngineeringSuite();
    const s = {
        root, page, version: 0, busy: false,
        workspace: document.querySelector("#dm-workspace-select")?.value
    };
    current = s;
    root.replaceChildren();

    const shell = el("div", "de-shell");
    const [title, subtitle, eyebrow] = definitions[page];
    const head = el("header", "de-heading");
    head.append(
        el("small", "de-eyebrow", eyebrow),
        el("h1", "", title),
        el("p", "de-muted", subtitle)
    );

    s.repo = select([["", "Select repository"]]);
    s.repo.setAttribute("aria-label", "Repository");
    s.status = el("div", "de-status", "Loading repositories...");
    s.status.setAttribute("role", "status");
    s.body = el("div", "de-body");

    const toolbar = el("div", "de-toolbar");
    toolbar.append(s.repo, button("Refresh", () => mountEngineeringSuite(root, page)));

    shell.append(head, toolbar, s.status, s.body);
    root.append(shell);

    if (!s.workspace) {
        s.status.textContent = "Select a workspace first.";
        return;
    }

    try {
        const repositories = await repositoryAPI.list(s.workspace);
        if (!alive(s)) return;
        for (const repo of repositories) {
            const option = el("option", "", repo.name);
            option.value = repo.id;
            s.repo.append(option);
        }

        s.repo.addEventListener("change", () => {
            s.version++;
            render(s);
        });

        if (repositories.length) {
            const preferred = root.dataset.preferredRepository;
            delete root.dataset.preferredRepository;
            s.repo.value = repositories.some(item => item.id === preferred)
                ? preferred : repositories[0].id;
            render(s);
        } else {
            s.status.textContent = "Import a repository to begin.";
        }
    } catch (error) {
        if (alive(s)) s.status.textContent = error.message;
    }
}

function render(s) {
    s.body.replaceChildren();
    s.repository = s.repo.value;
    s.status.textContent = "Ready";

    if (!s.repository) {
        s.body.append(empty("Select a repository to begin."));
        return;
    }

    if (s.page === "debugger") debuggerPage(s);
    if (s.page === "security") securityPage(s);
    if (s.page === "patches") patchPage(s);
}

function debuggerPage(s) {
    const form = panel("New investigation", "Describe the error, failing function or unexpected behavior.");
    const input = el("textarea", "de-input de-textarea");
    input.placeholder = "Example: Why does Signer.get_signature fail with an invalid input?";
    input.maxLength = 470;
    input.setAttribute("aria-label", "Error or debugging question");

    const consent = el("input");
    consent.type = "checkbox";
    const label = el("label", "de-consent");
    label.append(consent, document.createTextNode(
        "Allow cloud AI for this investigation. Eligible source excerpts and your question may be sent to the configured provider."
    ));

    const result = panel("Investigation results", "Repository evidence, not runtime execution.");
    const output = el("div", "de-results");
    result.append(output);
    output.append(empty("Start an investigation to see results."));

    function show(messages) {
        output.replaceChildren();
        for (const message of messages) {
            const card = el("article", "de-finding");
            card.append(
                el("small", "de-eyebrow", message.role),
                el("div", "de-answer", message.content)
            );

            if (message.generation?.mode) {
                card.append(el("small", "de-muted", "Mode: " + message.generation.mode));
            }

            for (const cite of message.citations || []) {
                card.append(el(
                    "div", "de-source",
                    `${cite.id}: ${cite.path}:${cite.start_line}-${cite.end_line}`
                ));
            }

            output.append(card);
        }

        output.append(button("Export investigation", () =>
            download("debug-investigation.json", JSON.stringify(messages, null, 2), "application/json")
        ));
    }

    const history = panel("Investigation history", "Saved privately in your Assistant conversations.");
    const entries = el("div", "de-results");
    history.append(entries);

    async function loadHistory(version) {
        const data = await assistantAPI.list(s.workspace);
        if (!alive(s, version)) return;

        entries.replaceChildren();
        const sessions = data.conversations.filter(
            item => item.repository_id === s.repository && item.title.startsWith("Debug:")
        );

        for (const item of sessions) {
            entries.append(button(item.title, () => perform(s, async v => {
                const detail = await assistantAPI.detail(s.workspace, item.id);
                if (alive(s, v)) show(detail.messages);
            })));
        }

        if (!sessions.length) entries.append(empty("No saved investigations."));
    }

    const run = button("Investigate error", () => perform(s, async version => {
        const question = input.value.trim();
        if (question.length < 3) throw new Error("Enter an error or debugging question.");

        const session = await assistantAPI.create(s.workspace, {
            repository_id: s.repository,
            title: ("Debug: " + question).slice(0, 120)
        });

        const response = await assistantAPI.send(s.workspace, session.id, {
            question: ("Investigate this error: " + question).slice(0, 500),
            allow_cloud: consent.checked
        });

        if (!alive(s, version)) return;
        consent.checked = false;
        show(response.messages);
        await loadHistory(version);
    }), true);

    form.append(input, label, run);
    s.body.append(form, result, history);
    perform(s, loadHistory);
}

function securityPage(s) {
    const controls = panel("Repository security scan",
        "Static and optional AI-assisted findings. Findings are not confirmed exploits.");

    const consent = el("input");
    consent.type = "checkbox";
    const label = el("label", "de-consent");
    label.append(consent, document.createTextNode(
        "Allow cloud AI review. Eligible repository excerpts may be sent to the configured provider."
    ));

    const results = panel("Security findings");
    const history = panel("Review history");
    const entries = el("div", "de-results");
    history.append(entries);

    function show(report) {
        results.replaceChildren(el("h3", "", "Security findings"));
        const findings = (report.findings || []).filter(item => item.category === "security");
        const metrics = el("div", "de-metrics");

        for (const severity of ["critical", "high", "medium", "low", "info"]) {
            const card = el("div", "de-metric");
            card.append(
                el("small", "de-muted", severity.toUpperCase()),
                el("strong", "", String(findings.filter(f => f.severity === severity).length))
            );
            metrics.append(card);
        }

        const filter = select([
            ["all", "All severities"], ["critical", "Critical"], ["high", "High"],
            ["medium", "Medium"], ["low", "Low"], ["info", "Info"]
        ]);

        const list = el("div", "de-results");

        function display() {
            list.replaceChildren();
            const visible = findings.filter(f => filter.value === "all" || f.severity === filter.value);

            for (const finding of visible) {
                const card = el("article", "de-finding");
                card.append(
                    el("span", "de-severity de-" + finding.severity, finding.severity.toUpperCase()),
                    el("h4", "", finding.message),
                    el("div", "de-source", `${finding.path}:${finding.start_line}-${finding.end_line}`),
                    el("p", "de-muted", finding.remediation || "Review the affected code."),
                    el("small", "de-muted", `${finding.rule_id} | ${finding.origin}`)
                );
                card.append(button("Prepare AI fix", () => {
                    s.root.dataset.preferredRepository = s.repository;
                    s.root.dataset.patchHandoff = JSON.stringify({
                        repository: s.repository,
                        path: finding.path,
                        instruction: `Address security finding ${finding.rule_id} at lines ` +
                            `${finding.start_line}-${finding.end_line}. ` +
                            `${finding.message}. ${finding.remediation || ""}. ` +
                            "Preserve unrelated behavior."
                    });
                    location.hash = "patches";
                }));

                list.append(card);
            }

            if (!visible.length) list.append(empty("No matching security findings in this review."));
        }

        filter.addEventListener("change", display);
        results.append(
            el("p", "de-muted", `Review status: ${report.status}. Dependency advisories are checked separately below.`),
            metrics, filter, list,
            button("Export security report", () => download(
                "security-report.json",
                JSON.stringify({
                    review_id: report.id,
                    status: report.status,
                    source_hash: report.source_hash,
                    findings
                }, null, 2),
                "application/json"
            ))
        );
        display();
    }

    async function loadHistory(version) {
        const data = await reviewAPI.history(s.workspace, s.repository);
        if (!alive(s, version)) return;

        entries.replaceChildren();
        for (const item of data.reviews) {
            entries.append(button(
                `${item.scope} | ${new Date(item.created_at).toLocaleString()}`,
                () => perform(s, async v => {
                    const report = await reviewAPI.details(s.workspace, s.repository, item.id);
                    if (alive(s, v)) show(report);
                })
            ));
        }

        if (!data.reviews.length) entries.append(empty("No reviews yet."));
    }

    controls.append(label, button("Run security scan", () => perform(s, async version => {
        const report = await reviewAPI.run(s.workspace, s.repository, {
            scope: "repository",
            allow_cloud: consent.checked
        });
        if (!alive(s, version)) return;
        consent.checked = false;
        show(report);
        await loadHistory(version);
    }), true));

    results.append(empty("Run a scan or select a previous review."));
    const advisory = panel(
        "Dependency vulnerability scanner",
        "Checks pinned Python requirements and npm lockfile versions against OSV."
    );

    const externalConsent = el("input");
    externalConsent.type = "checkbox";

    const externalLabel = el("label", "de-consent");
    externalLabel.append(
        externalConsent,
        document.createTextNode(
            "Allow dependency package names, ecosystems and versions to be sent to OSV."
        )
    );

    const advisoryResults = el("div", "de-results");

    advisory.append(
        externalLabel,
        button("Check dependency advisories", () => perform(s, async version => {
            if (!externalConsent.checked) {
                throw new Error("External lookup consent is required.");
            }

            externalConsent.checked = false;

            const report = await previewPatch(
                s, {allow_external: true}, "dependency-advisories"
            );

            if (!alive(s, version)) return;

            advisoryResults.replaceChildren(
                el("p", "de-muted",
                    `OSV | Checked: ${report.checked} | Skipped: ${report.skipped} | ` +
                    `Limited coverage: ${report.limited ? "Yes" : "No"}`
                )
            );

            if (!report.checked) {
                advisoryResults.append(empty("No supported pinned dependencies found."));
            }

            for (const item of report.packages) {
                const card = el("article", "de-finding");
                card.append(
                    el("strong", "", `${item.name} ${item.version}`),
                    el("small", "de-muted", `${item.ecosystem} | ${item.path}`)
                );

                if (!item.advisories.length) {
                    card.append(el("p", "de-muted", "No advisories returned for this version."));
                }

                for (const id of item.advisories) {
                    const link = el("a", "de-source", id);
                    link.href = "https://osv.dev/vulnerability/" + encodeURIComponent(id);
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    card.append(link);
                }

                advisoryResults.append(card);
            }

            advisoryResults.append(
                el("p", "de-muted", "Advisory matches do not establish runtime exploitability."),
                button("Export advisory report", () => download(
                    "dependency-advisories.json",
                    JSON.stringify(report, null, 2),
                    "application/json"
                ))
            );
        }), true),
        advisoryResults
    );

    s.body.append(controls, results, advisory, history);
    perform(s, loadHistory);
}

async function previewPatch(
    s, payload, endpoint = "patch-preview", method = "POST"
) {
    const cookie = document.cookie.split(";").map(v => v.trim())
        .find(v => v.startsWith("devmind_csrf="));

    if (!cookie) throw new Error("Sign in again.");

    const response = await fetch(
        `/api/v1/workspaces/${encodeURIComponent(s.workspace)}/repositories/${encodeURIComponent(s.repository)}/${endpoint}`,
        {
            method,
            credentials: "same-origin",
            redirect: "error",
            cache: "no-store",
            signal: AbortSignal.timeout(endpoint === "patch-generate" ? 240000 : 30000),
            headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": cookie.slice("devmind_csrf=".length)
            },
            body: method === "POST" ? JSON.stringify(payload) : undefined
        }
    );

    if (response.status === 401) location.replace("/auth");
    if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(
            typeof data.detail === "string"
                ? data.detail
                : `Patch request failed (${response.status}).`
        );
    }
    return response.status === 204 ? null : response.json();
}

function patchPage(s) {
    const tools = panel("Prepare a patch", "Original repository files are never modified by this workspace.");
    const picker = select([["", "Select source file"]]);
    picker.setAttribute("aria-label", "Source file");

    const editors = el("div", "de-editors");
    const original = el("textarea", "de-code");
    original.readOnly = true;
    original.setAttribute("aria-label", "Original source");

    const modified = el("textarea", "de-code");
    modified.maxLength = 60000;
    modified.setAttribute("aria-label", "Proposed source");

    const left = panel("Original source");
    const right = panel("Proposed changes");
    function numberedEditor(editor) {
        const wrap = el("div", "de-numbered-editor");
        const gutter = el("pre", "de-gutter");

        function refresh() {
            const count = editor.value.split("\n").length;
            gutter.textContent = Array.from(
                {length: count}, (_, i) => String(i + 1)
            ).join("\n");
            gutter.scrollTop = editor.scrollTop;
        }

        editor.addEventListener("input", refresh);
        editor.addEventListener("scroll", refresh);
        editor.addEventListener("de-refresh", refresh);

        wrap.append(gutter, editor);
        refresh();
        return wrap;
    }

    left.append(numberedEditor(original));
    right.append(numberedEditor(modified));

    function refreshEditors() {
        original.dispatchEvent(new Event("de-refresh"));
        modified.dispatchEvent(new Event("de-refresh"));
    }
    editors.append(left, right);

    const results = panel("Patch validation", "Python syntax is checked without executing code.");
    const output = el("div", "de-results");
    results.append(output);

    let loaded = null;
    let approved = null;

    function invalidate() {
        approved = null;
        output.replaceChildren(empty("Validate the current changes to generate a diff."));
    }

    modified.addEventListener("input", invalidate);

    picker.addEventListener("change", () => perform(s, async version => {
        loaded = null;
        original.value = "";
        modified.value = "";
        invalidate();

        if (!picker.value) return;

        const file = await repositoryAPI.source(s.workspace, s.repository, picker.value);
        if (!alive(s, version)) return;

        if (typeof file.content !== "string" || file.content.length > 60000) {
            throw new Error("Source unavailable or too large for patch editing.");
        }

        const bytes = new TextEncoder().encode(file.content);
        const hash = await crypto.subtle.digest("SHA-256", bytes);
        if (!alive(s, version)) return;

        loaded = {
            id: picker.value,
            hash: [...new Uint8Array(hash)].map(v => v.toString(16).padStart(2, "0")).join("")
        };

        original.value = file.content;
        modified.value = file.content;
        refreshEditors();
    }));

    const validate = button("Validate and preview", () => perform(s, async version => {
        if (!loaded) throw new Error("Select a source file first.");
        invalidate();

        const report = await previewPatch(s, {
            file_id: loaded.id,
            original_hash: loaded.hash,
            modified: modified.value
        });

        if (!alive(s, version)) return;

        output.replaceChildren(
            el("p", "de-muted", `Syntax: ${report.validation} | Added: ${report.added} | Removed: ${report.removed}`)
        );

        if (report.error) output.append(el("p", "de-error", report.error));
        if (!report.changed) {
            output.append(empty("No changes detected."));
            return;
        }

        const diff = el("pre", "de-diff");
        for (const line of report.diff.split("\n")) {
            diff.append(el("div",
                line.startsWith("+") ? "de-add" :
                line.startsWith("-") ? "de-remove" : "",
                line || " "
            ));
        }

        output.append(diff);

        const blocks = report.blocks || [];
        const decisions = panel(
            "Selective changes",
            "Uncheck changes you want to reject, then rebuild the proposal."
        );

        const selected = blocks.map(() => true);

        blocks.forEach((block, index) => {
            const check = el("input");
            check.type = "checkbox";
            check.checked = true;

            const label = el("label", "de-consent");
            label.append(check, document.createTextNode(
                `Change ${index + 1} | Original line ${block.start + 1}`
            ));

            const excerpt = el("pre", "de-diff");
            excerpt.append(
                el("div", "de-remove", block.before || "(insertion)"),
                el("div", "de-add", block.after || "(deletion)")
            );

            check.addEventListener("change", () => {
                selected[index] = check.checked;
            });

            decisions.append(label, excerpt);
        });

        decisions.append(button("Rebuild selected changes", () => {
            const lines = original.value
                .replace(/\r\n?/g, "\n")
                .match(/[^\n]*\n|[^\n]+$/g) || [];

            let cursor = 0;
            const parts = [];

            blocks.forEach((block, index) => {
                parts.push(lines.slice(cursor, block.start).join(""));
                parts.push(selected[index] ? block.after : block.before);
                cursor = block.end;
            });

            parts.push(lines.slice(cursor).join(""));
            modified.value = parts.join("");
            refreshEditors();
            invalidate();
        }));

        output.append(decisions);

        const approve = el("input");
        approve.type = "checkbox";
        const label = el("label", "de-consent");
        label.append(approve, document.createTextNode(
            "I have reviewed this diff and approve exporting it."
        ));

        const save = button("Download approved patch", () => {
            if (approved !== report) return;
            download("devmind-change.patch", report.diff);
        }, true);

        save.disabled = true;

        approve.addEventListener("change", () => {
            approved = approve.checked ? report : null;
            save.disabled = !approve.checked;
        });

        if (report.validation !== "failed") {
            const persist = button("Save approved patch to history", () =>
                perform(s, async version => {
                    if (approved !== report) {
                        throw new Error("Approve the current patch first.");
                    }

                    await previewPatch(s, {
                        file_id: loaded.id,
                        original_hash: loaded.hash,
                        modified: modified.value
                    }, "patch-history");

                    if (alive(s, version)) await loadPatchHistory(version);
                })
            );

            output.append(label, save, persist);
        }
    }), true);

    const ai = panel(
        "AI patch generator",
        "Describe a change. DevMind will propose replacement code for the selected file."
    );

    const instruction = el("textarea", "de-input de-textarea");
    instruction.maxLength = 1000;
    instruction.placeholder = "Describe the bug or improvement...";
    instruction.setAttribute("aria-label", "Requested code change");

    const consent = el("input");
    consent.type = "checkbox";

    const consentLabel = el("label", "de-consent");
    consentLabel.append(
        consent,
        document.createTextNode(
            "Allow the selected source file and my instruction to be sent to Groq for this request."
        )
    );

    const explanation = el("div", "de-muted");
    explanation.setAttribute("role", "status");

    const generate = button("Generate AI patch", () => perform(s, async version => {
        if (!loaded) throw new Error("Select a source file first.");

        if (instruction.value.trim().length < 3) {
            throw new Error("Describe the required change.");
        }

        if (!consent.checked) {
            throw new Error("Explicit cloud consent is required.");
        }

        const payload = {
            file_id: loaded.id,
            original_hash: loaded.hash,
            instruction: instruction.value.trim(),
            allow_cloud: true
        };

        consent.checked = false;
        explanation.textContent = "Generating proposed changes...";
        invalidate();

        try {
            const proposal = await previewPatch(
                s, payload, "patch-generate"
            );

            if (!alive(s, version)) return;

            modified.value = proposal.modified;
            refreshEditors();
            modified.scrollTop = 0;
            original.scrollTop = 0;

            explanation.textContent =
                `${proposal.provider} / ${proposal.model} | ` +
                `${proposal.duration_ms} ms | ` +
                `${proposal.daily_remaining} AI requests remaining. ` +
                proposal.explanation;

            output.replaceChildren(
                el("p", "de-muted",
                    "AI proposal generated. Syntax: " +
                    proposal.preview.validation +
                    ". Review the changes and click Validate and preview."
                )
            );

        } catch (error) {
            if (alive(s, version)) {
                explanation.textContent = "No new AI proposal was accepted.";
            }
            throw error;
        }
    }), true);

    ai.append(instruction, consentLabel, generate, explanation);

    let syncing = false;

    function syncScroll(from, to) {
        if (syncing) return;
        syncing = true;
        to.scrollTop = from.scrollTop;
        to.scrollLeft = from.scrollLeft;
        requestAnimationFrame(() => { syncing = false; });
    }

    original.addEventListener("scroll", () => syncScroll(original, modified));
    modified.addEventListener("scroll", () => syncScroll(modified, original));

    picker.addEventListener("change", () => {
        explanation.textContent = "";
        consent.checked = false;
    });

    tools.append(picker, validate, button("Reset changes", () => {
        modified.value = original.value;
        refreshEditors();
        invalidate();
    }));

    const history = panel(
        "Saved patch history",
        "Private proposals stored in PostgreSQL. Nothing is automatically applied."
    );

    const historyList = el("div", "de-results");
    history.append(historyList);

    async function loadPatchHistory(version) {
        const data = await previewPatch(s, null, "patch-history", "GET");
        if (!alive(s, version)) return;

        historyList.replaceChildren();

        for (const item of data.patches) {
            const card = el("article", "de-finding");

            card.append(
                el("strong", "", item.path),
                el("small", "de-muted",
                    `${item.validation} | ${new Date(item.created_at).toLocaleString()}`
                )
            );

            card.append(button("Restore proposal", () => perform(s, async v => {
                const saved = await previewPatch(
                    s, null, `patch-history/${item.id}`, "GET"
                );

                const file = await repositoryAPI.source(
                    s.workspace, s.repository, saved.file_id
                );

                const hash = await crypto.subtle.digest(
                    "SHA-256", new TextEncoder().encode(file.content)
                );

                const fingerprint = [...new Uint8Array(hash)]
                    .map(value => value.toString(16).padStart(2, "0")).join("");

                if (!alive(s, v)) return;

                if (fingerprint !== saved.original_hash) {
                    throw new Error("Saved patch is stale. Original source has changed.");
                }

                picker.value = saved.file_id;
                loaded = {id: saved.file_id, hash: fingerprint};
                original.value = file.content;
                modified.value = saved.modified;
                refreshEditors();
                invalidate();
            })));

            const remove = button("Delete saved patch", () => {
                const dialog = el("dialog", "de-delete-dialog");
                dialog.append(
                    el("h3", "", "Delete saved patch?"),
                    el("p", "de-muted", item.path)
                );

                dialog.append(
                    button("Cancel", () => dialog.close()),
                    button("Delete", () => {
                        dialog.close();
                        perform(s, async v => {
                            await previewPatch(
                                s, null, `patch-history/${item.id}`, "DELETE"
                            );
                            if (alive(s, v)) await loadPatchHistory(v);
                        });
                    })
                );

                dialog.addEventListener("close", () => dialog.remove(), {once: true});
                s.root.append(dialog);
                dialog.showModal();
            });

            card.append(remove);
            historyList.append(card);
        }

        if (!data.patches.length) {
            historyList.append(empty("No saved patches."));
        }
    }

    s.body.append(tools, ai, editors, results, history);
    invalidate();

    perform(s, async version => {
        for (let offset = 0; offset < 1500; offset += 500) {
            const data = await repositoryAPI.files(s.workspace, s.repository, offset);
            if (!alive(s, version)) return;

            const files = Array.isArray(data) ? data : data.files;
            if (!Array.isArray(files)) throw new Error("Unexpected source listing.");

            for (const file of files) {
                const option = el("option", "", file.path);
                option.value = file.id;
                picker.append(option);
            }

            if (files.length < 500) break;
        }

        await loadPatchHistory(version);

        const handoff = s.root.dataset.patchHandoff;

        if (handoff) {
            delete s.root.dataset.patchHandoff;
            const finding = JSON.parse(handoff);

            if (finding.repository === s.repository) {
                const option = [...picker.options].find(
                    item => item.textContent === finding.path
                );

                if (option) {
                    const file = await repositoryAPI.source(
                        s.workspace, s.repository, option.value
                    );

                    const hash = await crypto.subtle.digest(
                        "SHA-256", new TextEncoder().encode(file.content)
                    );

                    if (!alive(s, version)) return;

                    picker.value = option.value;
                    loaded = {
                        id: option.value,
                        hash: [...new Uint8Array(hash)]
                            .map(v => v.toString(16).padStart(2, "0")).join("")
                    };

                    original.value = file.content;
                    modified.value = file.content;
                    instruction.value = finding.instruction.slice(0, 1000);
                    refreshEditors();
                    invalidate();
                }
            }
        }
    });
}
