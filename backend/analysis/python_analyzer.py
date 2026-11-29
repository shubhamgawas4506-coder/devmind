"""Deterministic Python source analysis without executing code."""

import ast
from dataclasses import dataclass, field

MAX_ANALYSIS_BYTES = 512 * 1024
MAX_AST_NODES = 100_000


@dataclass(frozen=True)
class Symbol:
    name: str
    qualified_name: str
    kind: str
    line: int
    end_line: int
    complexity: int | None = None


@dataclass(frozen=True)
class ImportReference:
    module: str
    name: str | None
    alias: str | None
    level: int
    line: int


@dataclass
class PythonAnalysis:
    status: str
    lines: int
    functions: int = 0
    classes: int = 0
    async_functions: int = 0
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[ImportReference] = field(default_factory=list)
    syntax_error: dict | None = None


class ComplexityVisitor(ast.NodeVisitor):
    """Calculate approximate cyclomatic complexity."""

    def __init__(self):
        self.score = 1

    def visit_If(self, node):
        self.score += 1
        self.generic_visit(node)

    def visit_IfExp(self, node):
        self.score += 1
        self.generic_visit(node)

    def visit_For(self, node):
        self.score += 1
        self.generic_visit(node)

    visit_AsyncFor = visit_For
    visit_While = visit_For

    def visit_BoolOp(self, node):
        self.score += max(0, len(node.values) - 1)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        self.score += 1
        self.generic_visit(node)

    def visit_comprehension(self, node):
        self.score += 1 + len(node.ifs)
        self.generic_visit(node)

    def visit_Match(self, node):
        for case in node.cases:
            wildcard = (
                isinstance(case.pattern, ast.MatchAs)
                and case.pattern.pattern is None
                and case.guard is None
            )
            if not wildcard:
                self.score += 1
            if case.guard is not None:
                self.score += 1

        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        # Nested functions are measured separately.
        pass

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef


def function_complexity(node):
    visitor = ComplexityVisitor()

    for statement in node.body:
        visitor.visit(statement)

    return visitor.score


class SymbolVisitor(ast.NodeVisitor):
    def __init__(self, result):
        self.result = result
        self.scope = []

    def qualified(self, name):
        return ".".join([*self.scope, name])

    def visit_ClassDef(self, node):
        self.result.classes += 1

        self.result.symbols.append(
            Symbol(
                name=node.name,
                qualified_name=self.qualified(node.name),
                kind="class",
                line=node.lineno,
                end_line=node.end_lineno or node.lineno,
            )
        )

        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node):
        self.result.functions += 1

        is_async = isinstance(node, ast.AsyncFunctionDef)

        if is_async:
            self.result.async_functions += 1

        self.result.symbols.append(
            Symbol(
                name=node.name,
                qualified_name=self.qualified(node.name),
                kind="async_function" if is_async else "function",
                line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                complexity=function_complexity(node),
            )
        )

        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Import(self, node):
        for item in node.names:
            self.result.imports.append(
                ImportReference(
                    module=item.name,
                    name=None,
                    alias=item.asname,
                    level=0,
                    line=node.lineno,
                )
            )

    def visit_ImportFrom(self, node):
        for item in node.names:
            self.result.imports.append(
                ImportReference(
                    module=node.module or "",
                    name=item.name,
                    alias=item.asname,
                    level=node.level,
                    line=node.lineno,
                )
            )


def analyze_python(source: str) -> PythonAnalysis:
    result = PythonAnalysis(
        status="completed",
        lines=len(source.splitlines()),
    )

    if len(source.encode("utf-8")) > MAX_ANALYSIS_BYTES:
        result.status = "limit_exceeded"
        return result

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        result.status = "syntax_error"
        result.syntax_error = {
            "line": exc.lineno,
            "column": exc.offset,
            "message": "Invalid Python syntax",
        }
        return result
    except (RecursionError, ValueError, OverflowError):
        result.status = "unsupported_source"
        return result

    for count, _ in enumerate(ast.walk(tree), start=1):
        if count > MAX_AST_NODES:
            result.status = "limit_exceeded"
            return result

    try:
        SymbolVisitor(result).visit(tree)
    except RecursionError:
        return PythonAnalysis(
            status="limit_exceeded",
            lines=result.lines,
        )

    return result
