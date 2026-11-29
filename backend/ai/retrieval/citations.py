"""Deterministic source-reference and citation validation."""

import re
from hashlib import sha256

CITATION_PATTERN = re.compile(r"\[S([0-9]+)\]", re.IGNORECASE)

SOURCE_GROUPS = (
    "sources",
    "symbol_context",
    "dependency_context",
)

MAX_CITATIONS = 8


def valid_range(start, end, line_count):
    return type(start) is int and type(end) is int and 1 <= start <= end <= line_count


def normalize_source(content):
    return content.replace("\r\n", "\n").replace("\r", "\n")


def verify_excerpt(item, content):
    if not isinstance(content, str):
        return False

    excerpt = item.get("excerpt")

    if not isinstance(excerpt, str) or not excerpt.strip():
        return False

    lines = normalize_source(content).split("\n")
    start = item.get("start_line")
    end = item.get("end_line")

    if not valid_range(start, end, len(lines)):
        return False

    expected = "\n".join(lines[start - 1 : end])
    excerpt = normalize_source(excerpt)

    return expected.startswith(excerpt)


def source_fingerprint(content):
    return sha256(content.encode("utf-8")).hexdigest()


def relationship_location(item, group):
    if group == "symbol_context":
        return item.get("evidence_path"), item.get("evidence_line")

    if group == "dependency_context":
        path = (
            item.get("related_to")
            if item.get("relationship") == "imports"
            else item.get("path")
        )

        return path, item.get("import_line")

    return None, None


def verify_location(path, line, files):
    content = files.get(path)

    if not isinstance(content, str):
        return False

    return valid_range(
        line,
        line,
        len(normalize_source(content).split("\n")),
    )


def attach_citations(result, files):
    """Verify retrieved excerpts against repository source text."""

    output = dict(result)
    citations = []
    rejected = 0

    for group in SOURCE_GROUPS:
        verified = []

        for item in result.get(group, []):
            path = item.get("path")
            content = files.get(path)

            if len(citations) >= MAX_CITATIONS or not verify_excerpt(item, content):
                rejected += 1
                continue

            citation_id = f"S{len(citations) + 1}"

            source = {
                **item,
                "citation_id": citation_id,
                "source_verified": True,
                "source_fingerprint": source_fingerprint(content),
            }

            citation = {
                "id": citation_id,
                "path": path,
                "start_line": item["start_line"],
                "end_line": item["end_line"],
                "symbol": item.get("symbol", ""),
                "group": group,
                "source_verified": True,
                "source_fingerprint": source["source_fingerprint"],
            }

            if group != "sources":
                evidence_path, evidence_line = relationship_location(item, group)

                location_verified = verify_location(
                    evidence_path,
                    evidence_line,
                    files,
                )

                if not location_verified:
                    rejected += 1
                    continue

                source["relationship_location_verified"] = True

                citation.update(
                    {
                        "relationship_location_verified": True,
                        "evidence_path": evidence_path,
                        "evidence_line": evidence_line,
                        "relationship": item.get("relationship"),
                    }
                )

            citations.append(citation)
            verified.append(source)

        if group in result or verified:
            output[group] = verified

    output["citations"] = citations
    output["citation_rejected"] = rejected

    output["citation_status"] = (
        "partial"
        if rejected and citations
        else "rejected"
        if rejected
        else "verified"
        if citations
        else "no_sources"
    )

    return output


def validate_generated_citations(answer, allowed_ids):
    """Validate reference membership, not semantic claim truth."""

    allowed = set(allowed_ids)

    references = list(
        dict.fromkeys(
            f"S{match.group(1)}" for match in CITATION_PATTERN.finditer(answer)
        )
    )

    unknown = [reference for reference in references if reference not in allowed]

    if unknown:
        status = "unsupported_citations"
    elif allowed and not references:
        status = "missing_citations"
    elif references:
        status = "references_valid"
    else:
        status = "no_citations"

    return {
        "status": status,
        "references": references,
        "unsupported": unknown,
        "claim_verification": "not_performed",
    }


def prompt_citation_ids(evidence):
    if not evidence:
        return []

    return [
        item["citation_id"]
        for item in evidence.get("sources", [])
        if item.get("citation_id")
    ]


def retained_sources(local, evidence):
    """Expose only source excerpts retained in the actual prompt."""

    output = dict(local)
    sent = {
        item["citation_id"]: item
        for item in evidence.get("sources", [])
        if item.get("citation_id")
    }

    for group in SOURCE_GROUPS:
        if group not in local:
            continue

        output[group] = [
            {
                **item,
                "excerpt": sent[item["citation_id"]]["excerpt"],
                "end_line": sent[item["citation_id"]]["end_line"],
            }
            for item in local[group]
            if item.get("citation_id") in sent
        ]

    output["citations"] = [
        {
            **item,
            "end_line": sent[item["id"]]["end_line"],
        }
        for item in local.get("citations", [])
        if item["id"] in sent
    ]

    output["relevant_findings"] = evidence.get("findings", [])

    return output
