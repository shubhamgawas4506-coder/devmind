import {accountAPI} from "./core/account-api.js";

const $ = id => document.getElementById(id);

let user = null;
let workspaces = [];
let active = null;
let busy = false;

const dialog = $("dm-account-dialog");
const select = $("dm-workspace-select");

function report(message = "") {
    $("dm-workspace-error").textContent = message;
    $("dm-workspace-error").hidden = !message;
}

function selectedWorkspace() {
    return workspaces.find(item => item.id === active) || null;
}

function manager(workspace) {
    return workspace &&
        ["owner", "admin"].includes(workspace.role);
}

function selectionKey() {
    return `devmind-workspace-${user.id}`;
}

function persistSelection() {
    try {
        if (active) {
            localStorage.setItem(selectionKey(), active);
        } else {
            localStorage.removeItem(selectionKey());
        }
    } catch {}
}

function renderSelection() {
    select.replaceChildren();

    if (!workspaces.length) {
        select.add(new Option("No workspaces yet", ""));
        select.disabled = true;
    } else {
        select.disabled = false;

        for (const workspace of workspaces) {
            select.add(new Option(workspace.name, workspace.id));
        }

        select.value = active || "";
    }

    const workspace = selectedWorkspace();

    $("dm-workspace-role").textContent = workspace
        ? workspace.role : "Create your first workspace";

    $("dm-current-workspace").textContent = workspace
        ? workspace.name : "No workspace selected";

    $("dm-edit-section").hidden = !manager(workspace);
    $("dm-team-section").hidden = !manager(workspace);
    $("dm-delete-workspace").hidden =
        !workspace || workspace.role !== "owner";

    $("dm-edit-name").value = workspace?.name || "";
    $("dm-edit-description").value = workspace?.description || "";

    const roles = workspace?.role === "owner"
        ? ["member", "viewer", "admin"]
        : ["member", "viewer"];

    $("dm-add-role").replaceChildren(
        ...roles.map(role => new Option(role, role))
    );

    persistSelection();

    document.dispatchEvent(new CustomEvent("devmind:workspace-changed", {
        detail: {workspace}
    }));
}

async function refreshWorkspaces(preferred = active) {
    workspaces = await accountAPI.workspaces();

    active = workspaces.some(item => item.id === preferred)
        ? preferred : workspaces[0]?.id || null;

    renderSelection();
}

function makeButton(label, action, danger = false) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = danger ? "dm-danger" : "dm-secondary";
    button.textContent = label;
    button.addEventListener("click", action);
    return button;
}

async function renderMembers() {
    const container = $("dm-members");
    container.replaceChildren();

    const workspace = selectedWorkspace();

    if (!manager(workspace)) return;

    const members = await accountAPI.members(workspace.id);

    if (active !== workspace.id) return;

    for (const member of members) {
        const row = document.createElement("div");
        row.className = "dm-member";

        const info = document.createElement("div");
        info.className = "dm-member-info";

        const name = document.createElement("strong");
        name.textContent = member.display_name;

        const email = document.createElement("small");
        email.textContent = member.email;

        info.append(name, email);
        row.append(info);

        const canManage =
            member.role !== "owner" &&
            (workspace.role === "owner" ||
             member.role !== "admin");

        if (canManage) {
            const role = document.createElement("select");
            role.className = "dm-member-role";
            role.setAttribute(
                "aria-label", `Role for ${member.display_name}`
            );

            const choices = workspace.role === "owner"
                ? ["admin", "member", "viewer"]
                : ["member", "viewer"];

            role.replaceChildren(
                ...choices.map(value => new Option(value, value))
            );

            role.value = member.role;

            row.append(role);

            row.append(makeButton("Save", () => run(async () => {
                await accountAPI.updateMember(
                    workspace.id, member.user_id,
                    {role: role.value}
                );
                await refreshWorkspaces();
                await renderMembers();
            })));

            row.append(makeButton("Remove", () => {
                if (!confirm(`Remove ${member.display_name} from this workspace?`)) {
                    return;
                }

                run(async () => {
                    await accountAPI.removeMember(
                        workspace.id, member.user_id
                    );
                    await refreshWorkspaces();
                    await renderMembers();
                });
            }, true));
        } else {
            const badge = document.createElement("span");
            badge.textContent = member.role;
            row.append(badge);
        }

        container.append(row);
    }
}

