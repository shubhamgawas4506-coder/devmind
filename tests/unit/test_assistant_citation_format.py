import pytest

from backend.ai.retrieval.citations import validate_generated_citations
from backend.services.assistant_cloud_service import normalize_answer_citations


@pytest.mark.parametrize(
    "original, expected",
    [
        ("Answer [S1]", "Answer [S1]"),
        ("Answer [S1, S2]", "Answer [S1] [S2]"),
        ("Answer [S1; S2]", "Answer [S1] [S2]"),
        ("Answer [s1, s2]", "Answer [S1] [S2]"),
    ],
)
def test_normalization(original, expected):
    assert normalize_answer_citations(original) == expected


def test_unknown_reference_rejected():
    answer = normalize_answer_citations("Answer [S1, S99]")
    result = validate_generated_citations(answer, ["S1", "S2"])
    assert result["status"] == "unsupported_citations"


def test_missing_reference_rejected():
    result = validate_generated_citations("Answer", ["S1"])
    assert result["status"] == "missing_citations"


def test_valid_grouped_references():
    answer = normalize_answer_citations("Answer [S1, S2]")
    result = validate_generated_citations(answer, ["S1", "S2"])
    assert result["status"] == "references_valid"
