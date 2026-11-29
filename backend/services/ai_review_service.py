"""Optional AI review using the existing shared inference allowance."""

import sqlite3

from backend.ai.providers.contracts import (
    GenerationRequest,
    ProviderError,
)
from backend.analysis.ai_review import (
    SYSTEM_PROMPT,
    build_windows,
    encode_prompt,
    merge_findings,
    validate_response,
)
from backend.analysis.review_cloud_policy import (
    POLICY_VERSION,
    screen_sources,
)
from backend.core.config import settings
from backend.services import lite_service
from backend.services.ai_service import generation_router


def enhance_review(
    payload,
    sources,
    result,
    *,
    revalidate=None,
    retrieve_context=None,
):
    if not payload.allow_cloud:
        return result

    summary = result["summary"]

    summary.update(
        {
            "ai_requested": True,
            "ai_status": "not_started",
            "ai_finding_count": 0,
            "static_finding_count": len(result["findings"]),
            "ai_credit_reserved": False,
            "ai_attempted": False,
        }
    )

    safe_sources, excluded = screen_sources(sources)

    summary.update(
        {
            "ai_cloud_policy_version": POLICY_VERSION,
            "ai_excluded_files": sum(excluded.values()),
            "ai_exclusion_reasons": excluded,
            "ai_source_screening": "heuristic",
            "ai_retrieval_status": "not_requested",
        }
    )

    if not safe_sources:
        summary["ai_status"] = "source_policy_blocked"
        return result

    retrieved = []

    if retrieve_context is not None:
        retrieved, retrieval_status = retrieve_context(safe_sources)
        summary["ai_retrieval_status"] = retrieval_status

    windows = build_windows(
        safe_sources,
        result,
        payload.scope,
        retrieved=retrieved,
    )

    summary["ai_retrieved_candidates"] = len(retrieved)

    retrieved_locations = {(item["path"], item["start_line"]) for item in retrieved}

    summary["ai_retrieved_windows"] = sum(
        (window["path"], window["start_line"]) in retrieved_locations
        for window in windows
    )

    if not windows:
        summary["ai_status"] = "no_eligible_source"
        return result

    prompt = encode_prompt(windows)

    summary.update(
        {
            "ai_context_windows": len(windows),
            "ai_context_files": len({item["path"] for item in windows}),
            "ai_context_bytes": len(prompt.encode("utf-8")),
            "ai_coverage": "bounded_source_windows",
        }
    )

    if not lite_service.cloud_slots.acquire(blocking=False):
        summary["ai_status"] = "busy"
        return result

    try:
        if not generation_router.candidates("groq", allow_cloud=True):
            summary["ai_status"] = "provider_unavailable"
            return result

        if revalidate is not None:
            revalidate()

        try:
            allowed, reason, remaining = lite_service.reserve_credit(
                settings.storage_dir / "lite_usage.sqlite3"
            )
        except (sqlite3.Error, OSError):
            summary["ai_status"] = "quota_unavailable"
            return result

        summary["daily_remaining"] = remaining

        if not allowed:
            summary["ai_status"] = reason
            return result

        summary["ai_credit_reserved"] = True
        summary["ai_attempted"] = True

        try:
            response = generation_router.generate(
                GenerationRequest(
                    prompt=prompt,
                    system_prompt=SYSTEM_PROMPT,
                    max_tokens=2048,
                    temperature=0.1,
                ),
                preferred="groq",
                allow_cloud=True,
            )
        except ProviderError as error:
            summary["ai_status"] = "provider_error"

            def safe_code(value):
                if (
                    isinstance(value, str)
                    and 1 <= len(value) <= 64
                    and value.isascii()
                    and all(char.isalnum() or char == "_" for char in value)
                ):
                    return value

                return "unknown"

            summary["ai_error_code"] = safe_code(error.code)
            summary["ai_error_provider"] = safe_code(error.provider)
            summary["ai_error_retryable"] = bool(error.retryable)

            summary["ai_provider_attempts"] = [
                {
                    "provider": safe_code(attempt.provider),
                    "status": safe_code(attempt.status),
                    "error": safe_code(attempt.error),
                    "duration_ms": (
                        attempt.duration_ms
                        if isinstance(attempt.duration_ms, int)
                        and attempt.duration_ms >= 0
                        else None
                    ),
                }
                for attempt in getattr(error, "attempts", [])[:3]
            ]

            return result

        summary["api_calls"] = 1

        generated = response.result

        summary.update(
            {
                "ai_provider": generated.provider,
                "ai_model": generated.model,
                "ai_duration_ms": generated.duration_ms,
                "ai_input_tokens": generated.input_tokens,
                "ai_output_tokens": generated.output_tokens,
            }
        )

        findings, rejected = validate_response(
            generated.text,
            windows,
            safe_sources,
            result,
            payload.scope,
        )

        if findings is None:
            summary["ai_status"] = "invalid_response"
            return result

        summary["ai_rejected_findings"] = rejected
        summary["ai_evidence_validation"] = "exact_source_excerpt"

        if rejected and not findings:
            summary["ai_status"] = "evidence_rejected"
            return result

        merge_findings(result, findings)

        summary["ai_status"] = "partial" if rejected else "completed"

        return result

    finally:
        lite_service.cloud_slots.release()
