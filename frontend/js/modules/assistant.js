import {assistantAPI} from "../core/assistant-api.js";
import {repositoryAPI} from "../core/repository-api.js";

let current = null;
let workspaceId = null;

document.addEventListener("devmind:workspace-changed", event => {
    workspaceId = event.detail?.workspace?.id || null;

    if (current) {
        const container = current.container;
        unmountAssistant();
        mountAssistant(container);
    }
});

function node(tag, className, text) {
    const element = document.createElement(tag);

    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;

    return element;
}

function button(text, handler, className = "dma-button") {
    const element = node("button", className, text);
    element.type = "button";
    element.addEventListener("click", handler);
    return element;
}

function alive(state) {
    return current === state && state.container.isConnected;
}

function status(state, message) {
    if (alive(state)) state.status.textContent = message;
}

function busy(state, value) {
    state.busy = value;

    state.send.disabled = value || !state.workspace;
    state.newChat.disabled = value;
    state.repository.disabled = value || Boolean(state.chat);
    state.input.disabled = value;
    state.cloud.disabled = value;
    state.stop.hidden = !value || !state.controller;

    state.history.querySelectorAll("button").forEach(item => {
        item.disabled = value;
    });
}

function appendInline(parent, text) {
    const pattern = /(\*\*[^*\n]+\*\*|`[^`\n]+`)/g;
    let position = 0;

    for (const match of text.matchAll(pattern)) {
        parent.append(document.createTextNode(
            text.slice(position, match.index)
        ));

        const value = match[0];

        parent.append(
            value.startsWith("**")
                ? node("strong", "", value.slice(2, -2))
                : node("code", "", value.slice(1, -1))
        );

        position = match.index + value.length;
    }

    parent.append(document.createTextNode(text.slice(position)));
}


function tableCells(line) {
    const value = line.trim()
        .replace(/^\|/, "")
        .replace(/\|$/, "");

    return value.split(/(?<!\\)\|/)
        .map(cell => cell.trim().replace(/\\\|/g, "|"));
}

function tableSeparator(line) {
    return line.includes("|") &&
        tableCells(line).every(
            cell => /^:?-{3,}:?$/.test(cell)
        );
}

function appendTable(parent, headers, rows) {
    const wrapper = node("div", "dma-table-wrap");
    const table = node("table");
    const head = node("thead");
    const body = node("tbody");
    const header = node("tr");

    headers.forEach(value => {
        const cell = node("th");
        cell.scope = "col";
        appendInline(cell, value);
        header.append(cell);
    });

    head.append(header);

    rows.forEach(values => {
        const row = node("tr");

        headers.forEach((_, index) => {
            const cell = node("td");
            appendInline(cell, values[index] || "");
            row.append(cell);
        });

        body.append(row);
    });

    table.append(head, body);
    wrapper.append(table);
    parent.append(wrapper);
}

function renderMarkdown(parent, text) {
    const lines = String(text).split(/\r?\n/);
    let index = 0;

    while (index < lines.length) {
        const line = lines[index++];

        if (line.startsWith("```")) {
            const language = line.slice(3).trim().slice(0, 30);
            const code = [];

            while (
                index < lines.length &&
                !lines[index].startsWith("```")
            ) {
                code.push(lines[index++]);
            }

            if (index < lines.length) index++;

            const block = node("div", "dma-code");
            const bar = node("div", "dma-codebar");
            const value = code.join("\n");

            bar.append(node("span", "", language || "Code"));

            const copy = button("Copy", async () => {
                try {
                    await navigator.clipboard.writeText(value);
                    copy.textContent = "Copied";
                } catch {
                    copy.textContent = "Copy unavailable";
                }
            });

            bar.append(copy);

            const pre = node("pre");
            pre.append(node("code", "", value));
            block.append(bar, pre);
            parent.append(block);

        } else if (
            line.includes("|") &&
            index < lines.length &&
            tableSeparator(lines[index]) &&
            tableCells(line).length === tableCells(lines[index]).length
        ) {
            const headers = tableCells(line);
            const rows = [];
            index++;

            while (
                index < lines.length &&
                lines[index].trim() &&
                lines[index].includes("|")
            ) {
                rows.push(tableCells(lines[index++]));
            }

            appendTable(parent, headers, rows);

        } else if (/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
            parent.append(node("hr"));

        } else if (/^\d+[.)]\s+/.test(line)) {
            const list = node("ol");
            list.start = Number.parseInt(line, 10);

            const add = value => {
                const item = node("li");
                appendInline(item, value.replace(/^\d+[.)]\s+/, ""));
                list.append(item);
            };

            add(line);

            while (
                index < lines.length &&
                /^\d+[.)]\s+/.test(lines[index])
            ) {
                add(lines[index++]);
            }

            parent.append(list);

        } else if (/^#{1,6}\s/.test(line)) {
            const heading = node("h3");
            appendInline(heading, line.replace(/^#{1,6}\s+/, ""));
            parent.append(heading);

        } else if (/^[-*]\s/.test(line)) {
            const list = node("ul");
            const first = node("li");

            appendInline(first, line.slice(2));
            list.append(first);

            while (
                index < lines.length &&
                /^[-*]\s/.test(lines[index])
            ) {
                const item = node("li");
                appendInline(item, lines[index++].slice(2));
                list.append(item);
            }

            parent.append(list);

        } else if (line.trim()) {
            const paragraph = node("p");
            appendInline(paragraph, line);
            parent.append(paragraph);
        }
    }
}

