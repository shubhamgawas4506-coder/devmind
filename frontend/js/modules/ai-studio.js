import {aiAPI} from "../core/ai-api.js";

let active = null;

const logos = {
    groq: "groq.svg",
    gemini: "gemini.svg",
    openai: "openai.svg",
    mistral: "mistral.svg",
    ollama: "ollama.svg",
    huggingface: "huggingface.svg"
};

const messages = {
    no_eligible_provider:
        "No enabled provider is available for this request.",
    cloud_consent_required:
        "Cloud processing requires your explicit permission.",
    insufficient_memory:
        "Not enough available RAM for local inference.",
    provider_disabled:
        "This provider is disabled in the server configuration.",
    provider_not_configured:
        "This provider is not configured.",
    providers_exhausted:
        "Available providers could not complete the request.",
    rate_limited:
        "Provider rate limit reached. Try again later.",
    HTTP_429:
        "Request limit reached. Please wait before trying again.",
    router_busy:
        "The AI engine is busy. Try again shortly.",
    local_busy:
        "A local inference operation is already running.",
    billing_required:
        "This provider requires an active API budget.",
    connection_or_timeout:
        "Connection failed or the request timed out.",
    HTTP_403:
        "Session verification failed or access was denied.",
    HTTP_422:
        "Check the submitted text and generation settings.",
    output_truncated:
        "The model reached its output limit.",
    timeout:
        "The provider did not respond within its timeout."
};

function element(tag, className, text) {
    const node = document.createElement(tag);

    if (className) node.className = className;
    if (text !== undefined) node.textContent = String(text);

    return node;
}

function isCurrent(state) {
    return active === state && !state.controller.signal.aborted;
}

function errorMessage(error) {
    return messages[error.code] ||
        `Request failed: ${String(error.code || "unknown_error")}`;
}

function statusOf(provider) {
    if (!provider.enabled) return "disabled";
    if (!provider.configured) return "not_configured";

    return provider.runtime?.status || provider.status;
}


function providerPresentation(provider) {
    const status = statusOf(provider);

    if (!provider.enabled) {
        if (provider.id === "openai") {
            return {
                label: "Via Groq",
                tone: "linked",
                hint: "Direct selection disabled. GPT-OSS may run through Groq."
            };
        }

        return {
            label: "Inactive",
            tone: "inactive",
            hint: provider.id === "ollama"
                ? "Local inference is disabled to conserve resources."
                : "Provider disabled in server configuration."
        };
    }

    if (!provider.configured) {
        return {
            label: "Setup required",
            tone: "inactive",
            hint: "Provider configuration is incomplete."
        };
    }

    if (status === "healthy") {
        return {
            label: "Operational",
            tone: "operational",
            hint: provider.id === "groq"
                ? "Primary inference engine. Last request successful."
                : "Provider successfully completed inference."
        };
    }

    if (status === "circuit_open") {
        return {
            label: "Cooling down",
            tone: "error",
            hint: "Temporarily paused after a provider failure."
        };
    }

    if (status === "degraded" || status === "half_open") {
        return {
            label: "Degraded",
            tone: "standby",
            hint: "Provider experienced an issue. Recovery pending."
        };
    }

    if (
        provider.id === "huggingface" &&
        provider.type === "local"
    ) {
        return {
            label: "Ready - Local",
            tone: "standby",
            hint: "Local model configured. Inference requires available RAM."
        };
    }

    return {
        label: "Standby",
        tone: "standby",
        hint: "Configured and awaiting successful inference."
    };
}

function readable(value) {
    return String(value || "unknown").replaceAll("_", " ");
}

function metric(label, value) {
    const item = element("div", "ai-metric");
    item.append(
        element("span", "", label),
        element("strong", "", value)
    );
    return item;
}

