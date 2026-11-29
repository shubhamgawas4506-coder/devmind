import {repositoryAPI as api} from "../core/repository-api.js";

let workspace = null;
let root = null;
let generation = 0;
let fileGeneration = 0;
let selected = null;
let busy = false;

const number = value => Number(value || 0).toLocaleString();

function bytes(value) {
    if (value >= 1048576) {
        return `${(value / 1048576).toFixed(2)} MiB`;
    }
    if (value >= 1024) {
        return `${(value / 1024).toFixed(1)} KiB`;
    }
    return `${value || 0} B`;
}

function element(tag, className = "", text = "") {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
}

function button(label, action, className = "dm-secondary") {
    const node = element("button", className, label);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
}

function current(version) {
    return version === generation &&
        root?.isConnected &&
        location.hash === "#repositories";
}

function canWrite() {
    return ["owner", "admin", "member"].includes(workspace?.role);
}

function canDelete() {
    return ["owner", "admin"].includes(workspace?.role);
}

function notify(message, error = false) {
    const node = root?.querySelector(".dm-repo-message");
    if (!node) return;

    node.textContent = message;
    node.classList.toggle("dm-error", error);
    node.hidden = !message;
}

function invalidate() {
    root?.querySelectorAll(".dm-repo-dialog").forEach(dialog => {
        dialog.querySelectorAll("input[type=password]").forEach(
            input => input.value = ""
        );
        if (dialog.open) dialog.close();
        dialog.remove();
    });
    generation++;
    fileGeneration++;
    selected = null;
    busy = false;
}

export function unmountRepositories() {
    invalidate();
    root = null;
}

export function mountRepositories(container) {
    invalidate();
    root = container;

    // Static markup only. Repository data uses textContent.
    root.innerHTML = `
        <section class="dm-repo-page">
            <header class="dm-repo-heading">
                <div>
                    <span class="dm-kicker">ENGINEERING / SOURCE INTELLIGENCE</span>
                    <h1>Repositories</h1>
                    <p>Import, explore and manage your source code.</p>
                </div>
                <div class="dm-repo-actions">
                    <button type="button" class="dm-secondary"
                        id="dm-repo-refresh">Refresh</button>
                    <button type="button" class="dm-primary"
                        id="dm-repo-import">+ Import repository</button>
                </div>
            </header>

            <p class="dm-repo-message" role="status" hidden></p>
            <div id="dm-repo-summary" class="dm-repo-summary"></div>
            <div id="dm-repo-list" class="dm-repo-list"></div>
            <div id="dm-repo-detail"></div>
        </section>
    `;

    root.querySelector("#dm-repo-refresh")
        .addEventListener("click", () => loadRepositories());

    const importButton = root.querySelector("#dm-repo-import");

    importButton.hidden = !canWrite();
    importButton.addEventListener("click", openImport);

    loadRepositories();
}

document.addEventListener("devmind:workspace-changed", event => {
    const next = event.detail.workspace;
    const unchanged = workspace?.id === next?.id &&
        workspace?.role === next?.role;
    workspace = next;

    if (unchanged) return;

    if (root?.isConnected &&
        location.hash === "#repositories") {
        mountRepositories(root);
    }
});

async function loadRepositories(force = false) {
    if (!root?.isConnected || (busy && !force)) return;

    const version = ++generation;
    fileGeneration++;
    selected = null;
    busy = false;

    const list = root.querySelector("#dm-repo-list");
    const summary = root.querySelector("#dm-repo-summary");
    const detail = root.querySelector("#dm-repo-detail");

    list.replaceChildren();
    summary.replaceChildren();
    detail.replaceChildren();
    notify("");

    if (!workspace) {
        list.append(element(
            "div", "dm-repo-empty",
            "Select or create a workspace to get started."
        ));
        return;
    }

    list.append(element(
        "div", "dm-repo-empty", "Loading repositories..."
    ));

    try {
        const repositories = await api.list(workspace.id);

        if (!current(version)) return;

        list.replaceChildren();

        const totals = [
            ["Repositories", repositories.length],
            ["Source files", repositories.reduce(
                (sum, item) => sum + item.file_count, 0
            )],
            ["Lines of code", repositories.reduce(
                (sum, item) => sum + item.total_lines, 0
            )],
            ["Source storage", bytes(repositories.reduce(
                (sum, item) => sum + item.total_bytes, 0
            ))]
        ];

        for (const [label, value] of totals) {
            const card = element("div", "dm-repo-metric");
            card.append(
                element("span", "", label),
                element("strong", "",
                    typeof value === "number" ? number(value) : value
                )
            );
            summary.append(card);
        }

        if (!repositories.length) {
            const empty = element("div", "dm-repo-empty");

            empty.append(
                element("h2", "", "Your source code starts here"),
                element("p", "",
                    "Import a GitHub repository or upload a ZIP archive."
                )
            );

            if (canWrite()) {
                empty.append(button(
                    "Import your first repository",
                    openImport,
                    "dm-primary"
                ));
            }

            list.append(empty);
            return;
        }

        for (const repository of repositories) {
            list.append(repositoryCard(repository));
        }
    } catch (error) {
        if (!current(version)) return;

        list.replaceChildren(
            element("div", "dm-repo-empty", "Unable to load repositories.")
        );
        notify(error.message, true);
    }
}