async function inspectSource(state, citation) {
    if (!state.chat?.repository_id) return;

    const repository = state.chat.repository_id;
    const chatId = state.chat.id;
    const version = ++state.sourceVersion;

    const valid = () =>
        alive(state) &&
        state.chat?.id === chatId &&
        state.sourceVersion === version;

    state.sourceTitle.textContent =
        `${citation.path}:${citation.start_line}-${citation.end_line}`;

    state.sourceBody.textContent = "Verifying source...";
    state.sourceDialog.showModal();

    try {
        let file = null;

        for (let offset = 0; offset < 1500; offset += 500) {
            const result = await repositoryAPI.files(
                state.workspace, repository, offset
            );

            if (!valid()) return;

            const files = Array.isArray(result)
                ? result : result.files || [];

            file = files.find(item => item.path === citation.path);

            if (file || files.length < 500) break;
        }

        if (!file) throw new Error("Source unavailable.");

        const result = await repositoryAPI.source(
            state.workspace, repository, file.id
        );

        if (!valid()) return;

        const source = result.content ?? result.file?.content;

        if (typeof source !== "string") {
            throw new Error("Source content unavailable.");
        }

        const digest = await crypto.subtle.digest(
            "SHA-256", new TextEncoder().encode(source)
        );

        const hash = Array.from(new Uint8Array(digest))
            .map(value => value.toString(16).padStart(2, "0"))
            .join("");

        if (!valid()) return;

        if (hash !== citation.source_fingerprint) {
            throw new Error(
                "Source changed since this answer was generated."
            );
        }

        const lines = source.split(/\r\n|\r|\n/);
        const start = Math.max(1, citation.start_line - 4);
        const end = Math.min(
            lines.length, citation.end_line + 4, start + 119
        );

        state.sourceBody.replaceChildren();

        for (let number = start; number <= end; number++) {
            const row = node(
                "div",
                number >= citation.start_line &&
                number <= citation.end_line
                    ? "dma-source-line selected"
                    : "dma-source-line"
            );

            row.append(
                node("span", "dma-line-number", String(number)),
                node("code", "", lines[number - 1])
            );

            state.sourceBody.append(row);
        }
    } catch (error) {
        if (valid()) {
            state.sourceBody.textContent =
                error.message || "Unable to inspect source.";
        }
    }
}

function renderMessage(state, message) {
    const assistant = message.role === "assistant";

    const article = node(
        "article",
        assistant ? "dma-message assistant" : "dma-message user"
    );

    const header = node("div", "dma-message-header");

    header.append(node(
        "strong", "", assistant ? "DevMind" : "You"
    ));

    if (assistant) {
        const generation = message.generation || {};

        header.append(node(
            "span", "dma-mode",
            generation.mode === "ai" ? "Groq AI" : "Local"
        ));
    }

    article.append(header);

    const body = node("div", "dma-message-body");

    if (assistant) renderMarkdown(body, message.content);
    else body.textContent = message.content;

    article.append(body);

    if (assistant) {
        const citations = message.citations || [];

        if (citations.length) {
            const sources = node("div", "dma-citations");
            sources.append(node("small", "", "SOURCE REFERENCES"));

            citations.forEach(citation => {
                sources.append(button(
                    `[${citation.id}] ${citation.path}:${citation.start_line}`,
                    () => inspectSource(state, citation),
                    "dma-citation"
                ));
            });

            article.append(sources);
        }

        const metadata = message.generation || {};
        const details = [];

        if (metadata.model) details.push(metadata.model);

        if (Number.isFinite(metadata.duration_ms)) {
            details.push(`${metadata.duration_ms} ms`);
        }

        if (Number.isFinite(metadata.output_tokens)) {
            details.push(`${metadata.output_tokens} output tokens`);
        }

        if (Number.isFinite(metadata.daily_remaining)) {
            details.push(`${metadata.daily_remaining} shared requests left`);
        }

        if (metadata.ai_status &&
            metadata.ai_status !== "completed") {
            details.push(
                metadata.ai_status.replaceAll("_", " ")
            );
        }

        if (details.length) {
            article.append(node(
                "div", "dma-metadata", details.join(" | ")
            ));
        }

        article.append(button("Copy response", async () => {
            try {
                await navigator.clipboard.writeText(message.content);
                status(state, "Response copied.");
            } catch {
                status(state, "Clipboard unavailable.");
            }
        }, "dma-copy"));
    }

    state.messages.append(article);
}

