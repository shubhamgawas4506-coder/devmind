import {mountMonitoring, unmountMonitoring} from "./modules/monitoring.js";
import {mountGitHubExplorer, unmountGitHubExplorer} from "./modules/github-explorer.js";
import {mountEngineeringSuite, unmountEngineeringSuite} from "./modules/engineering-suite.js";
import {mountAIStudio, unmountAIStudio} from "./modules/ai-studio.js";
import {mountAssistant, unmountAssistant} from "./modules/assistant.js";
import {mountReview, unmountReview} from "./modules/review.js";
import {repositoryAPI} from "./core/repository-api.js";
import {mountIntelligence, unmountIntelligence} from "./modules/intelligence.js";
import {mountArchitecture, unmountArchitecture} from "./modules/architecture.js";
import {mountKnowledgeTools, unmountKnowledgeTools} from "./modules/knowledge-tools.js";
import {mountRepositories, unmountRepositories} from "./modules/repositories.js";
import { icon, hydrateIcons } from "./core/icons.js";
import { api } from "./core/api.js";
import {
    getPreferences,
    updatePreferences,
    toggleTheme
} from "./core/preferences.js";
import { groups, pages, modules } from "./modules/pages.js";

const content = document.getElementById("page-content");
const navigation = document.getElementById("navigation");
const sidebar = document.getElementById("sidebar");
const backdrop = document.getElementById("mobile-backdrop");
const menuButton = document.getElementById("mobile-menu");
const dialog = document.getElementById("command-dialog");
const commandInput = document.getElementById("command-input");
const commandResults = document.getElementById("command-results");

let activePage = "overview";
let overviewWorkspace = null;
let overviewGeneration = 0;

async function refreshOverviewMetrics() {
    const version = ++overviewGeneration;
    const workspaceId = overviewWorkspace?.id;

    const count = document.getElementById("overview-repositories");
    const files = document.getElementById("overview-files");
    const lines = document.getElementById("overview-lines");

    if (!count || !files || !lines) return;

    const targets = [count, files, lines];
    targets.forEach(node => node.textContent = "\u2014");

    if (!workspaceId || activePage !== "overview") return;

    try {
        const repositories = await repositoryAPI.list(workspaceId);

        if (version !== overviewGeneration ||
            activePage !== "overview" ||
            overviewWorkspace?.id !== workspaceId ||
            !count.isConnected) return;

        const values = [
            repositories.length,
            repositories.reduce(
                (sum, item) => sum + item.file_count, 0
            ),
            repositories.reduce(
                (sum, item) => sum + item.total_lines, 0
            )
        ];

        targets.forEach((node, index) => {
            node.textContent = values[index].toLocaleString();
        });
    } catch {
        if (version !== overviewGeneration ||
            activePage !== "overview" ||
            !count.isConnected) return;

        targets.forEach(node => {
            node.textContent = "Unavailable";
        });
    }
}

document.addEventListener("devmind:workspace-changed", event => {
    overviewWorkspace = event.detail.workspace;
    refreshOverviewMetrics();
});

document.addEventListener("devmind:repositories-changed", event => {
    if (overviewWorkspace?.id === event.detail.workspaceId) {
        refreshOverviewMetrics();
    }
});
let refreshing = false;
let toastTimer;
let lastCommandTrigger = null;

const state = {
    health: null,
    providers: null,
    healthError: false,
    providerError: false,
    checkedAt: null
};

const statusNames = {
    not_verified: "Not verified",
    not_configured: "Not configured",
    disabled: "Disabled",
    planned: "Planned"
};

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}

function showToast(message) {
    const toast = document.getElementById("toast");

    clearTimeout(toastTimer);
    toast.textContent = message;
    toast.hidden = false;

    toastTimer = setTimeout(() => {
        toast.hidden = true;
    }, 3000);
}

