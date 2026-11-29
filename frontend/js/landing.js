import {accountAPI} from "./core/account-api.js";
import { hydrateIcons } from "./core/icons.js";
import { toggleTheme } from "./core/preferences.js";
import { api } from "./core/api.js";

hydrateIcons();

document.getElementById("theme-toggle")
    .addEventListener("click", toggleTheme);

async function checkHealth() {
    const indicator = document.getElementById("indicator");
    const status = document.getElementById("system-status");

    try {
        const data = await api.health();

        if (data.status !== "healthy") {
            throw new Error("Unhealthy");
        }

        indicator.className = "status-dot online";
        status.textContent = `Backend online | v${data.version}`;
    } catch {
        indicator.className = "status-dot offline";
        status.textContent = "Backend connection unavailable";
    }
}

checkHealth();


// Homepage session-aware navigation.
let sessionGeneration = 0;

async function refreshLandingSession() {
    const version = ++sessionGeneration;
    let authenticated = false;

    try {
        const user = await accountAPI.me();
        authenticated = Boolean(user && user.id);
    } catch {
        // Keep public authentication links available.
    }

    if (version !== sessionGeneration) return;

    document.querySelectorAll("[data-guest-action]")
        .forEach(link => {
            link.hidden = authenticated;
        });

    document.querySelectorAll("[data-entry-action]")
        .forEach(link => {
            const label = link.querySelector("[data-entry-label]");

            if (!label) return;

            if (!label.dataset.guestLabel) {
                label.dataset.guestLabel = label.textContent;
            }

            link.href = authenticated
                ? "/workspace"
                : "/auth?mode=register";

            label.textContent = authenticated
                ? "Open workspace"
                : label.dataset.guestLabel;
        });
}

refreshLandingSession();

window.addEventListener("pageshow", event => {
    if (event.persisted) refreshLandingSession();
});