function renderConversation(state) {
    state.messages.replaceChildren();

    if (!state.chat || !state.chat.messages?.length) {
        state.welcome.hidden = false;
    } else {
        state.welcome.hidden = true;

        state.chat.messages.forEach(
            message => renderMessage(state, message)
        );
    }

    state.repository.disabled =
        Boolean(state.chat) || state.busy;

    const scope = state.container.querySelector(".dma-scope");

    if (scope) {
        scope.textContent = state.chat
            ? (state.chat.repository_id
                ? "Repository-grounded conversation"
                : "General conversation - no repository context")
            : (state.repository.value
                ? "Repository-grounded conversation"
                : "General conversation - no repository context");
    }

    state.title.textContent =
        state.chat?.title || "New conversation";

    state.messages.scrollTop = state.messages.scrollHeight;
}

async function loadHistory(state) {
    const response = await assistantAPI.list(state.workspace);

    if (!alive(state)) return;

    state.history.replaceChildren();

    for (const chat of response.conversations || []) {
        const item = node("div", "dma-history-item");

        if (chat.id === state.chat?.id) {
            item.classList.add("active");
        }

        const open = button(chat.title, async () => {
            if (state.busy) return;

            const version = ++state.version;
            busy(state, true);

            try {
                const result = await assistantAPI.detail(
                    state.workspace, chat.id
                );

                if (!alive(state) ||
                    version !== state.version) return;

                state.chat = result;
                state.repository.value =
                    result.repository_id || "";

                renderConversation(state);
                await loadHistory(state);
            } catch (error) {
                status(state, error.message);
            } finally {
                if (alive(state)) busy(state, false);
            }
        }, "dma-history-open");

        const rename = button("Rename", async () => {
            if (state.busy) return;

            const title = window.prompt(
                "Conversation title", chat.title
            )?.trim();

            if (!title || title.length > 120) return;

            busy(state, true);

            try {
                const updated = await assistantAPI.rename(
                    state.workspace, chat.id, title
                );

                if (!alive(state)) return;

                if (state.chat?.id === chat.id) {
                    state.chat.title = updated.title;
                    renderConversation(state);
                }

                await loadHistory(state);
            } catch (error) {
                status(state, error.message);
            } finally {
                if (alive(state)) busy(state, false);
            }
        }, "dma-history-action");

        const remove = button("Delete", async () => {
            if (state.busy ||
                !window.confirm("Delete this conversation permanently?")) {
                return;
            }

            busy(state, true);

            try {
                await assistantAPI.remove(
                    state.workspace, chat.id
                );

                if (!alive(state)) return;

                if (state.chat?.id === chat.id) {
                    state.chat = null;
                    state.repository.value = "";
                    renderConversation(state);
                }

                await loadHistory(state);
            } catch (error) {
                status(state, error.message);
            } finally {
                if (alive(state)) busy(state, false);
            }
        }, "dma-history-action");

        open.title = chat.title;
        open.disabled = state.busy;
        rename.disabled = state.busy;
        remove.disabled = state.busy;

        item.append(open, rename, remove);
        state.history.append(item);
    }
}

function consent(state) {
    return new Promise(resolve => {
        const dialog = state.consentDialog;
        const checkbox = dialog.querySelector("input");
        const approve = dialog.querySelector("[data-approve]");

        checkbox.checked = false;
        approve.disabled = true;

        checkbox.onchange = () => {
            approve.disabled = !checkbox.checked;
        };

        dialog.returnValue = "cancel";

        dialog.addEventListener("close", () => {
            resolve(
                dialog.returnValue === "approve" &&
                checkbox.checked &&
                alive(state)
            );
        }, {once: true});

        dialog.showModal();
    });
}

