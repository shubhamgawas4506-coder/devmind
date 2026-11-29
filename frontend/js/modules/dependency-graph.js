const NS = "http://www.w3.org/2000/svg";

function svg(tag, attributes = {}) {
    const element = document.createElementNS(NS, tag);

    for (const [key, value] of Object.entries(attributes)) {
        element.setAttribute(key, String(value));
    }

    return element;
}

function html(tag, cls, text = "") {
    const element = document.createElement(tag);
    element.className = cls;
    element.textContent = text;
    return element;
}

function control(label, action) {
    const element = html("button", "dm-secondary", label);
    element.type = "button";
    element.addEventListener("click", action);
    return element;
}

export function dependencyGraph(graph, selected, onSelect) {
    const container = html("div", "di-graph");
    const toolbar = html("div", "di-graph-toolbar");
    const viewport = html("div", "di-graph-viewport");

    const incoming = [...new Set(
        graph.edges.filter(edge => edge.target === selected)
            .map(edge => edge.source)
    )];

    const outgoing = [...new Set(
        graph.edges.filter(edge => edge.source === selected)
            .map(edge => edge.target)
    )];

    const left = incoming.slice(0, 12);
    const right = outgoing.slice(0, 12);

    const cyclic = new Set(graph.cycles.flat());

    const width = 960;
    const height = Math.max(300, Math.max(left.length, right.length) * 58 + 60);

    const canvas = svg("svg", {
        viewBox: `0 0 ${width} ${height}`,
        width,
        height,
        role: "group",
        "aria-label": "Interactive dependency graph"
    });

    const defs = svg("defs");
    const marker = svg("marker", {
        id: "di-arrow",
        markerWidth: 8,
        markerHeight: 8,
        refX: 7,
        refY: 4,
        orient: "auto"
    });

    marker.append(svg("path", {
        d: "M0 0 L8 4 L0 8 Z",
        fill: "currentColor"
    }));

    defs.append(marker);
    canvas.append(defs);

    const layer = svg("g");
    canvas.append(layer);

    let zoom = 1;

    function updateZoom() {
        canvas.setAttribute("width", width * zoom);
        canvas.setAttribute("height", height * zoom);
        zoomLabel.textContent = Math.round(zoom * 100) + "%";
    }

    const zoomLabel = html("span", "di-muted", "100%");

    toolbar.append(
        control("-", () => {
            zoom = Math.max(0.5, zoom - 0.25);
            updateZoom();
        }),
        zoomLabel,
        control("+", () => {
            zoom = Math.min(2, zoom + 0.25);
            updateZoom();
        }),
        control("Reset view", () => {
            zoom = 1;
            updateZoom();
            viewport.scrollLeft = 0;
            viewport.scrollTop = 0;
        })
    );

    function edge(x1, y1, x2, y2) {
        const midpoint = (x1 + x2) / 2;

        layer.append(svg("path", {
            d: `M${x1} ${y1} C${midpoint} ${y1}, ${midpoint} ${y2}, ${x2} ${y2}`,
            class: "di-graph-edge",
            "marker-end": "url(#di-arrow)"
        }));
    }

    function moduleNode(path, x, y, active = false) {
        const group = svg("g", {
            class: "di-graph-node" +
                (active ? " is-selected" : "") +
                (cyclic.has(path) ? " is-cyclic" : ""),
            role: "button",
            tabindex: 0,
            "aria-label": "Inspect " + path
        });

        group.append(svg("rect", {
            x,
            y,
            width: 244,
            height: 42,
            rx: 8
        }));

        const label = svg("text", {
            x: x + 122,
            y: y + 26,
            "text-anchor": "middle"
        });

        const filename = path.split("/").pop();

        label.textContent = filename.length > 29
            ? filename.slice(0, 26) + "..."
            : filename;

        const title = svg("title");
        title.textContent = path;

        group.append(label, title);

        group.addEventListener("click", () => onSelect(path));

        group.addEventListener("keydown", event => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                onSelect(path);
            }
        });

        layer.append(group);
    }

    const centerY = height / 2 - 21;

    function position(index, count) {
        return height / 2 - (count - 1) * 29 + index * 58 - 21;
    }

    left.forEach((path, index) => {
        const y = position(index, left.length);
        edge(264, y + 21, 358, centerY + 21);
    });

    right.forEach((path, index) => {
        const y = position(index, right.length);
        edge(602, centerY + 21, 696, y + 21);
    });

    left.forEach((path, index) =>
        moduleNode(path, 20, position(index, left.length))
    );

    right.forEach((path, index) =>
        moduleNode(path, 696, position(index, right.length))
    );

    moduleNode(selected, 358, centerY, true);

    viewport.append(canvas);

    const legend = html(
        "p", "di-muted",
        "Left: imported by | Center: selected module | Right: imports"
    );

    const coverage = html(
        "p", "di-muted",
        `${incoming.length} incoming modules | ${outgoing.length} outgoing modules`
    );

    container.append(toolbar, legend, viewport, coverage);

    if (incoming.length > 12 || outgoing.length > 12) {
        container.append(html(
            "p", "di-warning",
            "Graph limited to 12 modules per direction. See dependency lists below."
        ));
    }

    if (cyclic.has(selected)) {
        container.append(html(
            "p", "di-warning",
            "Selected module belongs to a circular dependency group."
        ));
    }

    return container;
}
