"""Conservative identifier matching for repository retrieval."""

import re

IDENTIFIER = re.compile(r"(?<![\w.])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?![\w.])")


def identifiers(question):
    return set(IDENTIFIER.findall(question))


def symbol_match(question, symbol):
    if not symbol:
        return False

    names = identifiers(question)

    if symbol in names:
        return True

    return any("." in name and name.endswith("." + symbol) for name in names)


def explicit_identifier(question):
    value = question.strip().strip("`")

    if not IDENTIFIER.fullmatch(value):
        return None

    if "." in value or "_" in value:
        return value

    if re.search(r"[a-z][A-Z]", value):
        return value

    return None


def exact_occurrence(value, text):
    return bool(
        re.search(
            r"(?<![\w.])" + re.escape(value) + r"(?!\w)",
            text,
        )
    )


def document_matches(question, document):
    target = explicit_identifier(question)

    if target is None:
        return True

    return (
        symbol_match(target, document.symbol)
        or exact_occurrence(target, document.content)
        or exact_occurrence(target, document.path)
    )


def focus_sources(question, sources):
    exact = [item for item in sources if symbol_match(question, item.get("symbol", ""))]

    return exact or sources


def strict_relationship(question, relationship):
    lower = question.lower()

    if re.search(r"\b(which classes inherit|subclasses of)\b", lower):
        return relationship == "subclass"

    if re.search(r"\b(base class|inherits from)\b", lower):
        return relationship == "base_class"

    if re.search(r"\b(who calls|called by|callers of)\b", lower):
        return relationship in {"caller", "constructor_caller"}

    if re.search(
        r"\b(affected|impact|affect|modify|rename|remove)\b",
        lower,
    ):
        return relationship in {"caller", "constructor_caller", "subclass"}

    if re.search(
        r"\b(what functions does|what does)\b.*\bcall\b",
        lower,
    ):
        return relationship in {"callee", "constructed_class"}

    return True


def filter_audit_findings(question, findings):
    lower = question.lower()

    if not re.search(r"\b(security|vulnerability|vulnerabilities)\b", lower):
        return findings

    return [
        item
        for item in findings
        if str(item.get("category", "")).lower() == "security"
        or str(item.get("rule", "")).startswith("SEC")
    ]


def comparison_targets(question):
    """Extract explicit targets from supported comparison syntax."""
    value = question.strip().rstrip("?.!").strip()

    patterns = (
        r"^compare\s+(.+)$",
        r"^(?:what is the |what's the )?difference between\s+(.+)$",
        r"^(.+\s+(?:vs\.?|versus)\s+.+)$",
    )

    body = None

    for pattern in patterns:
        match = re.fullmatch(pattern, value, re.IGNORECASE)
        if match:
            body = match.group(1)
            break

    if body is None:
        return ()

    parts = re.split(
        r"\s+(?:and|with|to|vs\.?|versus)\s+|\s*,\s*",
        body,
        flags=re.IGNORECASE,
    )

    targets = []

    for part in parts:
        target = part.strip().strip("`").strip()

        if not IDENTIFIER.fullmatch(target):
            return ()

        if target not in targets:
            targets.append(target)

    if not 2 <= len(targets) <= 5:
        return ()

    return tuple(targets)


def balanced_comparison_order(question, ranked, get_symbol):
    """Reserve the best available candidate for each explicit target."""
    targets = comparison_targets(question)

    if not targets:
        return ranked

    reserved = []
    used = set()

    # Allocate evidence in rounds rather than allowing one
    # comparison target to dominate all remaining positions.
    while True:
        added = False

        for target in targets:
            for index, item in enumerate(ranked):
                if index in used:
                    continue

                if symbol_match(target, get_symbol(item)):
                    reserved.append(item)
                    used.add(index)
                    added = True
                    break

        if not added:
            break

    remaining = [item for index, item in enumerate(ranked) if index not in used]

    return reserved + remaining