async function submit(state) {
    if (state.busy || !state.workspace) return;

    const question = state.input.value.trim();

    if (question.length < 2 || question.length > 500) {
        status(state, "Enter a question of 2 to 500 characters.");
        return;
    }

    busy(state, true);

    let allowCloud = false;

    try {
        if (state.cloud.checked) {
            allowCloud = await consent(state);

            if (!allowCloud) {
                status(state, "Cloud request cancelled.");
                return;
            }
        }

        if (!alive(state)) return;

        if (!state.chat) {
            const created = await assistantAPI.create(
                state.workspace,
                {repository_id: state.repository.value || null}
            );

            if (!alive(state)) return;

            state.chat = {...created, messages: []};
        }

        state.controller = new AbortController();
        state.stop.hidden = false;

        state.welcome.hidden = true;

        renderMessage(state, {
            role: "user",
            content: question
        });

        const pending = node("article", "dma-pending");
        pending.append(
            node("span", "dma-loading-dot"),
            node("span", "", allowCloud
                ? "DevMind is generating a response..."
                : "DevMind is retrieving evidence...")
        );

        state.messages.append(pending);
        state.messages.scrollTop = state.messages.scrollHeight;

        status(state, allowCloud
            ? "Generating with Groq..."
            : "Retrieving local engineering evidence..."
        );

        const response = await assistantAPI.send(
            state.workspace,
            state.chat.id,
            {question, allow_cloud: allowCloud},
            state.controller.signal
        );

        if (!alive(state)) return;

        state.chat = {
            ...response.conversation,
            messages: [
                ...state.chat.messages,
                ...response.messages
            ]
        };

        state.input.value = "";
        state.input.dispatchEvent(new Event("input"));
        renderConversation(state);
        status(state, "Conversation saved.");
        await loadHistory(state);

    } catch (error) {
        if (!alive(state)) return;

        status(state,
            "Request interrupted or failed. Checking saved messages..."
        );

        if (state.chat) {
            try {
                const latest = await assistantAPI.detail(
                    state.workspace, state.chat.id
                );

                if (alive(state)) {
                    state.chat = latest;
                    renderConversation(state);
                    await loadHistory(state);
                }
            } catch {
                // The server may still be processing.
            }
        }

        renderConversation(state);

        status(state,
            error.status
                ? error.message
                : "Request interrupted. Reopen the chat before retrying; the server may still finish."
        );

    } finally {
        if (alive(state)) {
            state.controller = null;
            busy(state, false);
            state.input.focus();
        }
    }
}

export function unmountAssistant() {
    const state = current;
    current = null;

    if (!state) return;

    state.controller?.abort();

    for (const dialog of [
        state.consentDialog, state.sourceDialog
    ]) {
        if (dialog?.open) dialog.close();
    }
}