async function run(action) {
    if (busy) return;

    busy = true;
    report();

    const controls = [...dialog.querySelectorAll(
        "button, input, select, textarea"
    )].filter(element => element.id !== "dm-dialog-close");

    const states = controls.map(element => element.disabled);

    controls.forEach(element => element.disabled = true);
    select.disabled = true;

    try {
        await action();
    } catch (error) {
        report(error.message);
    } finally {
        controls.forEach((element, index) => {
            element.disabled = states[index];
        });

        select.disabled = !workspaces.length;
        busy = false;
    }
}

async function openManager() {
    if (!user) return;

    if (!dialog.open) dialog.showModal();

    await run(async () => {
        await refreshWorkspaces();
        await renderMembers();
    });
}

$("dm-manage-workspaces").addEventListener("click", openManager);
$("dm-account-button").addEventListener("click", openManager);

$("dm-dialog-close").addEventListener("click", () => dialog.close());

select.addEventListener("change", () => {
    active = select.value;
    renderSelection();
});

$("dm-create-name").addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.isComposing) {
        event.preventDefault();

        if (!busy) {
            $("dm-create-form").requestSubmit();
        }
    }
});

$("dm-create-form").addEventListener("submit", event => {
    event.preventDefault();

    run(async () => {
        const workspace = await accountAPI.createWorkspace({
            name: $("dm-create-name").value.trim(),
            description: $("dm-create-description").value.trim()
        });

        event.target.reset();
        await refreshWorkspaces(workspace.id);
        dialog.close();
    });
});

$("dm-edit-form").addEventListener("submit", event => {
    event.preventDefault();

    run(async () => {
        const workspace = selectedWorkspace();
        if (!manager(workspace)) return;

        await accountAPI.updateWorkspace(workspace.id, {
            name: $("dm-edit-name").value.trim(),
            description: $("dm-edit-description").value.trim()
        });

        await refreshWorkspaces();
        await renderMembers();
    });
});

$("dm-delete-workspace").addEventListener("click", () => {
    const workspace = selectedWorkspace();

    if (!workspace || workspace.role !== "owner") return;

    if (!confirm(`Permanently delete "${workspace.name}"?`)) return;

    run(async () => {
        await accountAPI.deleteWorkspace(workspace.id);
        await refreshWorkspaces();
        await renderMembers();
    });
});

$("dm-add-member-form").addEventListener("submit", event => {
    event.preventDefault();

    run(async () => {
        const workspace = selectedWorkspace();
        if (!manager(workspace)) return;

        await accountAPI.addMember(workspace.id, {
            email: $("dm-member-email").value.trim(),
            role: $("dm-add-role").value
        });

        event.target.reset();
        await renderMembers();
    });
});

$("dm-logout").addEventListener("click", () => {
    run(async () => {
        await accountAPI.logout();

        try {
            localStorage.removeItem(selectionKey());
        } catch {}

        location.replace("/auth");
    });
});

async function initialize() {
    try {
        user = await accountAPI.me();

        $("dm-account-name").textContent = user.display_name;
        $("dm-account-email").textContent = user.email;
        $("dm-account-button").textContent = user.display_name;

        let previous = null;

        try {
            previous = localStorage.getItem(selectionKey());
        } catch {}

        await refreshWorkspaces(previous);

        document.documentElement.dataset.dmAuth = "ready";
        $("dm-session-gate").hidden = true;

        if (!workspaces.length) {
            await openManager();
            $("dm-create-name").focus();
        }
    } catch (error) {
        if (error.status === 401) {
            location.replace("/auth");
            return;
        }

        $("dm-session-message").textContent = error.message;
        $("dm-session-retry").hidden = false;
    }
}

$("dm-session-retry").addEventListener("click", () => {
    location.reload();
});

window.addEventListener("pageshow", event => {
    if (event.persisted) location.reload();
});

initialize();
