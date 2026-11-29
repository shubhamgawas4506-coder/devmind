from dataclasses import asdict

import pytest

from backend.analysis.security_analyzer import analyze_security


@pytest.mark.parametrize(
    ("source", "rule"),
    [
        ("eval(value)", "SEC001"),
        ("exec(value)", "SEC002"),
        ("import pickle\npickle.loads(data)", "SEC003"),
        ("import yaml\nyaml.load(data)", "SEC004"),
        ("import yaml\nyaml.unsafe_load(data)", "SEC004"),
        (
            "import subprocess\nsubprocess.run(command, shell=True)",
            "SEC005",
        ),
        ("import os\nos.system(command)", "SEC006"),
        (
            'cursor.execute(f"SELECT * FROM users WHERE id={x}")',
            "SEC007",
        ),
        (
            'cursor.execute("SELECT " + value)',
            "SEC007",
        ),
        (
            'cursor.execute("SELECT %s" % value)',
            "SEC007",
        ),
        (
            'cursor.execute("SELECT {}".format(value))',
            "SEC007",
        ),
        (
            "import requests\nrequests.get(url, verify=False)",
            "SEC008",
        ),
        (
            "import httpx\nhttpx.Client(verify=False)",
            "SEC008",
        ),
        ('api_key = "synthetic-test-credential"', "SEC009"),
        ("import hashlib\nhashlib.md5(data)", "SEC010"),
        (
            'import hashlib\nhashlib.new("sha1", data)',
            "SEC010",
        ),
        (
            "import random\nreset_token = random.randint(1, 100)",
            "SEC011",
        ),
        ("import tempfile\ntempfile.mktemp()", "SEC012"),
        ("app.run(debug=True)", "SEC013"),
        (
            "try:\n    run()\nexcept Exception:\n    report()",
            "QLT001",
        ),
        (
            "try:\n    run()\nexcept:\n    report()",
            "QLT002",
        ),
        (
            "try:\n    run()\nexcept ValueError:\n    pass",
            "QLT003",
        ),
        ("def run(items=[]):\n    pass", "QLT004"),
        ("def run(items=dict()):\n    pass", "QLT004"),
        ("from package import *", "QLT005"),
    ],
)
def test_detection_rules(source, rule):
    result = analyze_security(source)

    assert result.status == "completed"
    assert rule in {item.rule_id for item in result.findings}


@pytest.mark.parametrize(
    "source",
    [
        "print('hello')",
        "import yaml\nyaml.safe_load(data)",
        "import yaml\nyaml.load(data, Loader=yaml.SafeLoader)",
        "import yaml\nyaml.load(data, yaml.SafeLoader)",
        "import subprocess\nsubprocess.run(args, shell=False)",
        'cursor.execute("SELECT * FROM users WHERE id=%s", (x,))',
        "import requests\nrequests.get(url, verify=True)",
        "import os\napi_key = os.getenv('API_KEY')",
        'password = "changeme"',
        "import hashlib\nhashlib.sha256(data)",
        "import hashlib\nhashlib.md5(data, usedforsecurity=False)",
        "import secrets\nreset_token = secrets.token_hex(32)",
        "import random\nsample = random.randint(1, 100)",
        "import tempfile\ntempfile.NamedTemporaryFile()",
        "app.run(debug=False)",
        "try:\n    run()\nexcept ValueError:\n    report()",
        "def run(items=None):\n    pass",
        "from package import function",
        'message = "eval(value)"',
        "# exec(value)",
    ],
)
def test_safe_examples(source):
    result = analyze_security(source)

    assert result.status == "completed"
    assert result.findings == []


def test_module_alias():
    result = analyze_security("import subprocess as sp\nsp.run(command, shell=True)")

    assert result.findings[0].rule_id == "SEC005"


def test_import_alias():
    result = analyze_security(
        "from pickle import loads as deserialize\ndeserialize(data)"
    )

    assert result.findings[0].rule_id == "SEC003"


def test_safe_loader_alias():
    result = analyze_security(
        "from yaml import load, SafeLoader\nload(data, Loader=SafeLoader)"
    )

    assert result.findings == []


def test_finding_evidence():
    result = analyze_security("\n\nimport os\nos.system(command)")

    finding = result.findings[0]

    assert finding.line == 4
    assert finding.severity == "high"
    assert finding.cwe == "CWE-78"
    assert finding.remediation


def test_secret_value_not_returned():
    value = "synthetic-private-credential-123456"

    result = analyze_security(f'api_key = "{value}"')

    assert result.findings
    assert value not in str(asdict(result))


def test_syntax_error():
    result = analyze_security("def invalid(")

    assert result.status == "syntax_error"
    assert result.findings == []


def test_source_limit():
    result = analyze_security("#" * (512 * 1024 + 1))

    assert result.status == "limit_exceeded"


def test_source_not_executed():
    result = analyze_security("raise RuntimeError('never execute')")

    assert result.status == "completed"


def test_finding_limit():
    result = analyze_security("eval(value)\n" * 2100)

    assert len(result.findings) == 2000
    assert result.truncated is True


def test_multiple_findings():
    result = analyze_security("try:\n    eval(value)\nexcept Exception:\n    pass")

    assert {item.rule_id for item in result.findings} == {"SEC001", "QLT001", "QLT003"}


def test_annotated_credential():
    result = analyze_security('api_key: str = "synthetic-credential-123"')

    assert result.findings[0].rule_id == "SEC009"


def test_async_mutable_default():
    result = analyze_security("async def run(items=[]):\n    pass")

    assert result.findings[0].rule_id == "QLT004"
