"""Bounded, deterministic Python security and code smell analysis."""

import ast
import re
from dataclasses import dataclass, field

from backend.analysis.python_analyzer import analyze_python

MAX_FINDINGS = 2000


@dataclass(frozen=True)
class Finding:
    rule_id: str
    category: str
    severity: str
    confidence: str
    line: int
    end_line: int
    message: str
    remediation: str
    cwe: str | None = None


@dataclass
class SecurityAnalysis:
    status: str
    findings: list[Finding] = field(default_factory=list)
    truncated: bool = False


RULES = {
    "SEC001": (
        "security",
        "high",
        "medium",
        "Potentially unsafe eval call",
        "Avoid evaluating untrusted expressions.",
        "CWE-95",
    ),
    "SEC002": (
        "security",
        "high",
        "medium",
        "Potentially unsafe exec call",
        "Replace dynamic execution with explicit logic.",
        "CWE-95",
    ),
    "SEC003": (
        "security",
        "high",
        "medium",
        "Unsafe deserialization candidate",
        "Use a safe serialization format for untrusted data.",
        "CWE-502",
    ),
    "SEC004": (
        "security",
        "high",
        "medium",
        "Potentially unsafe YAML loader",
        "Use yaml.safe_load for untrusted YAML.",
        "CWE-502",
    ),
    "SEC005": (
        "security",
        "high",
        "medium",
        "Subprocess uses shell execution",
        "Use argument lists and shell=False.",
        "CWE-78",
    ),
    "SEC006": (
        "security",
        "high",
        "medium",
        "Operating system shell execution",
        "Use subprocess with explicit argument lists.",
        "CWE-78",
    ),
    "SEC007": (
        "security",
        "high",
        "medium",
        "SQL statement constructed dynamically",
        "Use parameterized queries.",
        "CWE-89",
    ),
    "SEC008": (
        "security",
        "high",
        "high",
        "TLS certificate verification disabled",
        "Enable certificate verification.",
        "CWE-295",
    ),
    "SEC009": (
        "security",
        "high",
        "medium",
        "Potential hardcoded credential",
        "Load credentials from a secure secret store.",
        "CWE-798",
    ),
    "SEC010": (
        "security",
        "medium",
        "medium",
        "Weak cryptographic hash candidate",
        "Use a suitable modern hash for security operations.",
        "CWE-328",
    ),
    "SEC011": (
        "security",
        "medium",
        "medium",
        "Noncryptographic random generator in sensitive context",
        "Use the secrets module for security tokens.",
        "CWE-338",
    ),
    "SEC012": (
        "security",
        "medium",
        "high",
        "Unsafe temporary filename generation",
        "Use tempfile.NamedTemporaryFile or mkstemp.",
        "CWE-377",
    ),
    "SEC013": (
        "security",
        "medium",
        "medium",
        "Application debug mode enabled",
        "Disable debug mode in production.",
        "CWE-489",
    ),
    "QLT001": (
        "quality",
        "low",
        "high",
        "Broad exception handler",
        "Catch specific expected exception types.",
        None,
    ),
    "QLT002": (
        "quality",
        "low",
        "high",
        "Bare exception handler",
        "Specify the exception types to handle.",
        None,
    ),
    "QLT003": (
        "quality",
        "low",
        "high",
        "Exception is silently ignored",
        "Handle or safely report the exception.",
        None,
    ),
    "QLT004": (
        "quality",
        "medium",
        "high",
        "Mutable function default argument",
        "Use None and initialize the value inside the function.",
        None,
    ),
    "QLT005": (
        "quality",
        "low",
        "high",
        "Wildcard import",
        "Import required names explicitly.",
        None,
    ),
}


SENSITIVE_NAME = re.compile(
    r"(?:^|_)(?:password|passwd|secret|token|api_key|"
    r"access_key|private_key|client_secret)(?:$|_)",
    re.IGNORECASE,
)


