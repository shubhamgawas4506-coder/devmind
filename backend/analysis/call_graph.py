"""Bounded static Python call relationship analysis."""

import ast
from collections import Counter
from dataclasses import dataclass

MAX_SOURCE_BYTES = 512 * 1024
MAX_AST_NODES = 100000
MAX_CALL_EDGES = 5000


@dataclass(frozen=True, slots=True)
class CallEdge:
    source: str
    target: str
    line: int
    relationship: str = "static_call_candidate"


@dataclass(frozen=True, slots=True)
class CallGraph:
    status: str
    symbols: tuple[str, ...] = ()
    edges: tuple[CallEdge, ...] = ()
    unresolved_calls: int = 0
    truncated: bool = False


FUNCTION_TYPES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
)


def scoped_nodes(body):
    stack = list(reversed(body))

    while stack:
        node = stack.pop()

        yield node

        if isinstance(
            node,
            FUNCTION_TYPES + (ast.ClassDef, ast.Lambda),
        ):
            continue

        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def bound_names(nodes):
    names = set()

    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)

        elif isinstance(node, ast.alias):
            names.add(node.asname or node.name.split(".")[0])

        elif isinstance(
            node,
            FUNCTION_TYPES + (ast.ClassDef,),
        ):
            names.add(node.name)

        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                names.add(node.name)

        elif isinstance(node, ast.MatchAs):
            if node.name:
                names.add(node.name)

        elif isinstance(node, ast.MatchStar):
            if node.name:
                names.add(node.name)

        elif isinstance(node, ast.MatchMapping):
            if node.rest:
                names.add(node.rest)

    return names


def argument_names(node):
    args = node.args

    result = {arg.arg for arg in (args.posonlyargs + args.args + args.kwonlyargs)}

    if args.vararg:
        result.add(args.vararg.arg)

    if args.kwarg:
        result.add(args.kwarg.arg)

    return result


def analyze_calls(source: str) -> CallGraph:
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        return CallGraph(
            status="source_limit",
            truncated=True,
        )

    try:
        tree = ast.parse(source)

        for count, _ in enumerate(ast.walk(tree), start=1):
            if count > MAX_AST_NODES:
                return CallGraph(
                    status="ast_limit",
                    truncated=True,
                )

    except (SyntaxError, ValueError, RecursionError):
        return CallGraph(status="unsupported_source")

    definitions = [node for node in tree.body if isinstance(node, FUNCTION_TYPES)]

    counts = Counter(node.name for node in definitions)

    other_statements = [
        node for node in tree.body if not isinstance(node, FUNCTION_TYPES)
    ]

    shadowed = bound_names(scoped_nodes(other_statements))

    targets = {
        name for name, count in counts.items() if count == 1 and name not in shadowed
    }

    edges = []
    seen = set()
    unresolved = 0

    for node in definitions:
        if node.name not in targets:
            continue

        body = list(scoped_nodes(node.body))

        local_names = bound_names(body) | argument_names(node)

        for call in body:
            if not isinstance(call, ast.Call):
                continue

            if not isinstance(call.func, ast.Name):
                unresolved += 1
                continue

            target = call.func.id

            if target not in targets or target in local_names:
                unresolved += 1
                continue

            key = (
                node.name,
                target,
                call.lineno,
            )

            if key in seen:
                continue

            if len(edges) >= MAX_CALL_EDGES:
                return CallGraph(
                    status="partial",
                    symbols=tuple(sorted(targets)),
                    edges=tuple(edges),
                    unresolved_calls=unresolved,
                    truncated=True,
                )

            seen.add(key)

            edges.append(
                CallEdge(
                    source=node.name,
                    target=target,
                    line=call.lineno,
                )
            )

    return CallGraph(
        status="completed",
        symbols=tuple(sorted(targets)),
        edges=tuple(
            sorted(
                edges,
                key=lambda edge: (
                    edge.source,
                    edge.line,
                    edge.target,
                ),
            )
        ),
        unresolved_calls=unresolved,
    )


def callers(graph, symbol):
    return tuple(edge for edge in graph.edges if edge.target == symbol)


def callees(graph, symbol):
    return tuple(edge for edge in graph.edges if edge.source == symbol)
