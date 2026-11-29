"""Deterministic Python code metrics and maintainability indicators."""

import ast
import io
import tokenize
from dataclasses import dataclass, field

from backend.analysis.python_analyzer import analyze_python


@dataclass(frozen=True)
class FunctionMetrics:
    name: str
    line: int
    end_line: int
    length: int
    parameters: int
    complexity: int
    nesting_depth: int
    documented: bool


@dataclass(frozen=True)
class QualityIndicator:
    code: str
    severity: str
    message: str
    line: int
    measured: int
    threshold: int


@dataclass
class CodeMetrics:
    status: str
    total_lines: int
    code_lines: int = 0
    comment_lines: int = 0
    blank_lines: int = 0
    comment_density: float | None = None
    functions: int = 0
    classes: int = 0
    average_complexity: float | None = None
    maximum_complexity: int | None = None
    documentation_coverage: float | None = None
    function_metrics: list[FunctionMetrics] = field(default_factory=list)
    indicators: list[QualityIndicator] = field(default_factory=list)


class NestingVisitor(ast.NodeVisitor):
    def __init__(self):
        self.depth = 0
        self.maximum = 0

    def nested(self, node):
        self.depth += 1
        self.maximum = max(self.maximum, self.depth)
        self.generic_visit(node)
        self.depth -= 1

    visit_If = nested
    visit_For = nested
    visit_AsyncFor = nested
    visit_While = nested
    visit_Try = nested
    visit_TryStar = nested
    visit_With = nested
    visit_AsyncWith = nested
    visit_Match = nested

    def visit_FunctionDef(self, node):
        pass

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef


def nesting_depth(node):
    visitor = NestingVisitor()

    for statement in node.body:
        visitor.visit(statement)

    return visitor.maximum


def parameter_count(node):
    args = node.args

    return (
        len(args.posonlyargs)
        + len(args.args)
        + len(args.kwonlyargs)
        + int(args.vararg is not None)
        + int(args.kwarg is not None)
    )


def line_metrics(source):
    lines = source.splitlines()
    comments = set()
    code = set()

    ignored = {
        tokenize.ENCODING,
        tokenize.ENDMARKER,
        tokenize.NEWLINE,
        tokenize.NL,
        tokenize.INDENT,
        tokenize.DEDENT,
    }

    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            comments.add(token.start[0])
        elif token.type not in ignored:
            code.update(range(token.start[0], token.end[0] + 1))

    blank = sum(not line.strip() for line in lines)

    code = {
        index for index in code if 1 <= index <= len(lines) and lines[index - 1].strip()
    }

    return len(code), len(comments), blank


def build_indicators(metric):
    indicators = []

    checks = [
        (
            "HIGH_COMPLEXITY",
            metric.complexity,
            10,
            "Function has high cyclomatic complexity",
        ),
        (
            "LONG_FUNCTION",
            metric.length,
            50,
            "Function exceeds recommended length",
        ),
        (
            "TOO_MANY_PARAMETERS",
            metric.parameters,
            5,
            "Function has many parameters",
        ),
        (
            "DEEP_NESTING",
            metric.nesting_depth,
            3,
            "Function contains deeply nested logic",
        ),
    ]

    for code, measured, threshold, message in checks:
        if measured > threshold:
            indicators.append(
                QualityIndicator(
                    code=code,
                    severity="medium",
                    message=message,
                    line=metric.line,
                    measured=measured,
                    threshold=threshold,
                )
            )

    return indicators


def analyze_code_metrics(source: str) -> CodeMetrics:
    analysis = analyze_python(source)

    result = CodeMetrics(
        status=analysis.status,
        total_lines=analysis.lines,
    )

    if analysis.status != "completed":
        return result

    try:
        (
            result.code_lines,
            result.comment_lines,
            result.blank_lines,
        ) = line_metrics(source)

        tree = ast.parse(source)

        nodes = [
            node
            for node in ast.walk(tree)
            if isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef),
            )
        ]

        symbols = {
            (symbol.line, symbol.name): symbol
            for symbol in analysis.symbols
            if symbol.complexity is not None
        }

        for node in sorted(nodes, key=lambda n: n.lineno):
            symbol = symbols[(node.lineno, node.name)]

            metric = FunctionMetrics(
                name=symbol.qualified_name,
                line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                length=((node.end_lineno or node.lineno) - node.lineno + 1),
                parameters=parameter_count(node),
                complexity=symbol.complexity,
                nesting_depth=nesting_depth(node),
                documented=ast.get_docstring(node) is not None,
            )

            result.function_metrics.append(metric)
            result.indicators.extend(build_indicators(metric))

    except (
        tokenize.TokenError,
        SyntaxError,
        RecursionError,
        ValueError,
        OverflowError,
    ):
        return CodeMetrics(
            status="unsupported_source",
            total_lines=analysis.lines,
        )

    result.functions = analysis.functions
    result.classes = analysis.classes

    nonblank = result.total_lines - result.blank_lines

    if nonblank:
        result.comment_density = round(
            100 * result.comment_lines / nonblank,
            2,
        )

    if result.function_metrics:
        count = len(result.function_metrics)

        complexities = [metric.complexity for metric in result.function_metrics]

        result.average_complexity = round(
            sum(complexities) / count,
            2,
        )

        result.maximum_complexity = max(complexities)

        documented = sum(metric.documented for metric in result.function_metrics)

        result.documentation_coverage = round(
            100 * documented / count,
            2,
        )

    return result
