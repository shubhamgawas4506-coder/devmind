from backend.analysis.orchestrator import analyze_repository
from backend.analysis.symbol_graph import analyze_symbols


def graph(sources, root=""):
    return analyze_symbols(sources, root)


def pairs(result):
    return {(edge["source"], edge["target"]) for edge in result["edges"]}


def test_cross_file_call():
    result = graph(
        {
            "helper.py": "def verify(): pass",
            "main.py": "from helper import verify\ndef run(): verify()",
        }
    )

    assert ("main.run", "helper.verify") in pairs(result)


def test_import_alias():
    result = graph(
        {
            "helper.py": "def verify(): pass",
            "main.py": "from helper import verify as check\ndef run(): check()",
        }
    )

    assert ("main.run", "helper.verify") in pairs(result)


def test_module_alias():
    result = graph(
        {
            "helper.py": "def verify(): pass",
            "main.py": "import helper as h\ndef run(): h.verify()",
        }
    )

    assert ("main.run", "helper.verify") in pairs(result)


def test_relative_import():
    result = graph(
        {
            "pkg/helper.py": "def verify(): pass",
            "pkg/main.py": "from .helper import verify\ndef run(): verify()",
        }
    )

    assert ("pkg.main.run", "pkg.helper.verify") in pairs(result)


def test_source_root():
    result = graph(
        {
            "src/pkg/helper.py": "def verify(): pass",
            "src/pkg/main.py": "from .helper import verify\ndef run(): verify()",
        },
        "src",
    )

    assert ("pkg.main.run", "pkg.helper.verify") in pairs(result)


def test_same_file_call():
    result = graph(
        {
            "main.py": "def helper(): pass\ndef run(): helper()",
        }
    )

    assert ("main.run", "main.helper") in pairs(result)


def test_class_method():
    result = graph(
        {
            "main.py": (
                "class Service:\n"
                "    def verify(self): pass\n"
                "    def run(self): self.verify()"
            ),
        }
    )

    assert ("main.Service.run", "main.Service.verify") in pairs(result)


def test_class_construction():
    result = graph(
        {
            "main.py": "class Service: pass\ndef run(): Service()",
        }
    )

    assert result["edges"][0]["relationship"] == "constructs"


def test_cross_file_inheritance():
    result = graph(
        {
            "base.py": "class Base: pass",
            "main.py": "from base import Base\nclass Child(Base): pass",
        }
    )

    assert ("main.Child", "base.Base") in pairs(result)
    assert result["edges"][0]["relationship"] == "inherits"


def test_same_file_inheritance():
    result = graph(
        {
            "main.py": "class Base: pass\nclass Child(Base): pass",
        }
    )

    assert ("main.Child", "main.Base") in pairs(result)


def test_parameter_shadowing():
    result = graph(
        {
            "helper.py": "def verify(): pass",
            "main.py": "from helper import verify\ndef run(verify): verify()",
        }
    )

    assert not result["edges"]


def test_module_shadowing():
    result = graph(
        {
            "helper.py": "def verify(): pass",
            "main.py": (
                "from helper import verify\nverify = external\ndef run(): verify()"
            ),
        }
    )

    assert not result["edges"]


def test_duplicate_symbol():
    result = graph(
        {
            "main.py": ("def helper(): pass\ndef helper(): pass\ndef run(): helper()"),
        }
    )

    assert not result["edges"]


def test_unknown_external():
    result = graph(
        {
            "main.py": "def run(): external.verify()",
        }
    )

    assert not result["edges"]
    assert result["unresolved_calls"] == 1


def test_invalid_source():
    result = graph({"main.py": "def broken("})

    assert result["status"] == "partial"
    assert result["skipped_files"] == 1


def test_ambiguous_module():
    result = graph(
        {
            "pkg.py": "def verify(): pass",
            "pkg/__init__.py": "def verify(): pass",
            "main.py": "from pkg import verify\ndef run(): verify()",
        }
    )

    assert not result["edges"]
    assert result["status"] == "partial"


def test_call_provenance():
    result = graph(
        {
            "helper.py": "def verify(): pass",
            "main.py": "from helper import verify\ndef run(): verify()",
        }
    )

    edge = result["edges"][0]

    assert edge["source_path"] == "main.py"
    assert edge["target_path"] == "helper.py"
    assert edge["line"] == 2
    assert edge["confidence"] == "static_candidate"


def test_deterministic_graph():
    sources = {
        "helper.py": "def verify(): pass",
        "main.py": "from helper import verify\ndef run(): verify()",
    }

    assert graph(sources) == graph(dict(reversed(list(sources.items()))))


def test_wildcard_import():
    result = graph(
        {
            "main.py": (
                "def helper(): pass\nfrom external import *\ndef run(): helper()"
            ),
        }
    )

    assert not result["edges"]


def test_report_integration():
    result = analyze_repository(
        {
            "helper.py": "def verify(): pass",
            "main.py": "from helper import verify\ndef run(): verify()",
        }
    )

    assert result["summary"]["symbol_edges"] == 1

    assert ("main.run", "helper.verify") in pairs(result["symbol_graph"])
