"""Conservative repository-level Python symbol relationships."""

import ast
from collections import Counter, defaultdict
from types import SimpleNamespace

from backend.analysis.call_graph import (
    FUNCTION_TYPES,
    argument_names,
    bound_names,
    scoped_nodes,
)
from backend.analysis.dependency_analyzer import (
    absolute_import,
    module_name,
)

MAX_FILES = 1500
MAX_BYTES = 8 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024
MAX_NODES = 100000
MAX_SYMBOLS = 5000
MAX_EDGES = 3000


def expression_name(node):
    parts = []

    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value

    if not isinstance(node, ast.Name):
        return None

    return ".".join([node.id, *reversed(parts)])


def analyze_symbols(sources, source_root=""):
    result = {
        "version": "1.0.0",
        "status": "completed",
        "symbols": [],
        "edges": [],
        "unresolved_calls": 0,
        "skipped_files": 0,
        "truncated": False,
    }

    if (
        len(sources) > MAX_FILES
        or sum(len(s.encode("utf-8")) for s in sources.values()) > MAX_BYTES
    ):
        result["status"] = "limit"
        result["truncated"] = True
        return result

    modules = defaultdict(list)

    for path in sorted(sources):
        name = module_name(path, source_root, mixed_layout=True)

        if name:
            modules[name].append(path)

    records = {}
    definitions = {}
    functions = []
    classes = []
    trees = {}
    seen_edges = set()

    def add_symbol(module, path, name, kind, node):
        key = module + "." + name

        if len(definitions) >= MAX_SYMBOLS:
            result["truncated"] = True
            return None

        if key in definitions:
            return None

        item = {
            "id": key,
            "path": path,
            "symbol": name,
            "kind": kind,
            "line": node.lineno,
            "end_line": node.end_lineno or node.lineno,
        }

        definitions[key] = item
        result["symbols"].append(item)
        return key

    for module, paths in sorted(modules.items()):
        if len(paths) != 1:
            result["skipped_files"] += len(paths)
            continue

        path = paths[0]
        source = sources[path]

        if len(source.encode("utf-8")) > MAX_FILE_BYTES:
            result["skipped_files"] += 1
            continue

        try:
            tree = ast.parse(source)

            if any(count > MAX_NODES for count, _ in enumerate(ast.walk(tree), 1)):
                result["skipped_files"] += 1
                continue

        except (SyntaxError, ValueError, RecursionError):
            result["skipped_files"] += 1
            continue

        trees[module] = tree

        direct = [
            node
            for node in tree.body
            if isinstance(node, FUNCTION_TYPES + (ast.ClassDef,))
        ]

        counts = Counter(node.name for node in direct)

        shadowed = bound_names(
            scoped_nodes([node for node in tree.body if node not in direct])
        )

        bindings = {}

        for node in direct:
            if counts[node.name] != 1 or node.name in shadowed:
                continue

            kind = "class" if isinstance(node, ast.ClassDef) else "function"

            key = add_symbol(module, path, node.name, kind, node)

            if key is None:
                continue

            bindings[node.name] = key

            if kind == "function":
                functions.append((module, key, node, None))
                continue

            classes.append((module, key, node))

            methods = [
                child for child in node.body if isinstance(child, FUNCTION_TYPES)
            ]

            method_counts = Counter(child.name for child in methods)

            class_shadowed = bound_names(
                scoped_nodes([child for child in node.body if child not in methods])
            )

            for method in methods:
                if method_counts[method.name] != 1 or method.name in class_shadowed:
                    continue

                method_key = add_symbol(
                    module,
                    path,
                    node.name + "." + method.name,
                    "method",
                    method,
                )

                if method_key:
                    functions.append((module, method_key, method, key))

        records[module] = bindings

    for module, tree in trees.items():
        bindings = records[module]
        imports = defaultdict(list)
        other_bindings = bound_names(
            scoped_nodes(
                [
                    node
                    for node in tree.body
                    if not isinstance(node, (ast.Import, ast.ImportFrom))
                ]
            )
        )

        package = modules[module][0].endswith("/__init__.py")

        wildcard = False

        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]

                    target = alias.name if alias.asname else name

                    imports[name].append(target)

            elif isinstance(node, ast.ImportFrom):
                base = absolute_import(
                    module,
                    package,
                    SimpleNamespace(
                        module=node.module or "",
                        level=node.level,
                    ),
                )

                for alias in node.names:
                    if alias.name == "*":
                        wildcard = True
                        continue

                    name = alias.asname or alias.name

                    imports[name].append(base + "." + alias.name if base else None)

        if wildcard:
            bindings.clear()
            continue

        for name, targets in imports.items():
            if len(targets) == 1 and name not in other_bindings and targets[0]:
                bindings[name] = targets[0]

    def resolve(module, expression, blocked=()):
        if not expression:
            return None

        head, _, tail = expression.partition(".")

        if head in blocked:
            return None

        base = records.get(module, {}).get(head)

        if not base:
            return None

        target = base + ("." + tail if tail else "")

        return target if target in definitions else None

    def add_edge(source, target, line, relation):
        key = (source, target, line, relation)

        if key in seen_edges:
            return

        if len(result["edges"]) >= MAX_EDGES:
            result["truncated"] = True
            return

        seen_edges.add(key)

        result["edges"].append(
            {
                "source": source,
                "target": target,
                "source_path": definitions[source]["path"],
                "target_path": definitions[target]["path"],
                "line": line,
                "relationship": relation,
                "confidence": "static_candidate",
            }
        )

    for module, key, node in classes:
        for base in node.bases:
            target = resolve(module, expression_name(base))

            if target and definitions[target]["kind"] == "class":
                add_edge(key, target, base.lineno, "inherits")

    for module, key, node, owner in functions:
        body = list(scoped_nodes(node.body))

        blocked = bound_names(body) | argument_names(node)

        receiver = None

        positional = node.args.posonlyargs + node.args.args

        if owner and positional and not node.decorator_list:
            receiver = positional[0].arg

        reassigned = bound_names(body)

        for call in body:
            if not isinstance(call, ast.Call):
                continue

            expression = expression_name(call.func)
            target = None

            if expression:
                head, _, tail = expression.partition(".")

                if (
                    receiver
                    and head == receiver
                    and tail
                    and "." not in tail
                    and receiver not in reassigned
                ):
                    candidate = owner + "." + tail

                    if candidate in definitions:
                        target = candidate

                else:
                    target = resolve(module, expression, blocked)

            if target:
                relation = (
                    "constructs" if definitions[target]["kind"] == "class" else "calls"
                )

                add_edge(key, target, call.lineno, relation)

            else:
                result["unresolved_calls"] += 1

    result["symbols"].sort(key=lambda item: item["id"])

    result["edges"].sort(
        key=lambda item: (
            item["source"],
            item["line"],
            item["target"],
        )
    )

    if result["truncated"] or result["skipped_files"]:
        result["status"] = "partial"

    return result
