"""Bounded static documentation without executing repository code."""

import ast

MAX_FILE_BYTES = 512 * 1024
MAX_SYMBOLS = 5000
MAX_AST_NODES = 100000


def extract_documentation(path, source):
    if not path.lower().endswith(".py"):
        return {"path": path, "status": "unsupported", "symbols": []}

    if len(source.encode("utf-8")) > MAX_FILE_BYTES:
        return {"path": path, "status": "limited", "symbols": []}

    try:
        tree = ast.parse(source)
        for count, _ in enumerate(ast.walk(tree), 1):
            if count > MAX_AST_NODES:
                return {"path": path, "status": "limited", "symbols": []}

        symbols = []

        def visit(body, scope=""):
            for node in body:
                if len(symbols) >= MAX_SYMBOLS:
                    return

                if not isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    continue

                name = f"{scope}.{node.name}" if scope else node.name
                doc = ast.get_docstring(node) or ""

                if isinstance(node, ast.ClassDef):
                    kind = "class"
                    signature = f"class {node.name}"
                    if node.bases:
                        signature += (
                            "("
                            + ", ".join(ast.unparse(base) for base in node.bases)
                            + ")"
                        )
                else:
                    kind = (
                        "async_function"
                        if isinstance(node, ast.AsyncFunctionDef)
                        else "function"
                    )
                    signature = (
                        ("async def " if kind == "async_function" else "def ")
                        + node.name
                        + "("
                        + ast.unparse(node.args)
                        + ")"
                    )
                    if node.returns:
                        signature += " -> " + ast.unparse(node.returns)

                symbols.append(
                    {
                        "name": name,
                        "kind": kind,
                        "signature": signature[:1000],
                        "docstring": doc[:2000],
                        "documented": bool(doc.strip()),
                        "start_line": node.lineno,
                        "end_line": node.end_lineno or node.lineno,
                    }
                )

                visit(node.body, name)

        visit(tree.body)

        return {
            "path": path,
            "status": "limited" if len(symbols) >= MAX_SYMBOLS else "completed",
            "docstring": (ast.get_docstring(tree) or "")[:2000],
            "symbols": symbols,
        }

    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return {"path": path, "status": "failed", "symbols": []}


def build_documentation(sources):
    modules = []
    total = 0
    documented = 0
    limited = False

    for path, source in sources:
        if total >= MAX_SYMBOLS:
            limited = True
            break

        module = extract_documentation(path, source)
        remaining = MAX_SYMBOLS - total
        if len(module["symbols"]) > remaining:
            module["symbols"] = module["symbols"][:remaining]
            limited = True

        total += len(module["symbols"])
        documented += sum(item["documented"] for item in module["symbols"])
        modules.append(module)

    return {
        "modules": modules,
        "summary": {
            "files": len(modules),
            "supported_files": sum(item["status"] == "completed" for item in modules),
            "symbols": total,
            "documented_symbols": documented,
            "undocumented_symbols": total - documented,
            "coverage_percent": round(documented * 100 / total, 2) if total else None,
            "limited": limited or any(item["status"] == "limited" for item in modules),
        },
        "method": "static_python_ast",
        "ai_calls": 0,
    }