PLACEHOLDERS = {
    "password",
    "changeme",
    "example",
    "placeholder",
    "your_api_key",
    "your_token",
    "your_password",
    "dummy",
    "test",
}


def dotted_name(node):
    parts = []

    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value

    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))

    return ""


def literal_value(node):
    if isinstance(node, ast.Constant):
        return node.value

    return None


def keyword_value(node, name):
    for keyword in node.keywords:
        if keyword.arg == name:
            return literal_value(keyword.value)

    return None


def collect_aliases(tree):
    candidates = {}

    for node in tree.body:
        if isinstance(node, ast.Import):
            for item in node.names:
                name = item.asname or item.name.split(".")[0]
                target = item.name if item.asname else item.name.split(".")[0]

                candidates.setdefault(name, set()).add(target)

        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            if not node.module:
                continue

            for item in node.names:
                if item.name == "*":
                    continue

                name = item.asname or item.name

                candidates.setdefault(name, set()).add(f"{node.module}.{item.name}")

    rebound = {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del))
    }

    rebound.update(node.arg for node in ast.walk(tree) if isinstance(node, ast.arg))

    rebound.update(
        node.name
        for node in ast.walk(tree)
        if isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
            ),
        )
    )

    return {
        name: next(iter(targets))
        for name, targets in candidates.items()
        if len(targets) == 1 and name not in rebound
    }