function renderProviders(state, data) {
    const grid = state.root.querySelector("#ai-provider-grid");
    const select = state.root.querySelector("#ai-provider");
    const previous = select.value;

    grid.replaceChildren();
    select.replaceChildren(new Option("Automatic routing", "auto"));

    const available = [];

    for (const provider of data.providers) {
        const status = statusOf(provider);
        const card = element("article", "ai-provider-card");
        const header = element("div", "ai-provider-header");
        const brand = element("div", "ai-brand");
        const image = element("img");

        if (logos[provider.id]) {
            image.src = "/assets/icons/" + logos[provider.id];
            image.alt = "";
            brand.append(image);
        }

        const presentation = providerPresentation(provider);

        const statusNode = element("span", "ai-status ai-live-status");

        statusNode.dataset.status = status;
        statusNode.dataset.tone = presentation.tone;

        const dot = element("span", "ai-live-dot");
        dot.setAttribute("aria-hidden", "true");

        statusNode.append(
            dot,
            element("span", "", presentation.label)
        );

        statusNode.title = presentation.hint;

        header.append(brand, statusNode);

        const model = element(
            "p", "ai-model", provider.model || "Not configured"
        );

        const details = element("div", "ai-provider-details");

        details.append(
            metric("Capability", readable(provider.capability)),
            metric("Execution", readable(provider.type))
        );

        if (provider.runtime) {
            details.append(
                metric(
                    "Last latency",
                    provider.runtime.last_latency_ms == null
                        ? "--"
                        : provider.runtime.last_latency_ms + " ms"
                ),
                metric(
                    "Successful calls",
                    provider.runtime.successes ?? 0
                )
            );
        }

        card.append(
            header,
            element("h3", "", provider.name),
            model,
            details
        );

        if (provider.runtime?.last_error) {
            card.append(element(
                "p",
                "ai-muted",
                readable(provider.runtime.last_error)
            ));
        }

        const hint = element("div", "ai-provider-hint");
        const hintIcon = element("span", "ai-hint-icon", "i");

        hintIcon.setAttribute("aria-hidden", "true");

        hint.append(
            hintIcon,
            element("span", "", presentation.hint)
        );

        card.append(hint);
        card.dataset.tone = presentation.tone;

        grid.append(card);

        if (
            provider.enabled &&
            provider.configured &&
            provider.capability === "generation"
        ) {
            available.push(provider.id);

            select.append(new Option(
                provider.name,
                provider.id
            ));
        }
    }

    select.value = available.includes(previous)
        ? previous
        : "auto";

    state.providers = data.providers;

    state.root.querySelector("#ai-configured-count").textContent =
        data.providers.filter(
            provider => provider.enabled && provider.configured
        ).length;

    state.root.querySelector("#ai-healthy-count").textContent =
        data.providers.filter(
            provider => statusOf(provider) === "healthy"
        ).length;

    state.root.querySelector("#ai-provider-count").textContent =
        data.providers.length;
}

async function refreshProviders(state) {
    if (!isCurrent(state) || state.refreshing) return;

    state.refreshing = true;

    const button = state.root.querySelector("#ai-refresh");
    const notice = state.root.querySelector("#ai-health-notice");

    button.disabled = true;

    try {
        const data = await aiAPI.providers(
            state.controller.signal
        );

        if (!isCurrent(state)) return;

        renderProviders(state, data);

        notice.textContent =
            "Configuration and runtime health refreshed at " +
            new Date().toLocaleTimeString() +
            ". Health reflects this server process.";

    } catch (error) {
        if (isCurrent(state)) {
            notice.textContent = errorMessage(error);
        }
    } finally {
        state.refreshing = false;

        if (isCurrent(state)) button.disabled = false;
    }
}

function renderAttempts(container, attempts) {
    container.replaceChildren();

    if (!attempts.length) {
        container.append(element(
            "p", "ai-muted", "No routing attempts reported."
        ));
        return;
    }

    for (const attempt of attempts) {
        const row = element("div", "ai-attempt");

        row.append(
            element("strong", "", attempt.provider),
            element("span", "", readable(attempt.status)),
            element(
                "span", "ai-muted",
                attempt.error
                    ? readable(attempt.error)
                    : attempt.duration_ms == null
                        ? "--"
                        : attempt.duration_ms + " ms"
            )
        );

        container.append(row);
    }
}

function setBusy(state, busy) {
    state.busy = busy;

    for (const button of state.root.querySelectorAll(
        "[data-ai-inference]"
    )) {
        button.disabled = busy;
    }
}

async function generate(state, event) {
    event.preventDefault();

    if (!isCurrent(state) || state.busy) return;

    const root = state.root;
    const prompt = root.querySelector("#ai-prompt").value.trim();
    const preferred = root.querySelector("#ai-provider").value;
    const allowCloud = root.querySelector("#ai-cloud").checked;
    const output = root.querySelector("#ai-output");
    const notice = root.querySelector("#ai-generation-notice");
    const metrics = root.querySelector("#ai-result-metrics");
    const attempts = root.querySelector("#ai-attempts");
    const copy = root.querySelector("#ai-copy");

    if (!prompt) {
        notice.textContent = "Enter a prompt first.";
        return;
    }

    if (preferred !== "ollama" && !allowCloud) {
        notice.textContent =
            "Enable cloud consent to use cloud generation.";
        return;
    }

    setBusy(state, true);
    copy.disabled = true;
    output.textContent = "";
    metrics.replaceChildren();
    attempts.replaceChildren();

    notice.textContent = "Generating response...";
    root.querySelector("#ai-cloud").checked = false;

    const started = performance.now();

    try {
        const data = await aiAPI.generate({
            prompt,
            system_prompt:
                root.querySelector("#ai-system-prompt").value,
            preferred,
            allow_cloud: allowCloud,
            max_tokens: Number(
                root.querySelector("#ai-max-tokens").value
            ),
            temperature: Number(
                root.querySelector("#ai-temperature").value
            )
        }, state.controller.signal);

        if (!isCurrent(state)) return;

        const result = data.result;

        output.textContent = result.text;
        copy.disabled = false;

        metrics.append(
            metric("Provider", result.provider),
            metric("Model", result.model),
            metric("Provider latency", result.duration_ms + " ms"),
            metric(
                "Total elapsed",
                Math.round(performance.now() - started) + " ms"
            ),
            metric("Input tokens", result.input_tokens ?? "--"),
            metric("Output tokens", result.output_tokens ?? "--")
        );

        renderAttempts(attempts, data.attempts || []);

        notice.textContent = data.fallback_used
            ? "Completed using fallback routing."
            : "Generation completed.";

    } catch (error) {
        if (!isCurrent(state)) return;

        notice.textContent = errorMessage(error);
        renderAttempts(attempts, error.attempts || []);

    } finally {
        if (isCurrent(state)) {
            setBusy(state, false);
            refreshProviders(state);
        }
    }
}