function renderNavigation() {
    navigation.innerHTML = groups.map(group => `
        <div class="nav-group-label">${group.name}</div>
        ${group.items.map(([id, name, symbol]) => `
            <a href="#${id}"
               class="nav-item ${activePage === id ? "active" : ""}"
               ${activePage === id ? 'aria-current="page"' : ""}>
                ${icon(symbol)}
                <span>${name}</span>
            </a>
        `).join("")}
    `).join("");
}

function heading(title, description, actions = "") {
    return `
        <div class="page-heading">
            <div>
                <div class="eyebrow">DevMind Workspace</div>
                <h1>${title}</h1>
                <p>${description}</p>
            </div>
            <div class="heading-actions">${actions}</div>
        </div>
    `;
}

function metric(label, value, symbol, note, id = "") {
    return `
        <article class="metric-card">
            <div class="metric-label">
                <span>${label}</span>${icon(symbol)}
            </div>
            <strong class="metric-value" ${id ? `id="${id}"` : ""}>
                ${value}
            </strong>
            <div class="metric-note">${note}</div>
        </article>
    `;
}

function providerPanel() {
    return `
        <section class="panel">
            <div class="panel-header">
                <h2>AI infrastructure</h2>
                <span class="tag">Configuration</span>
            </div>
            <div class="provider-list" id="provider-list">
                <p class="muted" style="padding:18px 0">
                    Checking provider configuration...
                </p>
            </div>
        </section>
    `;
}

function systemPanel() {
    return `
        <section class="panel">
            <div class="panel-header">
                <h2>System status</h2>
                <span class="status-dot" id="system-dot"></span>
            </div>
            <div id="system-information"></div>
        </section>
    `;
}

function renderOverview() {
    return `
        ${heading(
            "Engineering overview",
            "Your unified software intelligence workspace.",
            `<button class="button button-small" data-action="refresh">
                ${icon("refresh")} Refresh status
             </button>`
        )}

        <div class="metric-grid">
            ${metric("Repositories", "&mdash;", "folder", "Imported snapshots", "overview-repositories")}
            ${metric("Source files", "&mdash;", "code", "Imported source files", "overview-files")}
            ${metric("Source lines", "&mdash;", "layers", "Total imported lines", "overview-lines")}
            ${metric("Configured AI", "&mdash;", "cpu",
                "Configuration, not connectivity", "configured-count")}
        </div>

        <div class="dashboard-grid">
            <div class="dashboard-stack">
                <section class="panel">
                    <div class="panel-header">
                        <h2>Repositories</h2>
                        <span class="tag">Available</span>
                    </div>
                    <div class="empty-state">
                        <div class="empty-icon">${icon("folder")}</div>
                        <h2>Your engineering projects</h2>
                        <p>Import repositories and explore their source code, files and language statistics.</p>
                        <a href="#repositories" class="button button-small">
                            Explore repositories ${icon("arrow")}
                        </a>
                    </div>
                </section>

                <section class="panel">
                    <div class="panel-header"><h2>Engineering tools</h2></div>
                    <div class="quick-links">
                        ${[
                            ["review", "Code Review", "code"],
                            ["debugger", "Debugger", "bug"],
                            ["assistant", "AI Assistant", "chat"],
                            ["documentation", "Documentation", "book"]
                        ].map(([id, name, symbol]) => `
                            <a class="quick-link" href="#${id}">
                                ${icon(symbol)} ${name}
                            </a>
                        `).join("")}
                    </div>
                </section>
            </div>

            <div class="dashboard-stack">
                ${providerPanel()}
                ${systemPanel()}
            </div>
        </div>
    `;
}

function renderModule(id) {
    const module = modules[id];
    const [, title, symbol] = pages.find(page => page[0] === id);

    return `
        ${heading(title, module.description)}

        <div class="module-banner">
            Development preview. This module's backend functionality
            is scheduled for Phase ${module.phase}.
            No analysis or results have been generated.
        </div>

        <div class="module-layout">
            <section class="panel">
                <div class="panel-header">
                    <h2>${title} workspace</h2>
                    <span class="tag">Planned</span>
                </div>
                <div class="empty-state">
                    <div class="empty-icon">${icon(symbol)}</div>
                    <h2>${title}</h2>
                    <p>${module.description} This workspace will become
                       functional when its backend integration is complete.</p>
                    <a href="#overview" class="button button-small">
                        Return to overview
                    </a>
                </div>
            </section>

            <section class="panel">
                <div class="panel-header"><h2>Planned capabilities</h2></div>
                <div class="capability-list">
                    ${module.features.map(feature => `
                        <div class="capability-item">
                            ${icon("layers")} <span>${feature}</span>
                        </div>
                    `).join("")}
                </div>
            </section>
        </div>
    `;
}