function repositoryCard(repository) {
    const card = element("article", "dm-repo-card");

    const top = element("div", "dm-repo-card-top");

    top.append(
        element("span", "dm-repo-source",
            repository.source_type === "github" ? "GITHUB" : "ZIP ARCHIVE"
        ),
        element("span", "dm-repo-status", repository.status)
    );

    const title = element("h2", "", repository.name);

    const description = element(
        "p", "dm-repo-description",
        repository.description || "No description provided."
    );

    const metadata = element("div", "dm-repo-card-meta");

    metadata.append(
        element("span", "", `${number(repository.file_count)} files`),
        element("span", "", `${number(repository.total_lines)} lines`),
        element("span", "", bytes(repository.total_bytes))
    );

    card.append(top, title, description, metadata);

    if (repository.branch) {
        card.append(element(
            "div", "dm-repo-branch", `Branch: ${repository.branch}`
        ));
    }

    card.append(button(
        "Explore repository",
        () => openRepository(repository),
        "dm-secondary dm-repo-open"
    ));

    return card;
}

function openImport() {
    if (!workspace || !canWrite() || busy) return;

    const version = generation;
    const workspaceId = workspace.id;

    const dialog = element("dialog", "dm-repo-dialog");

    dialog.innerHTML = `
        <div class="dm-dialog-heading">
            <h2>Import repository</h2>
            <button type="button" class="dm-secondary"
                data-close>Close</button>
        </div>

        <p class="dm-repo-muted">
            Import a read-only source snapshot into this workspace.
        </p>

        <form class="dm-form">
            <label>Import method
                <select name="method">
                    <option value="github">GitHub repository</option>
                    <option value="zip">ZIP archive</option>
                </select>
            </label>

            <div data-github class="dm-repo-fields">
                <label>GitHub repository URL
                    <input name="url" type="url"
                        placeholder="https://github.com/owner/repository"
                        maxlength="2048" required>
                </label>

                <label>Branch (optional)
                    <input name="branch" maxlength="255"
                        placeholder="Default branch">
                </label>

                <label>Access token (private repositories only)
                    <input name="token" type="password"
                        maxlength="512" autocomplete="off"
                        spellcheck="false">
                </label>

                <small class="dm-repo-muted">
                    Use a read-only token. DevMind does not save it.
                    Imported private source is visible to workspace members.
                </small>
            </div>

            <div data-zip class="dm-repo-fields" hidden>
                <label>ZIP archive
                    <input name="file" type="file"
                        accept=".zip,application/zip" disabled>
                </label>

                <label>Description
                    <textarea name="description"
                        maxlength="2000" rows="3" disabled></textarea>
                </label>

                <small class="dm-repo-muted">
                    Maximum archive size: 20 MiB.
                </small>
            </div>

            <label>Repository name
                <input name="name" minlength="2" maxlength="150"
                    placeholder="Optional for GitHub">
            </label>

            <p class="dm-error" role="alert" hidden></p>

            <button class="dm-primary" type="submit">
                Import repository
            </button>
        </form>
    `;

    root.append(dialog);

    const form = dialog.querySelector("form");
    const method = form.elements.method;
    const submit = form.querySelector('[type="submit"]');
    const errorBox = form.querySelector(".dm-error");

    function syncMethod() {
        const zip = method.value === "zip";

        for (const [selector, enabled] of [
            ["[data-github]", !zip],
            ["[data-zip]", zip]
        ]) {
            const group = form.querySelector(selector);
            group.hidden = !enabled;

            group.querySelectorAll("input, textarea")
                .forEach(input => input.disabled = !enabled);
        }

        form.elements.url.required = !zip;
        form.elements.file.required = zip;
        form.elements.name.required = zip;
        form.elements.name.placeholder =
            zip ? "Repository name" : "Optional for GitHub";
    }

    method.addEventListener("change", syncMethod);

    form.elements.file.addEventListener("change", () => {
        const file = form.elements.file.files[0];

        if (file && !form.elements.name.value) {
            form.elements.name.value =
                file.name.replace(/\.zip$/i, "").slice(0, 150);
        }
    });

    dialog.querySelector("[data-close]")
        .addEventListener("click", () => dialog.close());

    dialog.addEventListener("close", () => {
        form.reset();
        dialog.remove();
    });

    dialog.addEventListener("cancel", event => {
        if (submit.disabled) event.preventDefault();
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();

        if (busy || !current(version)) return;

        errorBox.hidden = true;

        const zip = method.value === "zip";
        const name = form.elements.name.value.trim();
        const file = form.elements.file.files[0];

        if (zip && (!file || file.size > 20 * 1024 * 1024)) {
            errorBox.textContent = "Choose a ZIP archive under 20 MiB.";
            errorBox.hidden = false;
            return;
        }

        let payload;

        if (zip) {
            payload = new FormData();
            payload.append("file", file);
            payload.append("name", name);
            payload.append(
                "description",
                form.elements.description.value.trim()
            );
        } else {
            payload = {
                url: form.elements.url.value.trim()
            };

            const branch = form.elements.branch.value.trim();
            const token = form.elements.token.value.trim();

            if (name) payload.name = name;
            if (branch) payload.branch = branch;
            if (token) payload.token = token;

            form.elements.token.value = "";
        }

        busy = true;

        const controls = [...dialog.querySelectorAll(
            "button, input, select, textarea"
        )];

        const states = controls.map(control => control.disabled);

        controls.forEach(control => control.disabled = true);
        submit.textContent = "Importing source code...";

        try {
            const result = zip
                ? await api.importZip(workspaceId, payload)
                : await api.importGitHub(workspaceId, payload);

            document.dispatchEvent(new CustomEvent(
                "devmind:repositories-changed",
                {detail: {workspaceId}}
            ));

            if (!current(version)) return;

            dialog.close();
            const refreshVersion = generation + 1;
            await loadRepositories(true);

            if (current(refreshVersion) &&
                workspace?.id === workspaceId) {
                notify(
                    `Imported ${result.repository.name}. ` +
                    `${result.skipped_files} files skipped.`
                );
            }
        } catch (error) {
            if (!current(version)) return;

            errorBox.textContent = error.message;
            errorBox.hidden = false;
        } finally {
            if (!zip && payload) delete payload.token;

            controls.forEach((control, index) => {
                control.disabled = states[index];
            });

            submit.textContent = "Import repository";

            if (current(version)) busy = false;
        }
    });

    syncMethod();
    dialog.showModal();
}

