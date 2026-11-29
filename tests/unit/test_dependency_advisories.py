import json

from backend.services.dependency_advisories import (
    collect_dependencies,
    query_osv,
)


def test_pinned_python_dependencies():
    items, skipped, limited = collect_dependencies(
        {"requirements.txt": "requests==2.19.0\nflask>=2\n"}
    )

    assert len(items) == 1
    assert items[0]["name"] == "requests"
    assert items[0]["version"] == "2.19.0"
    assert skipped == 1
    assert not limited


def test_npm_lockfile():
    content = json.dumps(
        {
            "packages": {
                "node_modules/lodash": {"version": "4.17.20"},
                "node_modules/@scope/example": {"version": "1.2.3"},
            }
        }
    )

    items, _, _ = collect_dependencies({"package-lock.json": content})

    assert len(items) == 2
    assert items[0]["ecosystem"] == "npm"


def test_dependency_limit():
    content = "\n".join(f"package{i}==1.0" for i in range(70))
    items, _, limited = collect_dependencies({"requirements.txt": content})

    assert len(items) == 50
    assert limited


def test_empty_lookup():
    assert query_osv([]) == []


def test_malformed_lockfile():
    items, skipped, _ = collect_dependencies({"package-lock.json": "invalid json"})

    assert not items
    assert skipped == 1