function renderSettings() {
    const preferences = getPreferences();

    return `
        ${heading("Settings", "Manage your local workspace preferences.")}

        <section class="panel settings-section">
            <div class="panel-header"><h2>Appearance</h2></div>

            <div class="setting-row">
                <div>
                    <h3>Color theme</h3>
                    <p>Choose Obsidian dark or light mode.</p>
                </div>
                <select id="theme-setting" aria-label="Color theme">
                    <option value="dark" ${preferences.theme === "dark" ? "selected" : ""}>
                        Obsidian dark
                    </option>
                    <option value="light" ${preferences.theme === "light" ? "selected" : ""}>
                        Light
                    </option>
                </select>
            </div>

            <div class="setting-row">
                <div>
                    <h3>Interface animations</h3>
                    <p>Balanced transitions or reduced motion.</p>
                </div>
                <select id="motion-setting" aria-label="Interface animations">
                    <option value="on" ${preferences.motion === "on" ? "selected" : ""}>
                        Balanced
                    </option>
                    <option value="off" ${preferences.motion === "off" ? "selected" : ""}>
                        Disabled
                    </option>
                </select>
            </div>
        </section>

        <div class="dashboard-grid">
            <div class="dashboard-stack">
                ${providerPanel()}
                <section class="panel">
                    <div class="panel-header"><h2>About DevMind</h2></div>
                    <div class="info-row">
                        <span>Application</span><span>DevMind</span>
                    </div>
                    <div class="info-row">
                        <span>Version</span><span>1.0.0</span>
                    </div>
                    <div class="info-row">
                        <span>Developer</span><span>Shubham Gawas</span>
                    </div>
                    <div class="info-row">
                        <span>Frontend</span><span>Vanilla JavaScript</span>
                    </div>
                    <div class="info-row">
                        <span>Backend</span><span>FastAPI</span>
                    </div>
                </section>
            </div>

            <div class="dashboard-stack">
                ${systemPanel()}
                <section class="panel">
                    <div class="panel-header"><h2>Developer resources</h2></div>
                    <div class="quick-links">
                        <a class="quick-link" href="/docs">
                            ${icon("book")} API Docs
                        </a>
                        <a class="quick-link" href="/health">
                            ${icon("activity")} Health API
                        </a>
                    </div>
                </section>
            </div>
        </div>
    `;
}

function renderPage() {
    const requested = location.hash.slice(1) || "overview";

    activePage = pages.some(page => page[0] === requested)
        ? requested
        : "overview";

    const title = pages.find(page => page[0] === activePage)[1];

    document.getElementById("breadcrumb-page").textContent = title;
    document.title = `${title} | DevMind`;

    renderNavigation();
    unmountRepositories();
    unmountIntelligence();
    unmountArchitecture();
    unmountKnowledgeTools();
    unmountEngineeringSuite();
    unmountGitHubExplorer();
    unmountMonitoring();
    unmountAIStudio();
    unmountAssistant();
    unmountReview();

    if (activePage === "overview") {
        content.innerHTML = renderOverview();
        refreshOverviewMetrics();
    } else if (activePage === "assistant") {
        mountAssistant(content);
    } else if (activePage === "ai-studio") {
        mountAIStudio(content);
    } else if (activePage === "review") {
        mountReview(content);
    } else if (activePage === "documentation" || activePage === "memory") {
        mountKnowledgeTools(content, activePage);
    } else if (["debugger", "security", "patches"].includes(activePage)) {
        mountEngineeringSuite(content, activePage);
    } else if (activePage === "architecture") {
        mountArchitecture(content);
    } else if (activePage === "intelligence") {
        mountIntelligence(content);
    } else if (activePage === "repositories") {
        mountRepositories(content);
    } else if (activePage === "monitoring") {
        mountMonitoring(content);
    } else if (activePage === "github") {
        mountGitHubExplorer(content);
    } else if (activePage === "settings") {
        content.innerHTML = renderSettings();
    } else {
        content.innerHTML = renderModule(activePage);
    }

    content.classList.remove("page-enter");
    requestAnimationFrame(() => content.classList.add("page-enter"));

    renderSystemData();
    closeSidebar();
    window.scrollTo(0, 0);
}


