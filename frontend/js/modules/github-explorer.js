
let active = null;
let mountedRoot = null;

function el(tag, cls = "", text = "") {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    return node;
}

function button(text, handler) {
    const node = el("button", "button button-small", text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
}

function panel(title, description) {
    const node = el("section", "panel dg-panel");
    node.append(el("h2", "", title), el("p", "muted", description));
    return node;
}

export function unmountGitHubExplorer() {
    mountedRoot = null;
    if (active) {
        active.token.value = "";
        active.controller?.abort();
    }

    active = null;
}

export function mountGitHubExplorer(root) {
    unmountGitHubExplorer();
    mountedRoot = root;

    const workspace = document.getElementById("dm-workspace-select")?.value;

    root.replaceChildren();

    const shell = el("div", "dg-shell");
    const heading = el("div", "dg-heading");

    heading.append(
        el("div", "eyebrow", "Engineering integrations"),
        el("h1", "", "GitHub"),
        el("p", "muted",
            "Explore repositories, branches, commits, pull requests and issues.")
    );

    shell.append(heading);
    root.append(shell);

    if (!workspace) {
        shell.append(el("p", "muted", "Select a workspace first."));
        return;
    }

    const credentials = panel(
        "GitHub access",
        "Public repositories work without a token. Private access requires your own token."
    );

    const token = el("input", "dg-input");
    token.type = "password";
    token.placeholder = "Optional GitHub personal access token";
    token.autocomplete = "off";
    token.maxLength = 512;
    token.setAttribute("aria-label", "GitHub personal access token");

    const accountStatus = el("p", "muted", "Anonymous access");

    const state = {
        token, root, workspace,
        controller: null,
        busy: false,
        page: 1,
        resource: "repository"
    };

    active = state;

    const repoPanel = panel(
        "Repository explorer",
        "Enter a GitHub repository URL to retrieve live information."
    );

    const url = el("input", "dg-input");
    url.type = "url";
    url.placeholder = "https://github.com/owner/repository";
    url.maxLength = 2048;
    url.setAttribute("aria-label", "GitHub repository URL");

    const tabs = el("div", "dg-tabs");
    const results = el("div", "dg-results");
    const status = el("p", "muted");
    status.setAttribute("role", "status");

    const controls = [];

    async function request(resource, page = 1, extra = {}) {
        if (active !== state || state.busy) return;

        if (resource !== "account" && !url.value.trim()) {
            status.textContent = "Enter a repository URL.";
            return;
        }

        state.busy = true;
        state.controller = new AbortController();

        controls.forEach(node => node.disabled = true);
        token.disabled = true;
        url.disabled = true;
        status.textContent = "Retrieving live GitHub data...";

        try {
            const csrf = document.cookie.split("; ")
                .find(value => value.startsWith("devmind_csrf="))
                ?.slice("devmind_csrf=".length) || "";

            const response = await fetch(
                `/api/v1/workspaces/${encodeURIComponent(workspace)}/github/explore`,
                {
                    method: "POST",
                    credentials: "same-origin",
                    cache: "no-store",
                    redirect: "error",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRF-Token": csrf
                    },
                    signal: AbortSignal.any([
                        state.controller.signal,
                        AbortSignal.timeout(30000)
                    ]),
                    body: JSON.stringify({
                        resource,
                        url: url.value.trim(),
                        token: token.value.trim() || null,
                        page,
                        ...extra
                    })
                }
            );

            const data = await response.json();

            if (!response.ok) {
                throw new Error(
                    typeof data.detail === "string"
                        ? data.detail : `GitHub request failed (HTTP ${response.status}). ${
                            Array.isArray(data.detail)
                                ? data.detail.map(item =>
                                    `${(item.loc || []).join(".")}: ${item.type || "invalid"}`
                                ).join("; ")
                                : ""
                        }`
                );
            }

            if (active !== state) return;

            status.textContent = data.quota?.remaining == null
                ? "Live GitHub response received."
                : `GitHub requests remaining: ${data.quota.remaining}`;

            if (resource === "account") {
                accountStatus.textContent =
                    `Verified account: ${data.login}`;
                return;
            }

            state.resource = resource;
            state.page = page;

            results.replaceChildren();

            if (data.detail || data.files) {
                renderInspection(data, resource, page, extra);
            } else if (data.repository) {
                const repo = data.repository;
                const summary = el("article", "dg-card");

                summary.append(
                    el("h2", "", repo.name),
                    el("p", "muted", repo.description || "No description"),
                    el("p", "", repo.private ? "Private repository" : "Public repository")
                );

                const metrics = el("div", "dg-metrics");

                for (const [label, value] of [
                    ["Stars", repo.stars],
                    ["Forks", repo.forks],
                    ["Open issues and PRs", repo.open_issues],
                    ["Default branch", repo.default_branch],
                    ["Language", repo.language || "Unknown"]
                ]) {
                    const metric = el("div", "dg-metric");
                    metric.append(
                        el("small", "muted", label),
                        el("strong", "", String(value))
                    );
                    metrics.append(metric);
                }

                summary.append(metrics);
                results.append(summary);

            } else {
                results.append(el("h3", "", `${resource.toUpperCase()} | Page ${page}`));

                if (!data.items.length) {
                    results.append(el("p", "muted", "No matching records on this page."));
                }

                for (const item of data.items) {
                    const card = el("article", "dg-card");

                    card.append(el("strong", "",
                        (item.number ? `#${item.number} ` : "") + item.title
                    ));

                    const details = [
                        item.state,
                        item.author,
                        item.sha?.slice(0, 12),
                        item.protected ? "Protected branch" : "",
                        item.date
                    ].filter(Boolean);

                    card.append(el("p", "muted", details.join(" | ")));
                    if (resource === "pulls" && item.number) {
                        card.append(
                            button("Inspect pull request", () =>
                                request("pull_detail", 1, {number: item.number})),
                            button("View changed files", () =>
                                request("pull_files", 1, {number: item.number}))
                        );
                    }

                    if (resource === "issues" && item.number) {
                        card.append(button("Inspect issue", () =>
                            request("issue_detail", 1, {number: item.number})));
                    }

                    if (resource === "commits" && item.sha) {
                        card.append(
                            button("Use as base", () => base.value = item.sha),
                            button("Use as head", () => head.value = item.sha)
                        );
                    }

                    results.append(card);
                }

                const pagination = el("div", "dg-tabs");

                const previous = button("Previous", () =>
                    request(resource, page - 1)
                );

                const next = button("Next page", () =>
                    request(resource, page + 1)
                );

                previous.disabled = page <= 1;
                next.disabled = !data.quota?.has_next || page >= 100;

                pagination.append(previous, next);
                results.append(pagination);
            }

        } catch (error) {
            if (active !== state) return;

            status.textContent = error.message || "GitHub request failed.";

            if (resource === "account") {
                accountStatus.textContent = "Account not verified";
            } else {
                results.replaceChildren();
            }

        } finally {
            if (active === state) {
                state.busy = false;
                controls.forEach(node => node.disabled = false);
                token.disabled = false;
                url.disabled = false;
            }
        }
    }

    function renderInspection(data, resource, page, extra) {
        const detail = data.detail;

        if (detail) {
            const card = el("article", "dg-card");
            card.append(el("h2", "", detail.title || "Commit comparison"));

            for (const [key, value] of Object.entries(detail)) {
                if (["title", "body"].includes(key)) continue;
                card.append(el("p", "muted",
                    `${key.replaceAll("_", " ")}: ${value ?? "Unknown"}`));
            }

            if (detail.body) {
                card.append(el("pre", "dg-description", detail.body));
            }

            if (resource === "pull_detail") {
                card.append(button("Inspect changed files", () =>
                    request("pull_files", 1, extra)));
            }

            results.append(card);
        }

        if (data.files_note) {
            results.append(el("p", "muted", data.files_note));
        }

        for (const file of data.files || []) {
            const card = el("article", "dg-card");
            card.append(
                el("h3", "", file.path),
                el("p", "muted",
                    `${file.status} | +${file.additions} / -${file.deletions}`)
            );

            if (file.previous_path) {
                card.append(el("p", "muted",
                    `Previous path: ${file.previous_path}`));
            }

            if (file.patch_available) {
                const diff = el("pre", "dg-diff");

                for (const line of file.patch.split("\\n")) {
                    const row = el("span", "dg-diff-line", line || " ");

                    if (line.startsWith("+")) row.classList.add("dg-added");
                    if (line.startsWith("-")) row.classList.add("dg-removed");
                    if (line.startsWith("@@")) row.classList.add("dg-hunk");

                    diff.append(row);
                }

                card.append(diff);
            } else {
                card.append(el("p", "muted",
                    "GitHub did not supply a textual patch."));
            }

            if (file.patch_truncated) {
                card.append(el("p", "muted",
                    "Patch truncated to the local display limit."));
            }

            results.append(card);
        }

        for (const commit of data.commits || []) {
            const card = el("article", "dg-card");
            card.append(
                el("strong", "", commit.sha.slice(0, 12)),
                el("p", "", commit.message)
            );
            results.append(card);
        }

        const actions = el("div", "dg-tabs");

        if (resource === "pull_files" || resource === "compare") {
            const previous = button("Previous", () =>
                request(resource, page - 1, extra));
            const next = button("Next page", () =>
                request(resource, page + 1, extra));

            previous.disabled = page <= 1;
            next.disabled = !data.quota?.has_next || page >= 100;

            actions.append(previous, next);
        }

        actions.append(button("Export inspection JSON", () => {
            const blob = new Blob(
                [JSON.stringify(data, null, 2)],
                {type: "application/json"}
            );

            const objectURL = URL.createObjectURL(blob);
            const link = document.createElement("a");

            link.href = objectURL;
            link.download = `devmind-github-${resource}.json`;
            link.click();

            setTimeout(() => URL.revokeObjectURL(objectURL), 1000);
        }));

        results.append(actions);
    }

    const comparePanel = panel(
        "Commit comparison",
        "Select two full commit SHAs from the Commits tab or enter them manually."
    );

    const base = el("input", "dg-input");
    base.placeholder = "Base commit SHA";
    base.maxLength = 40;
    base.setAttribute("aria-label", "Base commit SHA");

    const head = el("input", "dg-input");
    head.placeholder = "Head commit SHA";
    head.maxLength = 40;
    head.setAttribute("aria-label", "Head commit SHA");

    const compare = button("Compare commits", () => {
        if (![base.value.trim(), head.value.trim()].every(
            value => /^[a-f0-9]{40}$/i.test(value)
        )) {
            status.textContent = "Enter two complete 40-character commit SHAs.";
            return;
        }

        request("compare", 1, {
            base: base.value.trim(),
            head: head.value.trim()
        });
    });

    controls.push(compare);
    comparePanel.append(base, head, compare);

    const verify = button("Verify GitHub account", () => request("account"));

    const disconnect = button("Clear credentials", () => {
        token.value = "";
        accountStatus.textContent = "Anonymous access";
        results.replaceChildren();
        status.textContent = "Credentials cleared.";
    });

    token.addEventListener("input", () => {
        accountStatus.textContent = "Credential not verified";
        results.replaceChildren();
    });

    url.addEventListener("input", () => results.replaceChildren());

    const tokenLink = el("a", "muted", "Create a GitHub access token");
    tokenLink.href = "https://github.com/settings/personal-access-tokens";
    tokenLink.target = "_blank";
    tokenLink.rel = "noopener noreferrer";

    controls.push(verify, disconnect);

    const accessActions = el("div", "dg-tabs");
    accessActions.append(verify, disconnect, tokenLink);

    credentials.append(
        token, accessActions, accountStatus,
        el("small", "muted",
            "Credentials are not saved. Leaving this page clears the token.")
    );

    for (const [resource, label] of [
        ["repository", "Overview"],
        ["branches", "Branches"],
        ["commits", "Commits"],
        ["pulls", "Pull requests"],
        ["issues", "Issues"]
    ]) {
        const action = button(label, () => request(resource));
        controls.push(action);
        tabs.append(action);
    }

    repoPanel.append(url, tabs, status, results);
    shell.append(credentials, comparePanel, repoPanel);
}

document.addEventListener("devmind:workspace-changed", () => {
    if (!mountedRoot || !mountedRoot.isConnected) return;

    const workspace = document.getElementById(
        "dm-workspace-select"
    )?.value;

    if (!active || active.workspace !== workspace) {
        mountGitHubExplorer(mountedRoot);
    }
});