export function mountAssistant(container) {
    unmountAssistant();

    const state = {
        container,
        workspace: workspaceId ||
            document.getElementById("dm-workspace-select")?.value ||
            null,
        chat: null,
        busy: false,
        version: 0,
        sourceVersion: 0,
        controller: null
    };

    current = state;

    container.innerHTML = `
        <section class="dma">
            <aside class="dma-sidebar">
                <div class="dma-brand">
                    <span class="dma-mark">D</span>
                    <div>
                        <strong>DevMind</strong>
                        <small>ENGINEERING ASSISTANT</small>
                    </div>
                </div>
                <button type="button" class="dma-new">+ New conversation</button>
                <div class="dma-sidebar-label">CONVERSATIONS</div>
                <div class="dma-history"></div>
                <a class="dma-studio" href="#ai-studio">AI infrastructure &rarr;</a>
            </aside>

            <main class="dma-main">
                <header class="dma-top">
                    <strong class="dma-title">New conversation</strong>
                    <select class="dma-repository" aria-label="Repository">
                        <option value="">General conversation</option>
                    </select>
                </header>

                <div class="dma-scope" role="status">
                    General conversation - no repository context
                </div>

                <div class="dma-welcome">
                    <div class="dma-eyebrow">YOUR ENGINEERING COPILOT</div>
                    <h1>Engineer with<br><em>intelligence.</em></h1>
                    <p>Understand your code. Solve difficult problems.<br>Build better software.</p>
                    <div class="dma-suggestions">
                        <button data-question="Explain the repository architecture">
                            <span>01 / ARCHITECTURE</span>
                            Explore your codebase
                        </button>
                        <button data-question="Help me debug potential issues">
                            <span>02 / DEBUGGING</span>
                            Investigate an issue
                        </button>
                        <button data-question="Inspect potential security issues">
                            <span>03 / SECURITY</span>
                            Review security
                        </button>
                        <button data-question="Suggest performance improvements">
                            <span>04 / PERFORMANCE</span>
                            Improve your code
                        </button>
                    </div>
                </div>

                <div class="dma-messages" aria-live="polite"></div>

                <form class="dma-composer">
                    <textarea maxlength="500" rows="3"
                        aria-label="Ask DevMind"
                        placeholder="Ask anything about your code..."></textarea>
                    <div class="dma-controls">
                        <label class="dma-cloud">
                            <input type="checkbox">
                            Enable Groq AI
                        </label>
                        <span class="dma-count">0 / 500</span>
                        <button type="button" class="dma-stop" hidden>
                            Stop waiting
                        </button>
                        <button type="submit" class="dma-send">
                            Send &uarr;
                        </button>
                    </div>
                </form>

                <div class="dma-status" role="status"></div>
                <div class="dma-disclaimer">
                    AI can make mistakes. Verify important code and source references.
                </div>
            </main>

            <dialog class="dma-dialog dma-consent">
                <form method="dialog">
                    <div class="dma-eyebrow">CLOUD PRIVACY</div>
                    <h2>Enable AI generation?</h2>
                    <p>Your question, recent conversation history and eligible
                    repository excerpts may be sent to Groq.</p>
                    <p>Automatic screening reduces credential exposure but
                    cannot guarantee that every sensitive value is detected.</p>
                    <p>This request uses the shared AI allowance.
                    Local mode remains available without AI credits.</p>
                    <label class="dma-agreement">
                        <input type="checkbox">
                        I authorize this cloud request.
                    </label>
                    <div class="dma-dialog-actions">
                        <button value="cancel">Cancel</button>
                        <button value="approve" data-approve disabled>
                            Authorize request
                        </button>
                    </div>
                </form>
            </dialog>

            <dialog class="dma-dialog dma-source">
                <div class="dma-source-header">
                    <strong class="dma-source-title"></strong>
                    <form method="dialog">
                        <button>Close</button>
                    </form>
                </div>
                <div class="dma-source-body"></div>
            </dialog>
        </section>
    `;

    const find = selector => container.querySelector(selector);

    Object.assign(state, {
        history: find(".dma-history"),
        repository: find(".dma-repository"),
        title: find(".dma-title"),
        welcome: find(".dma-welcome"),
        messages: find(".dma-messages"),
        input: find(".dma-composer textarea"),
        cloud: find(".dma-cloud input"),
        send: find(".dma-send"),
        stop: find(".dma-stop"),
        newChat: find(".dma-new"),
        status: find(".dma-status"),
        consentDialog: find(".dma-consent"),
        sourceDialog: find(".dma-source"),
        sourceTitle: find(".dma-source-title"),
        sourceBody: find(".dma-source-body")
    });

    state.sourceDialog.addEventListener("close", () => {
        state.sourceVersion++;
    });

    state.newChat.addEventListener("click", () => {
        if (state.busy) return;

        state.version++;
        state.chat = null;
        state.repository.value = "";
        state.input.value = "";
        state.cloud.checked = false;
        find(".dma-count").textContent = "0 / 500";

        renderConversation(state);
        loadHistory(state).catch(error => status(state, error.message));
        state.input.focus();
    });

    state.repository.addEventListener("change", () => {
        renderConversation(state);
    });

    state.input.addEventListener("input", () => {
        find(".dma-count").textContent =
            `${state.input.value.length} / 500`;
    });

    state.input.addEventListener("keydown", event => {
        if (event.key === "Enter" &&
            !event.shiftKey &&
            !event.isComposing) {
            event.preventDefault();
            submit(state);
        }
    });

    find(".dma-composer").addEventListener("submit", event => {
        event.preventDefault();
        submit(state);
    });

    state.stop.addEventListener("click", () => {
        state.controller?.abort();
    });

    container.querySelectorAll("[data-question]").forEach(item => {
        item.addEventListener("click", () => {
            if (state.busy) return;

            state.input.value = item.dataset.question;
            state.input.dispatchEvent(new Event("input"));
            state.input.focus();
        });
    });

    if (!state.workspace) {
        status(state, "Select a workspace to begin.");
        busy(state, false);
        return;
    }

    busy(state, true);

    Promise.all([
        repositoryAPI.list(state.workspace).then(repositories => {
            if (!alive(state)) return;

            repositories.forEach(repository => {
                const option = node("option", "", repository.name);
                option.value = repository.id;
                state.repository.append(option);
            });
        }),
        loadHistory(state)
    ]).catch(error => status(state, error.message))
        .finally(() => {
            if (alive(state)) busy(state, false);
        });
}