function providerBrand(name) {
    const key = String(name || "").toLowerCase();

    const brands = {
        gemini: "gemini.svg",
        mistral: "mistral.svg",
        ollama: "ollama.svg"
    };

    const match = Object.keys(brands).find(
        brand => key.includes(brand)
    );

    if (!match) {
        return escapeHTML(String(name || "?").charAt(0));
    }

    return `<img src="/assets/icons/${brands[match]}"
                 alt=""
                 class="${match === "ollama" ? "ollama-brand" : ""}"
                 loading="lazy">`;
}

function renderSystemData() {
    const healthy = state.health?.status === "healthy";
    const healthClass = healthy
        ? "online"
        : state.healthError ? "offline" : "";

    document.getElementById("sidebar-status").className =
        `status-dot ${healthClass}`;

    document.getElementById("sidebar-status-text").textContent =
        healthy ? "Backend online"
            : state.healthError ? "Backend unavailable"
            : "Checking backend";

    const systemDot = document.getElementById("system-dot");

    if (systemDot) {
        systemDot.className = `status-dot ${healthClass}`;
    }

    const systemInformation = document.getElementById("system-information");

    if (systemInformation) {
        const rows = [
            ["Backend", healthy ? "Online"
                : state.healthError ? "Unavailable" : "Checking"],
            ["Version", state.health?.version || "Unavailable"],
            ["Environment", state.health?.environment || "Unavailable"],
            ["Database", "PostgreSQL configured"],
            ["Last checked", state.checkedAt
                ? state.checkedAt.toLocaleTimeString()
                : "Pending"]
        ];

        systemInformation.innerHTML = rows.map(([label, value]) => `
            <div class="info-row">
                <span>${escapeHTML(label)}</span>
                <span>${escapeHTML(value)}</span>
            </div>
        `).join("");
    }

    const providerList = document.getElementById("provider-list");
    const configuredCount = document.getElementById("configured-count");

    if (configuredCount) {
        configuredCount.textContent = state.providers
            ? state.providers.providers.filter(
                provider => provider.configured && provider.enabled
            ).length
            : "\u2014";
    }

    if (!providerList) return;

    if (state.providerError) {
        providerList.innerHTML = `
            <div class="empty-state">
                <p>Provider configuration is unavailable.</p>
                <button class="button button-small" data-action="refresh">
                    Retry
                </button>
            </div>
        `;
        return;
    }

    if (!state.providers) return;

    providerList.innerHTML = state.providers.providers.map(provider => `
        <div class="provider-row">
            <div class="provider-identity">
                <div class="provider-avatar">
                    ${providerBrand(provider.name)}
                </div>
                <div>
                    <strong>${escapeHTML(provider.name)}</strong>
                    <small>${escapeHTML(provider.model || provider.type)}</small>
                </div>
            </div>
            <span class="status-label">
                <span class="status-dot"></span>
                ${escapeHTML(statusNames[provider.status] || provider.status)}
            </span>
        </div>
    `).join("");
}

async function refreshSystem(showNotification = false) {
    if (refreshing) return;

    refreshing = true;

    try {
        const [health, providers] = await Promise.allSettled([
            api.health(),
            api.providers()
        ]);

        state.health = health.status === "fulfilled" ? health.value : null;
        state.providers = providers.status === "fulfilled"
            ? providers.value : null;

        state.healthError = health.status === "rejected";
        state.providerError = providers.status === "rejected";
        state.checkedAt = new Date();

        renderSystemData();

        if (showNotification) {
            showToast(
                state.healthError || state.providerError
                    ? "Some system checks failed."
                    : "System status refreshed."
            );
        }
    } finally {
        refreshing = false;
    }
}