async function openRepository(repository) {
    if (!workspace || busy) return;

    const version = ++generation;
    fileGeneration++;
    const workspaceId = workspace.id;
    selected = repository.id;

    const detail = root.querySelector("#dm-repo-detail");

    detail.replaceChildren(
        element("div", "dm-repo-empty", "Loading repository files...")
    );

    try {
        const [statistics, metadata] = await Promise.all([
            api.statistics(workspaceId, repository.id),
            api.details(workspaceId, repository.id)
        ]);

        if (!current(version)) return;

        const files = [];

        for (let offset = 0; offset < 1500; offset += 500) {
            const page = await api.files(
                workspaceId, repository.id, offset
            );

            if (!current(version)) return;

            files.push(...page);

            if (page.length < 500) break;
        }

        renderExplorer(metadata, statistics, files, version);
    } catch (error) {
        if (!current(version)) return;

        detail.replaceChildren(
            element("div", "dm-repo-empty", error.message)
        );
    }
}

function renderExplorer(repository, statistics, files, version) {
    const detail = root.querySelector("#dm-repo-detail");
    detail.replaceChildren();

    const panel = element("section", "dm-repo-explorer");
    const header = element("div", "dm-repo-explorer-header");
    const identity = element("div");

    identity.append(
        element("span", "dm-kicker", "REPOSITORY INTELLIGENCE"),
        element("h2", "", repository.name),
        element("p", "dm-repo-muted",
            repository.source_url || "Uploaded ZIP snapshot"
        )
    );

    const actions = element("div", "dm-repo-actions");

    if (canWrite()) {
        actions.append(button(
            "Edit", () => editRepository(repository, version)
        ));
    }

    if (canDelete()) {
        actions.append(button(
            "Delete",
            () => deleteRepository(repository, version),
            "dm-danger"
        ));
    }

    actions.append(button("Close", () => {
        if (busy) return;
        generation++;
        fileGeneration++;
        selected = null;
        detail.replaceChildren();
    }));

    header.append(identity, actions);
    panel.append(header, languagePanel(statistics));

    const layout = element("div", "dm-repo-explorer-layout");
    const sidebar = element("aside", "dm-repo-tree-panel");

    sidebar.append(element("h3", "", "Source files"));

    const search = element("input", "dm-repo-search");
    search.type = "search";
    search.placeholder = "Search files...";
    search.setAttribute("aria-label", "Search repository files");

    const tree = element("div", "dm-repo-tree");

    const viewer = element("section", "dm-repo-viewer");

    viewer.append(element(
        "div", "dm-repo-empty",
        "Select a source file to inspect its contents."
    ));

    sidebar.append(search, tree);
    layout.append(sidebar, viewer);
    panel.append(layout);
    detail.append(panel);

    function renderTree() {
        tree.replaceChildren();

        const query = search.value.trim().toLowerCase();

        const matches = files.filter(file =>
            file.path.toLowerCase().includes(query)
        );

        if (!matches.length) {
            tree.append(element(
                "p", "dm-repo-muted", "No matching files."
            ));
            return;
        }

        const hierarchy = {
            folders: new Map(),
            files: []
        };

        for (const file of matches) {
            const parts = file.path.split("/");
            const filename = parts.pop();

            let node = hierarchy;

            for (const part of parts) {
                if (!node.folders.has(part)) {
                    node.folders.set(part, {
                        folders: new Map(),
                        files: []
                    });
                }

                node = node.folders.get(part);
            }

            node.files.push({file, filename});
        }

        function appendNode(parent, node) {
            for (const [name, child] of [...node.folders].sort(
                ([a], [b]) => a.localeCompare(b)
            )) {
                const folder = element("details", "dm-repo-folder");

                folder.open = Boolean(query);

                folder.append(element("summary", "", name));

                const children = element("div", "dm-repo-children");

                appendNode(children, child);
                folder.append(children);
                parent.append(folder);
            }

            for (const {file, filename} of node.files) {
                const item = button(
                    filename,
                    () => openFile(
                        repository, file, viewer, version
                    ),
                    "dm-repo-file"
                );

                item.title = file.path;

                item.addEventListener("click", () => {
                    tree.querySelectorAll(".dm-repo-file")
                        .forEach(node =>
                            node.classList.remove("active")
                        );

                    item.classList.add("active");
                });

                parent.append(item);
            }
        }

        appendNode(tree, hierarchy);
    }

    search.addEventListener("input", renderTree);
    renderTree();

    detail.scrollIntoView({
        behavior: "auto",
        block: "start"
    });
}

