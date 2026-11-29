"""Bounded advisory lookup for explicitly pinned dependencies."""

import json
import re
from urllib.request import (
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

MAX_PACKAGES = 50
MAX_RESPONSE = 1024 * 1024

PIN = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9_.-]{0,127})"
    r"\s*==\s*([0-9][A-Za-z0-9.+!-]{0,79})$"
)

NPM_NAME = re.compile(r"^(?:@[a-z0-9_.-]+/)?[a-z0-9_.-]+$")

NPM_VERSION = re.compile(r"^\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?$")


def collect_dependencies(sources):
    found = {}
    skipped = 0

    def add(ecosystem, name, version, path):
        key = (ecosystem, name, version)
        found.setdefault(
            key,
            {
                "ecosystem": ecosystem,
                "name": name,
                "version": version,
                "path": path,
            },
        )

    for path, content in sorted(sources.items()):
        filename = path.rsplit("/", 1)[-1]

        if filename.startswith("requirements") and filename.endswith(".txt"):
            for raw in content.splitlines():
                line = raw.split("#", 1)[0].strip()

                if not line:
                    continue

                match = PIN.fullmatch(line)

                if match:
                    add("PyPI", *match.groups(), path)
                else:
                    skipped += 1

        elif filename == "package-lock.json":
            try:
                data = json.loads(content)
                packages = data.get("packages", {})

                if not isinstance(packages, dict):
                    skipped += 1
                    continue

                for location, item in packages.items():
                    if "node_modules/" not in location or not isinstance(item, dict):
                        continue

                    name = location.rsplit("node_modules/", 1)[-1]
                    version = item.get("version", "")

                    if (
                        len(name) <= 214
                        and NPM_NAME.fullmatch(name)
                        and isinstance(version, str)
                        and NPM_VERSION.fullmatch(version)
                    ):
                        add("npm", name, version, path)
                    else:
                        skipped += 1

            except (ValueError, TypeError, AttributeError, RecursionError):
                skipped += 1

    items = list(found.values())

    return items[:MAX_PACKAGES], skipped, len(items) > MAX_PACKAGES


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def query_osv(packages):
    if not packages:
        return []

    body = json.dumps(
        {
            "queries": [
                {
                    "package": {
                        "ecosystem": item["ecosystem"],
                        "name": item["name"],
                    },
                    "version": item["version"],
                }
                for item in packages
            ]
        }
    ).encode("utf-8")

    request = Request(
        "https://api.osv.dev/v1/querybatch",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept-Encoding": "identity",
        },
        method="POST",
    )

    opener = build_opener(ProxyHandler({}), NoRedirect())

    with opener.open(request, timeout=15) as response:
        raw = response.read(MAX_RESPONSE + 1)

    if len(raw) > MAX_RESPONSE:
        raise ValueError("Advisory response too large")

    data = json.loads(raw)
    results = data.get("results")

    if not isinstance(results, list) or len(results) != len(packages):
        raise ValueError("Invalid advisory response")

    output = []

    for package, result in zip(packages, results, strict=True):
        if not isinstance(result, dict):
            raise ValueError("Invalid advisory result")

        vulnerabilities = result.get("vulns", [])

        if not isinstance(vulnerabilities, list):
            raise ValueError("Invalid advisory list")

        ids = []

        for item in vulnerabilities:
            identifier = item.get("id") if isinstance(item, dict) else None

            if isinstance(identifier, str) and re.fullmatch(
                r"[A-Za-z0-9_.-]{1,150}", identifier
            ):
                ids.append(identifier)
            else:
                raise ValueError("Invalid advisory identifier")

        output.append(
            {
                **package,
                "advisories": sorted(set(ids)),
                "pagination_required": bool(result.get("next_page_token")),
            }
        )

    return output