function cosine(left, right) {
    if (!left.length || left.length !== right.length) {
        throw new Error("Invalid embedding dimensions");
    }

    let dot = 0;
    let a = 0;
    let b = 0;

    for (let i = 0; i < left.length; i++) {
        dot += left[i] * right[i];
        a += left[i] * left[i];
        b += right[i] * right[i];
    }

    if (!a || !b) throw new Error("Zero embedding");

    return Math.max(-1, Math.min(1, dot / Math.sqrt(a * b)));
}

async function compare(state, event) {
    event.preventDefault();

    if (!isCurrent(state) || state.busy) return;

    const root = state.root;
    const notice = root.querySelector("#ai-embedding-notice");
    const result = root.querySelector("#ai-embedding-result");

    const texts = [
        root.querySelector("#ai-text-a").value.trim(),
        root.querySelector("#ai-text-b").value.trim()
    ];

    if (texts.some(text => !text)) {
        notice.textContent = "Enter both texts.";
        return;
    }

    setBusy(state, true);
    result.replaceChildren();
    notice.textContent = "Computing local embeddings...";

    try {
        const data = await aiAPI.embeddings({
            texts,
            allow_cloud: false
        }, state.controller.signal);

        if (!isCurrent(state)) return;

        const score = cosine(data.vectors[0], data.vectors[1]);

        result.append(
            metric("Cosine similarity", score.toFixed(4)),
            metric("Dimensions", data.dimensions),
            metric("Latency", data.duration_ms + " ms"),
            metric("Model", data.model)
        );

        notice.textContent =
            "Comparison complete. Similarity is not accuracy.";

    } catch (error) {
        if (isCurrent(state)) {
            notice.textContent = errorMessage(error);
        }
    } finally {
        if (isCurrent(state)) setBusy(state, false);
    }
}

export function unmountAIStudio() {
    if (!active) return;

    active.controller.abort();
    clearInterval(active.timer);
    active = null;
}