function languagePanel(statistics) {
    const panel = element("div", "dm-repo-languages");

    panel.append(element("h3", "", "Language distribution"));

    const distribution = element("div", "dm-repo-language-grid");

    for (const language of statistics.languages) {
        const percent = statistics.total_bytes
            ? language.bytes / statistics.total_bytes * 100
            : 0;

        const item = element("div", "dm-repo-language");

        const label = element("div", "dm-repo-language-label");

        label.append(
            element("strong", "", language.language),
            element("span", "", `${percent.toFixed(1)}%`)
        );

        const track = element("div", "dm-repo-language-track");
        const fill = element("div", "dm-repo-language-fill");

        fill.style.width = `${Math.min(100, percent)}%`;

        track.append(fill);

        item.append(
            label,
            track,
            element("small", "dm-repo-muted",
                `${number(language.files)} files / ` +
                `${number(language.lines)} lines`
            )
        );

        distribution.append(item);
    }

    panel.append(distribution);
    return panel;
}

async function openFile(repository, file, viewer, version) {
    const requestId = ++fileGeneration;
    const workspaceId = workspace.id;

    viewer.replaceChildren(
        element("div", "dm-repo-empty", "Loading source...")
    );

    try {
        const source = await api.source(
            workspaceId, repository.id, file.id
        );

        if (!current(version) ||
            requestId !== fileGeneration) return;

        const toolbar = element("div", "dm-repo-viewer-toolbar");

        const identity = element("div");

        identity.append(
            element("strong", "", source.path),
            element("small", "dm-repo-muted",
                `${source.language} / ${bytes(source.size_bytes)}`
            )
        );

        const copy = button("Copy code", async () => {
            try {
                await navigator.clipboard.writeText(source.content);
                copy.textContent = "Copied";
            } catch {
                copy.textContent = "Copy unavailable";
            }
        });

        toolbar.append(identity, copy);

        const code = element("pre", "dm-repo-code");
        const lines = source.content.split(/\r\n|\n|\r/);

        // Avoid creating hundreds of thousands of DOM nodes.
        const maximum = 5000;
        const visible = lines.slice(0, maximum);

        const gutter = element(
            "span", "dm-repo-line-numbers",
            visible.map((_, index) => index + 1).join("\n")
        );

        const content = element(
            "code", "dm-repo-code-content", visible.join("\n")
        );

        code.append(gutter, content);

        viewer.replaceChildren(toolbar, code);

        if (lines.length > maximum) {
            viewer.append(element(
                "p", "dm-repo-muted dm-repo-code-note",
                "Showing the first 5,000 lines. Copy code includes the complete file."
            ));
        }
    } catch (error) {
        if (!current(version) ||
            requestId !== fileGeneration) return;

        viewer.replaceChildren(
            element("div", "dm-repo-empty", error.message)
        );
    }
}

