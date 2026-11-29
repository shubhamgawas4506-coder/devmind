import {repositoryAPI} from "../core/repository-api.js";
import {knowledgeToolsAPI as api} from "../core/knowledge-tools-api.js";

let current = null;
let workspace = null;

const categories = ["decision", "convention", "issue", "note"];

function el(tag, cls = "", text = "") {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = String(text);
    return node;
}

function button(text, action, primary = false) {
    const node = el("button", primary ? "dk-primary" : "dk-button", text);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
}

function panel(title) {
    const node = el("section", "dk-panel");
    node.append(el("h2", "", title));
    return node;
}

function alive(state, ticket = state.ticket) {
    return current === state && state.root.isConnected &&
        state.ticket === ticket;
}

function download(filename, content, type) {
    const url = URL.createObjectURL(new Blob([content], {type}));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function unmountKnowledgeTools() {
    if (current?.dialog?.open) current.dialog.close();
    current = null;
}

export async function mountKnowledgeTools(root, page) {
    unmountKnowledgeTools();

    const state = {
        root, page, ticket: 0, busy: false,
        workspace: workspace ||
            document.querySelector("#dm-workspace-select")?.value
    };

    current = state;
    root.replaceChildren();

    const heading = el("div", "dk-heading");
    heading.append(
        el("small", "", "Knowledge / " + page),
        el("h1", "", page === "documentation" ?
            "Technical documentation" : "Engineering memory"),
        el("p", "dk-muted", page === "documentation" ?
            "Explore source-derived signatures, docstrings and documentation coverage." :
            "Preserve private engineering decisions, conventions and repository knowledge.")
    );

    const toolbar = el("div", "dk-toolbar");
    const picker = el("select", "dk-input");
    picker.setAttribute("aria-label", "Repository");
    const status = el("p", "dk-muted", "Loading repositories...");
    status.setAttribute("role", "status");
    const results = el("div", "dk-results");

    state.picker = picker;
    state.status = status;
    state.results = results;

    toolbar.append(picker, button("Refresh", () => load(state)));
    root.append(heading, toolbar, status, results);

    if (!state.workspace) {
        status.textContent = "Select a workspace first.";
        return;
    }

    try {
        const repos = await repositoryAPI.list(state.workspace);
        if (!alive(state)) return;

        for (const repo of repos) {
            picker.add(new Option(repo.name, repo.id));
        }

        if (!repos.length) {
            status.textContent = "Import a repository to begin.";
            return;
        }

        picker.addEventListener("change", () => load(state));
        await load(state);
    } catch (error) {
        if (alive(state)) status.textContent = error.message;
    }
}

async function load(state) {
    if (current !== state || state.busy || !state.picker.value) return;

    const ticket = ++state.ticket;
    const repository = state.picker.value;

    state.repository = repository;
    state.results.replaceChildren();
    state.status.textContent = "Loading repository knowledge...";

    try {
        const data = state.page === "documentation" ?
            await api.documentation(state.workspace, repository) :
            await api.memories(state.workspace, repository);

        if (!alive(state, ticket)) return;

        if (state.page === "documentation") {
            renderDocumentation(state, data);
        } else {
            renderMemory(state, data.memories);
        }

        state.status.textContent = "Repository knowledge loaded.";
    } catch (error) {
        if (alive(state, ticket)) state.status.textContent = error.message;
    }
}

function markdown(data) {
    const lines = [
        "# Repository documentation",
        "",
        "Generated from stored Python source using static AST analysis.",
        "Runtime behavior has not been verified.",
        ""
    ];

    for (const module of data.modules) {
        if (!module.symbols.length && !module.docstring) continue;

        lines.push("## " + module.path, "", module.docstring || "", "");

        for (const item of module.symbols) {
            lines.push(
                "### " + item.name,
                "",
                "Source lines: " + item.start_line + "-" + item.end_line,
                "",
                "    " + item.signature.replace(/\n/g, "\n    "),
                "",
                item.docstring || "No existing docstring.",
                ""
            );
        }
    }

    return lines.join("\n");
}

function renderDocumentation(state, data) {
    const overview = panel("Documentation overview");
    const metrics = el("div", "dk-metrics");
    const summary = data.summary;

    for (const [label, value] of [
        ["Files inspected", summary.files],
        ["Python files completed", summary.supported_files],
        ["Code symbols", summary.symbols],
        ["Documented symbols", summary.documented_symbols],
        ["Missing docstrings", summary.undocumented_symbols],
        ["Coverage", summary.coverage_percent === null ?
            "N/A" : summary.coverage_percent + "%"]
    ]) {
        const metric = el("div", "dk-metric");
        metric.append(el("small", "", label), el("strong", "", value));
        metrics.append(metric);
    }

    overview.append(metrics, el("p", "dk-muted",
        "Coverage measures existing docstrings, not documentation quality. " +
        "Python static analysis only. No repository code is executed."));

    if (summary.limited) {
        overview.append(el("p", "dk-warning", "Analysis limits were reached."));
    }

    const actions = el("div", "dk-toolbar");

    actions.append(
        button("Export Markdown", () => download(
            "devmind-documentation.md", markdown(data), "text/markdown"
        )),
        button("Export JSON", () => download(
            "devmind-documentation.json",
            JSON.stringify(data, null, 2), "application/json"
        ))
    );

    overview.append(actions);

    const explorer = panel("Source reference");
    const controls = el("div", "dk-toolbar");
    const search = el("input", "dk-input");
    search.type = "search";
    search.placeholder = "Search modules, symbols or docstrings";
    search.setAttribute("aria-label", "Search documentation");

    const filter = el("select", "dk-input");
    filter.setAttribute("aria-label", "Documentation filter");
    filter.add(new Option("All symbols", "all"));
    filter.add(new Option("Documented", "documented"));
    filter.add(new Option("Missing docstrings", "missing"));

    const count = el("p", "dk-muted");
    const list = el("div", "dk-list");
    const navigation = el("div", "dk-toolbar");
    let page = 0;

    function render() {
        const query = search.value.trim().toLowerCase();
        const matches = [];

        for (const module of data.modules) {
            for (const item of module.symbols) {
                if (filter.value === "documented" && !item.documented) continue;
                if (filter.value === "missing" && item.documented) continue;

                const text = [
                    module.path, item.name, item.signature, item.docstring
                ].join(" ").toLowerCase();

                if (text.includes(query)) matches.push({module, item});
            }
        }

        const pages = Math.max(1, Math.ceil(matches.length / 25));
        page = Math.min(page, pages - 1);
        list.replaceChildren();
        navigation.replaceChildren();

        count.textContent = matches.length +
            " matching symbols | Page " + (page + 1) + " of " + pages;

        for (const {module, item} of matches.slice(page * 25, page * 25 + 25)) {
            const card = el("article", "dk-record");
            card.append(
                el("small", "dk-muted", item.kind + " | " +
                    module.path + ":" + item.start_line),
                el("h3", "", item.name),
                el("pre", "dk-code", item.signature),
                el("p", "dk-content", item.docstring || "No existing docstring.")
            );
            list.append(card);
        }

        if (!matches.length) {
            list.append(el("p", "dk-muted", "No matching symbols."));
        }

        const previous = button("Previous", () => { page--; render(); });
        const next = button("Next", () => { page++; render(); });
        previous.disabled = page === 0;
        next.disabled = page + 1 >= pages;
        navigation.append(previous, next);
    }

    search.addEventListener("input", () => { page = 0; render(); });
    filter.addEventListener("change", () => { page = 0; render(); });

    controls.append(search, filter);
    explorer.append(controls, count, list, navigation);
    state.results.append(overview, explorer);
    render();
}

function renderMemory(state, records) {
    const overview = panel("Private repository memory");

    overview.append(
        el("p", "dk-muted",
            "Your records are stored in PostgreSQL and visible only to you " +
            "while you have repository access. They are not sent to AI providers."),
        el("p", "dk-muted", records.length + " / 200 records")
    );

    const controls = el("div", "dk-toolbar");
    const search = el("input", "dk-input");
    search.type = "search";
    search.placeholder = "Search engineering memory";
    search.setAttribute("aria-label", "Search engineering memory");

    const filter = el("select", "dk-input");
    filter.setAttribute("aria-label", "Memory category");
    filter.add(new Option("All categories", "all"));

    for (const category of categories) {
        filter.add(new Option(category, category));
    }

    controls.append(
        search, filter,
        button("New memory", () => editMemory(state), true)
    );

    const list = el("div", "dk-list");

    function render() {
        list.replaceChildren();

        const query = search.value.trim().toLowerCase();

        const matches = records.filter(item =>
            (filter.value === "all" || item.category === filter.value) &&
            (item.title + " " + item.content).toLowerCase().includes(query)
        );

        for (const item of matches) {
            const card = el("article", "dk-record");
            const actions = el("div", "dk-toolbar");

            actions.append(
                button("Edit", () => editMemory(state, item)),
                button("Delete", async () => {
                    if (!await confirmMemoryDeletion(state, item)) return;

                    await mutate(state, () => api.remove(
                        state.workspace, state.repository, item.id
                    ));
                })
            );

            card.append(
                el("small", "dk-category", item.category),
                el("h3", "", item.title),
                el("p", "dk-content", item.content),
                el("small", "dk-muted", "Updated " +
                    new Date(item.updated_at).toLocaleString()),
                actions
            );

            list.append(card);
        }

        if (!matches.length) {
            list.append(el("p", "dk-muted",
                "No matching memories. Create a record to preserve knowledge."));
        }
    }

    search.addEventListener("input", render);
    filter.addEventListener("change", render);

    overview.append(controls, list);
    state.results.append(overview);
    render();
}


function confirmMemoryDeletion(state, item) {
    return new Promise(resolve => {
        if (current !== state || state.busy) {
            resolve(false);
            return;
        }

        state.dialog?.remove();

        const dialog = el("dialog", "dk-dialog dk-delete-dialog");
        dialog.setAttribute("aria-labelledby", "dk-delete-title");
        dialog.setAttribute("aria-describedby", "dk-delete-description");

        const header = el("div", "dk-delete-header");
        const symbol = el("div", "dk-delete-icon");

        symbol.innerHTML = `
            <svg width="24" height="24" viewBox="0 0 24 24"
                fill="none" stroke="currentColor"
                stroke-width="1.7" stroke-linecap="round"
                stroke-linejoin="round" aria-hidden="true">
                <path d="M3 6h18"/>
                <path d="M19 6v14a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V6"/>
                <path d="M8 6V3h8v3"/>
                <path d="M10 10v7M14 10v7"/>
            </svg>
        `;

        const close = button("X", () => dialog.close("cancel"));
        close.className = "dk-delete-close";
        close.setAttribute("aria-label", "Close confirmation");

        header.append(symbol, close);

        const eyebrow = el(
            "small", "dk-delete-eyebrow", "ENGINEERING MEMORY"
        );

        const title = el("h2", "", "Delete this memory?");
        title.id = "dk-delete-title";

        const description = el(
            "p", "dk-delete-description",
            "This engineering memory will be permanently deleted " +
            "from your repository. This action cannot be undone."
        );
        description.id = "dk-delete-description";

        const preview = el("div", "dk-delete-preview");
        preview.append(
            el("small", "dk-delete-category", item.category),
            el("strong", "", item.title)
        );

        const actions = el("div", "dk-delete-actions");

        const cancel = button(
            "Cancel", () => dialog.close("cancel")
        );

        const remove = button(
            "Delete memory", () => dialog.close("delete")
        );
        remove.className = "dk-delete-danger";

        actions.append(cancel, remove);

        dialog.append(
            header, eyebrow, title,
            description, preview, actions
        );

        const ticket = state.ticket;

        dialog.addEventListener("close", () => {
            const approved =
                dialog.returnValue === "delete" &&
                alive(state, ticket);

            dialog.remove();

            if (state.dialog === dialog) {
                state.dialog = null;
            }

            resolve(approved);
        }, {once: true});

        dialog.addEventListener("cancel", event => {
            event.preventDefault();
            dialog.close("cancel");
        });

        state.root.append(dialog);
        state.dialog = dialog;
        dialog.showModal();
        cancel.focus();
    });
}

async function mutate(state, operation) {
    if (current !== state || state.busy) return;

    state.busy = true;
    state.picker.disabled = true;
    const ticket = state.ticket;
    state.status.textContent = "Saving changes...";

    try {
        await operation();
        if (!alive(state, ticket)) return;

        if (state.dialog?.open) state.dialog.close();

        state.busy = false;
        await load(state);
    } catch (error) {
        if (alive(state, ticket)) {
            state.status.textContent =
                error.message + " Refresh before retrying.";
            const errorNode = state.dialog?.querySelector(".dk-error");
            if (errorNode) errorNode.textContent = error.message;
        }
    } finally {
        if (current === state) {
            state.busy = false;
            state.picker.disabled = false;
        }
    }
}

function editMemory(state, item = null) {
    if (current !== state || state.busy) return;

    state.dialog?.remove();

    const dialog = el("dialog", "dk-dialog");
    const form = el("form", "dk-form");
    const category = el("select", "dk-input");

    for (const value of categories) {
        category.add(new Option(value, value));
    }

    category.value = item?.category || "note";

    const title = el("input", "dk-input");
    title.required = true;
    title.maxLength = 150;
    title.value = item?.title || "";

    const content = el("textarea", "dk-input");
    content.required = true;
    content.maxLength = 4000;
    content.rows = 8;
    content.value = item?.content || "";

    function field(name, control) {
        const label = el("label", "dk-field", name);
        label.append(control);
        return label;
    }

    const actions = el("div", "dk-toolbar");
    const save = el("button", "dk-primary", "Save memory");
    save.type = "submit";

    actions.append(
        button("Cancel", () => dialog.close()),
        save
    );

    const error = el("p", "dk-error");
    error.setAttribute("role", "alert");

    form.append(
        el("h2", "", item ? "Edit memory" : "New engineering memory"),
        field("Category", category),
        field("Title", title),
        field("Engineering knowledge", content),
        el("p", "dk-muted", "Do not store passwords, tokens or credentials."),
        error,
        actions
    );

    const repository = state.repository;
    const ticket = state.ticket;

    form.addEventListener("submit", async event => {
        event.preventDefault();

        if (!alive(state, ticket) || state.busy) return;

        const payload = {
            category: category.value,
            title: title.value.trim(),
            content: content.value.trim()
        };

        if (!payload.title || !payload.content) {
            error.textContent = "Title and content are required.";
            return;
        }

        save.disabled = true;

        try {
            await mutate(state, () => item ?
                api.update(state.workspace, repository, item.id, payload) :
                api.create(state.workspace, repository, payload));
        } finally {
            save.disabled = false;
        }
    });

    dialog.append(form);
    state.root.append(dialog);
    state.dialog = dialog;

    dialog.addEventListener("close", () => dialog.remove());
    dialog.showModal();
    title.focus();
}

document.addEventListener("devmind:workspace-changed", event => {
    const next = event.detail?.workspace?.id || null;
    const changed = workspace !== next;
    workspace = next;

    if (changed && current?.root.isConnected) {
        mountKnowledgeTools(current.root, current.page);
    }
});
