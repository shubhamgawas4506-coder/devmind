"""Curated regression cases for the imported itsdangerous repository."""

from backend.ai.retrieval.evaluation import EvaluationCase

DATASET_VERSION = "itsdangerous-v1"

ITSDANGEROUS_CASES = (
    EvaluationCase(
        "signature_explanation",
        "How does Signer.get_signature work?",
        ("Signer.get_signature",),
        "Signer.get_signature",
        expected_relationships=("callee",),
    ),
    EvaluationCase(
        "byte_conversion",
        "How does want_bytes work?",
        ("want_bytes",),
        "want_bytes",
    ),
    EvaluationCase(
        "sign_execution",
        "What functions does Signer.sign call?",
        ("Signer.sign",),
        "Signer.sign",
        expected_relationships=("callee",),
    ),
    EvaluationCase(
        "change_impact",
        "What is affected if I modify Signer.get_signature?",
        ("Signer.get_signature",),
        "Signer.get_signature",
        expected_relationships=("caller",),
    ),
    EvaluationCase(
        "serializer_architecture",
        "Explain the architecture of Serializer",
        ("Serializer",),
    ),
    EvaluationCase(
        "exception_explanation",
        "Explain BadSignature",
        ("BadSignature",),
        "BadSignature",
    ),
    EvaluationCase(
        "signature_security",
        "Explain verify_signature security",
        ("SigningAlgorithm.verify_signature",),
    ),
    EvaluationCase(
        "class_comparison",
        "Compare Signer and TimestampSigner",
        ("Signer", "TimestampSigner"),
    ),
    EvaluationCase(
        "exception_inheritance",
        "Which classes inherit BadSignature?",
        ("BadSignature",),
        "BadSignature",
        expected_relationships=("subclass",),
    ),
    EvaluationCase(
        "serialization",
        "How does Serializer.dumps work?",
        ("Serializer.dumps",),
        "Serializer.dumps",
    ),
    EvaluationCase(
        "unknown_identifier",
        "UnknownNonexistentSymbolXYZ",
        expect_empty=True,
    ),
    EvaluationCase(
        "static_security_audit",
        "Security audit",
        expect_empty=True,
    ),
)