function closeSidebar() {
    sidebar.classList.remove("open");
    backdrop.hidden = true;
    menuButton.setAttribute("aria-expanded", "false");
}

function openSidebar() {
    sidebar.classList.add("open");
    backdrop.hidden = false;
    menuButton.setAttribute("aria-expanded", "true");
    sidebar.querySelector("a")?.focus();
}

function renderCommands(query = "") {
    const search = query.trim().toLowerCase();

    const matches = pages.filter(page =>
        page[1].toLowerCase().includes(search)
    );

    commandResults.innerHTML = matches.length
        ? matches.map(([id, title, symbol]) => `
            <button class="command-result" data-page="${id}">
                ${icon(symbol)} ${title}
            </button>
        `).join("")
        : '<p class="muted" style="padding:16px">No matching modules.</p>';
}

function openCommandPalette() {
    if (dialog.open) return;

    lastCommandTrigger = document.activeElement;
    commandInput.value = "";
    renderCommands();
    dialog.showModal();
    commandInput.focus();
}

document.getElementById("command-trigger")
    .addEventListener("click", openCommandPalette);

document.getElementById("command-close")
    .addEventListener("click", () => dialog.close());

dialog.addEventListener("close", () => {
    lastCommandTrigger?.focus();
});

commandInput.addEventListener("input", () => {
    renderCommands(commandInput.value);
});

commandInput.addEventListener("keydown", event => {
    if (event.key === "ArrowDown") {
        event.preventDefault();
        commandResults.querySelector("button")?.focus();
    }

    if (event.key === "Enter") {
        event.preventDefault();
        commandResults.querySelector("button")?.click();
    }
});

commandResults.addEventListener("keydown", event => {
    if (event.key === "ArrowDown") {
        event.preventDefault();
        event.target.nextElementSibling?.focus();
    }

    if (event.key === "ArrowUp") {
        event.preventDefault();

        if (event.target.previousElementSibling) {
            event.target.previousElementSibling.focus();
        } else {
            commandInput.focus();
        }
    }
});

commandResults.addEventListener("click", event => {
    const button = event.target.closest("[data-page]");

    if (!button) return;

    dialog.close();
    location.hash = button.dataset.page;
});

document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey)
        && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openCommandPalette();
    }

    if (event.key === "Escape") {
        closeSidebar();
    }
});

menuButton.addEventListener("click", () => {
    if (sidebar.classList.contains("open")) {
        closeSidebar();
    } else {
        openSidebar();
    }
});

backdrop.addEventListener("click", () => {
    closeSidebar();
    menuButton.focus();
});

navigation.addEventListener("click", event => {
    if (event.target.closest("a")) {
        closeSidebar();
    }
});

document.getElementById("theme-toggle")
    .addEventListener("click", () => {
        const preferences = toggleTheme();

        const themeSetting = document.getElementById("theme-setting");

        if (themeSetting) {
            themeSetting.value = preferences.theme;
        }

        showToast("Theme updated.");
    });

content.addEventListener("click", event => {
    if (event.target.closest('[data-action="refresh"]')) {
        refreshSystem(true);
        refreshOverviewMetrics();
    }
});

content.addEventListener("change", event => {
    if (event.target.id === "theme-setting") {
        updatePreferences({ theme: event.target.value });
        showToast("Theme updated.");
    }

    if (event.target.id === "motion-setting") {
        updatePreferences({ motion: event.target.value });
        showToast("Motion preference updated.");
    }
});

window.addEventListener("hashchange", () => {
    renderPage();
    content.focus({ preventScroll: true });
});

hydrateIcons();
renderPage();
refreshSystem();

setInterval(() => {
    if (!document.hidden) {
        refreshSystem();
    }
}, 30000);
