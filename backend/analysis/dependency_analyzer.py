"""Static Python dependency analysis without importing source modules."""

import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from backend.analysis.python_analyzer import analyze_python
from backend.analysis.source_policy import normalize_path

MAX_FILES = 1500
MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_IMPORTS = 50_000


@dataclass(frozen=True)
class DependencyNode:
    path: str
    module: str
    status: str
    fan_in: int
    fan_out: int


@dataclass(frozen=True)
class DependencyEdge:
    source: str
    target: str
    line: int
    imported_module: str


@dataclass(frozen=True)
class ImportFinding:
    source: str
    module: str
    line: int
    category: str


@dataclass
class DependencyGraph:
    nodes: list[DependencyNode] = field(default_factory=list)
    edges: list[DependencyEdge] = field(default_factory=list)
    imports: list[ImportFinding] = field(default_factory=list)
    cycles: list[list[str]] = field(default_factory=list)
    external_packages: list[str] = field(default_factory=list)
    ambiguous_modules: list[str] = field(default_factory=list)


def module_name(path, source_root="", *, mixed_layout=False):
    parts = list(PurePosixPath(path).parts)

    if source_root:
        root = list(PurePosixPath(source_root).parts)

        if parts[: len(root)] == root:
            parts = parts[len(root) :]

        elif mixed_layout and root[-1] == "src":
            parent = root[:-1]

            if parts[: len(parent)] != parent:
                return None

            parts = parts[len(parent) :]

        else:
            return None

    if not parts or not parts[-1].endswith(".py"):
        return None

    parts[-1] = parts[-1][:-3]

    if parts[-1] == "__init__":
        parts.pop()

    if not parts or not all(part.isidentifier() for part in parts):
        return None

    return ".".join(parts)


def absolute_import(module, is_package, reference):
    if reference.level == 0:
        return reference.module

    package = module.split(".")

    if not is_package:
        package.pop()

    if reference.level > len(package):
        return None

    keep = len(package) - reference.level + 1
    parts = package[:keep]

    if reference.module:
        parts.extend(reference.module.split("."))

    return ".".join(parts)


def strongly_connected_components(adjacency):
    """Iterative Kosaraju algorithm."""

    reverse = {node: set() for node in adjacency}

    for source, targets in adjacency.items():
        for target in targets:
            reverse[target].add(source)

    visited = set()
    finished = []

    for start in sorted(adjacency):
        if start in visited:
            continue

        visited.add(start)
        stack = [(start, iter(sorted(adjacency[start])))]

        while stack:
            node, neighbors = stack[-1]

            try:
                target = next(neighbors)
            except StopIteration:
                finished.append(node)
                stack.pop()
                continue

            if target not in visited:
                visited.add(target)
                stack.append(
                    (
                        target,
                        iter(sorted(adjacency[target])),
                    )
                )

    visited.clear()
    components = []

    for start in reversed(finished):
        if start in visited:
            continue

        component = []
        stack = [start]
        visited.add(start)

        while stack:
            node = stack.pop()
            component.append(node)

            for target in sorted(reverse[node]):
                if target not in visited:
                    visited.add(target)
                    stack.append(target)

        if len(component) > 1 or start in adjacency[start]:
            components.append(sorted(component))

    return sorted(components)


def analyze_dependencies(
    sources: dict[str, str],
    source_root: str = "",
    *,
    mixed_layout: bool = False,
) -> DependencyGraph:
    if len(sources) > MAX_FILES:
        raise ValueError("Repository file limit exceeded")

    if (
        sum(len(source.encode("utf-8")) for source in sources.values())
        > MAX_SOURCE_BYTES
    ):
        raise ValueError("Repository source limit exceeded")

    if source_root:
        source_root = normalize_path(source_root)

    graph = DependencyGraph()
    index = defaultdict(list)
    modules = {}
    statuses = {}
    external = set()
    seen_paths = set()

    for path in sorted(sources):
        normalized = normalize_path(path)

        if normalized != path:
            raise ValueError("Noncanonical source path")

        if path.casefold() in seen_paths:
            raise ValueError("Duplicate source path")

        seen_paths.add(path.casefold())

        module = module_name(path, source_root, mixed_layout=mixed_layout)

        if module is None:
            continue

        modules[path] = module
        index[module].append(path)

    graph.ambiguous_modules = sorted(
        name for name, paths in index.items() if len(paths) > 1
    )

    adjacency = {path: set() for path in modules}

    incoming = {path: set() for path in modules}

    edge_keys = set()
    import_count = 0

    for path, module in modules.items():
        analysis = analyze_python(sources[path])
        statuses[path] = analysis.status

        if analysis.status != "completed":
            continue

        is_package = path.endswith("/__init__.py")

        for reference in analysis.imports:
            import_count += 1

            if import_count > MAX_IMPORTS:
                raise ValueError("Import reference limit exceeded")

            base = absolute_import(
                module,
                is_package,
                reference,
            )

            if not base:
                graph.imports.append(
                    ImportFinding(
                        path,
                        reference.module,
                        reference.line,
                        "unresolved_relative",
                    )
                )
                continue

            candidates = []

            if reference.name not in (None, "*"):
                candidates.append(f"{base}.{reference.name}")

            candidates.append(base)

            resolved = None
            ambiguous = False

            for candidate in candidates:
                matches = index.get(candidate, [])

                if len(matches) > 1:
                    ambiguous = True
                    break

                if len(matches) == 1:
                    resolved = matches[0]
                    break

            if ambiguous:
                category = "ambiguous"

            elif resolved is not None:
                category = "internal"

                key = (
                    path,
                    resolved,
                    reference.line,
                    base,
                )

                if key not in edge_keys:
                    edge_keys.add(key)

                    graph.edges.append(
                        DependencyEdge(
                            path,
                            resolved,
                            reference.line,
                            base,
                        )
                    )

                adjacency[path].add(resolved)
                incoming[resolved].add(path)

            elif reference.level:
                category = "unresolved_relative"

            elif base.split(".")[0] in sys.stdlib_module_names:
                category = "standard_library"

            elif base.split(".")[0] in index or any(
                name.startswith(base.split(".")[0] + ".") for name in index
            ):
                category = "unresolved_internal"

            else:
                category = "external_candidate"
                external.add(base.split(".")[0])

            graph.imports.append(
                ImportFinding(
                    path,
                    base,
                    reference.line,
                    category,
                )
            )

    graph.nodes = [
        DependencyNode(
            path=path,
            module=module,
            status=statuses[path],
            fan_in=len(incoming[path]),
            fan_out=len(adjacency[path]),
        )
        for path, module in modules.items()
    ]

    graph.cycles = strongly_connected_components(adjacency)

    graph.external_packages = sorted(external)

    return graph