class SecurityVisitor(ast.NodeVisitor):
    def __init__(self, result, aliases):
        self.result = result
        self.aliases = aliases
        self.seen = set()

    def resolve(self, node):
        name = dotted_name(node)

        if not name:
            return ""

        first, separator, remainder = name.partition(".")

        resolved = self.aliases.get(first, first)

        return resolved + separator + remainder if separator else resolved

    def emit(self, rule_id, node):
        line = getattr(node, "lineno", 1)
        end_line = getattr(node, "end_lineno", line) or line

        key = (
            rule_id,
            line,
            getattr(node, "col_offset", 0),
        )

        if key in self.seen:
            return

        if len(self.result.findings) >= MAX_FINDINGS:
            self.result.truncated = True
            return

        self.seen.add(key)

        (
            category,
            severity,
            confidence,
            message,
            remediation,
            cwe,
        ) = RULES[rule_id]

        self.result.findings.append(
            Finding(
                rule_id=rule_id,
                category=category,
                severity=severity,
                confidence=confidence,
                line=line,
                end_line=end_line,
                message=message,
                remediation=remediation,
                cwe=cwe,
            )
        )

    def visit_Call(self, node):
        name = self.resolve(node.func)

        if name in {"eval", "builtins.eval"}:
            self.emit("SEC001", node)

        if name in {"exec", "builtins.exec"}:
            self.emit("SEC002", node)

        if name in {
            "pickle.load",
            "pickle.loads",
            "_pickle.load",
            "_pickle.loads",
            "dill.load",
            "dill.loads",
            "joblib.load",
        }:
            self.emit("SEC003", node)

        if name in {
            "yaml.unsafe_load",
            "yaml.unsafe_load_all",
        }:
            self.emit("SEC004", node)

        if name in {"yaml.load", "yaml.load_all"}:
            loader = next(
                (keyword.value for keyword in node.keywords if keyword.arg == "Loader"),
                None,
            )

            if loader is None and len(node.args) >= 2:
                loader = node.args[1]

            if self.resolve(loader) not in {
                "yaml.SafeLoader",
                "yaml.CSafeLoader",
            }:
                self.emit("SEC004", node)

        if (
            name
            in {
                "subprocess.run",
                "subprocess.Popen",
                "subprocess.call",
                "subprocess.check_call",
                "subprocess.check_output",
            }
            and keyword_value(node, "shell") is True
        ):
            self.emit("SEC005", node)

        if name in {"os.system", "os.popen"}:
            self.emit("SEC006", node)

        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr in {"execute", "executemany"}
            and node.args
        ):
            query = node.args[0]

            dynamic = (
                isinstance(query, ast.JoinedStr)
                or isinstance(query, ast.BinOp)
                and isinstance(query.op, (ast.Add, ast.Mod))
                or isinstance(query, ast.Call)
                and isinstance(query.func, ast.Attribute)
                and query.func.attr == "format"
            )

            if dynamic:
                self.emit("SEC007", node)

        if (
            name.startswith(("requests.", "httpx."))
            and keyword_value(node, "verify") is False
        ):
            self.emit("SEC008", node)

        if name in {"hashlib.md5", "hashlib.sha1"}:
            if keyword_value(node, "usedforsecurity") is not False:
                self.emit("SEC010", node)

        if name == "hashlib.new" and node.args:
            algorithm = literal_value(node.args[0])

            if (
                isinstance(algorithm, str)
                and algorithm.lower() in {"md5", "sha1"}
                and keyword_value(node, "usedforsecurity") is not False
            ):
                self.emit("SEC010", node)

        if name == "tempfile.mktemp":
            self.emit("SEC012", node)

        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "run"
            and keyword_value(node, "debug") is True
        ):
            self.emit("SEC013", node)

        self.generic_visit(node)

    def check_assignment(self, target, value, node):
        name = dotted_name(target).split(".")[-1]

        if not SENSITIVE_NAME.search(name):
            return

        literal = literal_value(value)

        if (
            isinstance(literal, str)
            and len(literal) >= 8
            and literal.lower() not in PLACEHOLDERS
        ):
            self.emit("SEC009", node)

        if isinstance(value, ast.Call):
            resolved = self.resolve(value.func)

            if resolved in {
                "random.random",
                "random.randint",
                "random.randrange",
                "random.choice",
                "random.choices",
                "random.getrandbits",
                "random.randbytes",
                "random.uniform",
            }:
                self.emit("SEC011", node)

    def visit_Assign(self, node):
        for target in node.targets:
            self.check_assignment(target, node.value, node)

        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        self.check_assignment(node.target, node.value, node)

        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        if node.type is None:
            self.emit("QLT002", node)

        else:
            types = node.type.elts if isinstance(node.type, ast.Tuple) else [node.type]

            if any(
                self.resolve(item)
                in {
                    "Exception",
                    "BaseException",
                    "builtins.Exception",
                    "builtins.BaseException",
                }
                for item in types
            ):
                self.emit("QLT001", node)

        if node.body and all(
            isinstance(statement, ast.Pass)
            or isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and statement.value.value is Ellipsis
            for statement in node.body
        ):
            self.emit("QLT003", node)

        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        defaults = [
            *node.args.defaults,
            *node.args.kw_defaults,
        ]

        for default in defaults:
            if isinstance(
                default,
                (
                    ast.List,
                    ast.Dict,
                    ast.Set,
                    ast.ListComp,
                    ast.DictComp,
                    ast.SetComp,
                ),
            ) or (
                isinstance(default, ast.Call)
                and self.resolve(default.func)
                in {
                    "list",
                    "dict",
                    "set",
                    "bytearray",
                    "builtins.list",
                    "builtins.dict",
                    "builtins.set",
                    "builtins.bytearray",
                }
            ):
                self.emit("QLT004", default)

        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ImportFrom(self, node):
        if any(item.name == "*" for item in node.names):
            self.emit("QLT005", node)

        self.generic_visit(node)


def analyze_security(source: str) -> SecurityAnalysis:
    analysis = analyze_python(source)

    result = SecurityAnalysis(status=analysis.status)

    if analysis.status != "completed":
        return result

    try:
        tree = ast.parse(source)
        aliases = collect_aliases(tree)
        SecurityVisitor(result, aliases).visit(tree)

    except (
        RecursionError,
        SyntaxError,
        ValueError,
        OverflowError,
    ):
        return SecurityAnalysis(status="unsupported_source")

    result.findings.sort(
        key=lambda item: (
            item.line,
            item.rule_id,
            item.end_line,
        )
    )

    return result