function editRepository(repository, version) {
    if (!current(version) || !canWrite() || busy) return;

    const workspaceId = workspace.id;

    const dialog = element("dialog", "dm-repo-dialog");

    dialog.innerHTML = `
        <div class="dm-dialog-heading">
            <h2>Edit repository</h2>
            <button class="dm-secondary" type="button"
                data-close>Cancel</button>
        </div>

        <form class="dm-form">
            <label>Name
                <input name="name" minlength="2"
                    maxlength="150" required>
            </label>

            <label>Description
                <textarea name="description"
                    maxlength="2000" rows="4"></textarea>
            </label>

            <p class="dm-error" role="alert" hidden></p>

            <button class="dm-primary" type="submit">
                Save changes
            </button>
        </form>
    `;

    root.append(dialog);

    const form = dialog.querySelector("form");

    form.elements.name.value = repository.name;
    form.elements.description.value = repository.description;

    dialog.querySelector("[data-close]")
        .addEventListener("click", () => dialog.close());

    dialog.addEventListener("close", () => dialog.remove());

    dialog.addEventListener("cancel", event => {
        if (busy) event.preventDefault();
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();

        if (busy || !current(version)) return;

        busy = true;

        const controls = [...dialog.querySelectorAll(
            "button, input, select, textarea"
        )];
        const states = controls.map(control => control.disabled);
        controls.forEach(control => control.disabled = true);

        try {
            await api.update(workspaceId, repository.id, {
                name: form.elements.name.value.trim(),
                description: form.elements.description.value.trim()
            });

            document.dispatchEvent(new CustomEvent(
                "devmind:repositories-changed",
                {detail: {workspaceId}}
            ));

            if (!current(version)) return;

            dialog.close();
            await loadRepositories(true);
        } catch (error) {
            if (!current(version)) return;

            const message = form.querySelector(".dm-error");
            message.textContent = error.message;
            message.hidden = false;
        } finally {
            if (current(version)) busy = false;
            controls.forEach((control, index) => {
                control.disabled = states[index];
            });
        }
    });

    dialog.showModal();
}

async function deleteRepository(repository, version) {
    if (!current(version) || !canDelete() || busy) return;

    if (!confirm(
        `Permanently delete "${repository.name}" and its imported source files?`
    )) return;

    const workspaceId = workspace.id;
    busy = true;

    try {
        await api.remove(workspaceId, repository.id);

        document.dispatchEvent(new CustomEvent(
            "devmind:repositories-changed",
            {detail: {workspaceId}}
        ));

        if (!current(version)) return;

        const refreshVersion = generation + 1;
        await loadRepositories(true);

        if (current(refreshVersion)) {
            notify("Repository deleted.");
        }
    } catch (error) {
        if (current(version)) notify(error.message, true);
    } finally {
        if (current(version)) busy = false;
    }
}
