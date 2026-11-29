from collections import Counter
from dataclasses import dataclass
from math import log

from backend.ai.retrieval.evidence_policy import evidence_multiplier
from backend.ai.retrieval.lite import tokens
from backend.ai.retrieval.symbol_policy import (
    balanced_comparison_order,
    document_matches,
    symbol_match,
)

MAX_RESULTS = 5
MAX_DOCUMENTS = 6000
MAX_QUERY_TERMS = 32

K1 = 1.2
B = 0.75


@dataclass(frozen=True, slots=True)
class SearchDocument:
    chunk_id: str
    path: str
    symbol: str
    kind: str
    start_line: int
    end_line: int
    content: str


def normalize(text):
    return " ".join(tokens(text))


def overlaps(first, second):
    if first.path != second.path:
        return False

    intersection = max(
        0,
        min(first.end_line, second.end_line)
        - max(first.start_line, second.start_line)
        + 1,
    )

    shorter = min(
        first.end_line - first.start_line + 1,
        second.end_line - second.start_line + 1,
    )

    return shorter > 0 and intersection / shorter >= 0.65


def search(question, documents, limit=MAX_RESULTS):
    limit = max(1, min(limit, 20))

    query = tuple(dict.fromkeys(tokens(question)))[:MAX_QUERY_TERMS]

    if not query:
        return []

    query_set = set(query)

    corpus = []
    frequencies = Counter()
    total_length = 0

    for document in documents:
        if len(corpus) >= MAX_DOCUMENTS:
            break

        if not document_matches(question, document):
            continue

        content_words = tokens(document.content)
        path_words = tokens(document.path)
        symbol_words = tokens(document.symbol)

        weighted = content_words + path_words * 2 + symbol_words * 3

        length = len(weighted)

        if not length:
            continue

        counts = Counter(word for word in weighted if word in query_set)

        frequencies.update(counts.keys())

        total_length += length

        corpus.append((document, counts, length))

    if not corpus:
        return []

    count = len(corpus)
    average = total_length / count

    ranked = []

    normalized_question = normalize(question)

    for document, counts, length in corpus:
        if not counts:
            continue

        score = 0.0

        for term in query:
            frequency = counts[term]

            if not frequency:
                continue

            df = frequencies[term]

            idf = log(1 + (count - df + 0.5) / (df + 0.5))

            denominator = frequency + K1 * (1 - B + B * length / average)

            score += idf * frequency * (K1 + 1) / denominator

        symbol = normalize(document.symbol)

        if symbol and (" " + symbol + " " in " " + normalized_question + " "):
            score *= 1.35

        if document.kind in {
            "function",
            "method",
            "async_function",
            "async_method",
        }:
            score *= 1.08

        score *= evidence_multiplier(
            question,
            {"kind": document.kind, "path": document.path},
        )

        parts = document.path.lower().replace(chr(92), "/").split("/")
        filename = parts[-1]

        test_file = (
            any(part in {"test", "tests", "__tests__"} for part in parts)
            or filename.startswith("test_")
            or filename.endswith("_test.py")
        )

        if test_file and not any(
            word in query_set
            for word in ("test", "tests", "testing", "pytest", "coverage")
        ):
            score *= 0.70

        if score > 0:
            ranked.append((score, document))

    ranked.sort(
        key=lambda item: (
            not symbol_match(question, item[1].symbol),
            -item[0],
            item[1].path,
            item[1].start_line,
            item[1].chunk_id,
        )
    )

    ranked = balanced_comparison_order(
        question,
        ranked,
        lambda item: item[1].symbol,
    )

    selected = []
    results = []

    for score, document in ranked:
        if any(overlaps(document, previous) for previous in selected):
            continue

        excerpt = document.content[:2400]

        end_line = min(
            document.end_line,
            document.start_line + excerpt.count("\n"),
        )

        selected.append(document)

        results.append(
            {
                "chunk_id": document.chunk_id,
                "path": document.path,
                "symbol": document.symbol,
                "kind": document.kind,
                "start_line": document.start_line,
                "end_line": end_line,
                "excerpt": excerpt,
                "score": round(score, 4),
            }
        )

        if len(results) >= limit:
            break

    return results