export function mountAIStudio(root) {
    unmountAIStudio();

    const state = {
        root,
        controller: new AbortController(),
        busy: false,
        refreshing: false,
        providers: []
    };

    active = state;

    root.innerHTML = `
        <section class="ai-studio">
            <header class="ai-page-heading">
                <div>
                    <span class="ai-eyebrow">DEVMIND / INTELLIGENCE</span>
                    <h1>AI Studio<span>.</span></h1>
                    <p>Explore models, test inference and inspect
                       the intelligence behind your workspace.</p>
                </div>
                <button class="ai-secondary" id="ai-refresh">
                    Refresh providers
                </button>
            </header>

            <div class="ai-summary">
                <div class="ai-metric">
                    <span>Provider integrations</span>
                    <strong id="ai-provider-count">--</strong>
                </div>
                <div class="ai-metric">
                    <span>Enabled and configured</span>
                    <strong id="ai-configured-count">--</strong>
                </div>
                <div class="ai-metric">
                    <span>Verified this session</span>
                    <strong id="ai-healthy-count">--</strong>
                </div>
            </div>

            <div class="ai-section-heading">
                <h2>Model infrastructure</h2>
                <span>Live server configuration</span>
            </div>

            <div id="ai-provider-grid" class="ai-provider-grid">
                <p>Loading provider configuration...</p>
            </div>

            <p id="ai-health-notice" class="ai-muted"
               role="status"></p>

            <div class="ai-section-heading">
                <h2>Inference playground</h2>
                <span>Real model execution</span>
            </div>

            <div class="ai-playground">
                <form id="ai-generation-form" class="ai-panel">
                    <h3>Configure request</h3>

                    <label for="ai-provider">Provider</label>
                    <select id="ai-provider">
                        <option value="auto">Automatic routing</option>
                    </select>

                    <label for="ai-system-prompt">
                        System instructions (optional)
                    </label>
                    <textarea id="ai-system-prompt"
                        maxlength="4000" rows="3"
                        placeholder="You are a software engineering assistant."></textarea>

                    <label for="ai-prompt">Prompt</label>
                    <textarea id="ai-prompt" maxlength="20000"
                        rows="7" required
                        placeholder="Explain a Python concept, investigate an error or ask a technical question."></textarea>

                    <div class="ai-form-columns">
                        <div>
                            <label for="ai-max-tokens">
                                Maximum output tokens
                            </label>
                            <select id="ai-max-tokens">
                                <option value="128">128</option>
                                <option value="256">256</option>
                                <option value="512" selected>512</option>
                                <option value="1024">1024</option>
                                <option value="2048">2048</option>
                            </select>
                        </div>
                        <div>
                            <label for="ai-temperature">Temperature</label>
                            <select id="ai-temperature">
                                <option value="0">0.0</option>
                                <option value="0.2" selected>0.2</option>
                                <option value="0.5">0.5</option>
                                <option value="0.7">0.7</option>
                                <option value="1">1.0</option>
                            </select>
                        </div>
                    </div>

                    <label class="ai-consent">
                        <input id="ai-cloud" type="checkbox">
                        <span>I allow this request to be sent to the
                        selected cloud provider, or eligible fallback
                        providers when using automatic routing.</span>
                    </label>

                    <p class="ai-muted">
                        Do not submit credentials or confidential code.
                        Repository context is not attached automatically.
                    </p>

                    <button class="ai-primary" type="submit"
                        data-ai-inference>Generate response</button>

                    <p id="ai-generation-notice"
                        role="status" class="ai-muted"></p>
                </form>

                <section class="ai-panel">
                    <div class="ai-section-heading">
                        <h3>Model response</h3>
                        <button class="ai-secondary"
                            id="ai-copy" disabled>Copy</button>
                    </div>

                    <pre id="ai-output" class="ai-output"
                        tabindex="0">Your response will appear here.</pre>

                    <div id="ai-result-metrics"
                        class="ai-result-metrics"></div>

                    <h3>Routing history</h3>
                    <div id="ai-attempts">
                        <p class="ai-muted">No requests yet.</p>
                    </div>
                </section>
            </div>

            <section class="ai-panel ai-semantic">
                <div class="ai-section-heading">
                    <h2>Semantic intelligence</h2>
                    <span>Local embeddings only</span>
                </div>

                <p class="ai-muted">
                    Compare the meaning of two texts using
                    384-dimensional MiniLM embeddings.
                </p>

                <form id="ai-embedding-form">
                    <div class="ai-form-columns">
                        <div>
                            <label for="ai-text-a">First text</label>
                            <textarea id="ai-text-a" rows="4"
                                maxlength="2000" required
                                placeholder="Binary search finds elements in sorted arrays."></textarea>
                        </div>
                        <div>
                            <label for="ai-text-b">Second text</label>
                            <textarea id="ai-text-b" rows="4"
                                maxlength="2000" required
                                placeholder="Binary search halves the search space."></textarea>
                        </div>
                    </div>

                    <button type="submit" class="ai-primary"
                        data-ai-inference>Compare similarity</button>
                </form>

                <p id="ai-embedding-notice"
                    class="ai-muted" role="status"></p>

                <div id="ai-embedding-result"
                    class="ai-result-metrics"></div>
            </section>

            <p class="ai-footer-note">
                DevMind AI Studio / Responses are not saved by this
                playground. Provider-side retention policies may apply.
            </p>
        </section>
    `;

    root.querySelector("#ai-refresh").addEventListener(
        "click", () => refreshProviders(state)
    );

    root.querySelector("#ai-generation-form").addEventListener(
        "submit", event => generate(state, event)
    );

    root.querySelector("#ai-embedding-form").addEventListener(
        "submit", event => compare(state, event)
    );

    root.querySelector("#ai-copy").addEventListener(
        "click", async () => {
            try {
                await navigator.clipboard.writeText(
                    root.querySelector("#ai-output").textContent
                );

                if (isCurrent(state)) {
                    root.querySelector(
                        "#ai-generation-notice"
                    ).textContent = "Response copied.";
                }
            } catch {
                if (isCurrent(state)) {
                    root.querySelector(
                        "#ai-generation-notice"
                    ).textContent = "Clipboard unavailable.";
                }
            }
        }
    );

    refreshProviders(state);

    state.timer = setInterval(() => {
        if (!document.hidden && !state.busy) {
            refreshProviders(state);
        }
    }, 30000);
}
