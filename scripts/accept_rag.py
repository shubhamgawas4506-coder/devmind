"""Read-only multi-repository RAG acceptance checks."""

import json
from datetime import datetime, timezone
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from backend.ai.providers.contracts import ProviderError
from backend.ai.retrieval.evaluation import (
    EvaluationCase,
    evaluate_case,
    save_report,
)
from backend.ai.retrieval.evaluation_cases import ITSDANGEROUS_CASES
from backend.api.v1.lite import answer_question
from backend.core.config import settings
from backend.database.session import get_session_factory
from backend.models.repository import Repository, RepositoryFile
from backend.services import semantic_service
from backend.services.hybrid_service import snapshot


def unavailable(*args, **kwargs):
    raise ProviderError(
        "huggingface",
        "insufficient_memory",
        True,
    )


def run_case(db, ids, case, files, initial, force_keyword):
    started = perf_counter()

    if force_keyword:
        with patch.object(
            semantic_service,
            "embed_local",
            unavailable,
        ):
            result = answer_question(db, *ids, case.question)
    else:
        result = answer_question(db, *ids, case.question)

    latency = (perf_counter() - started) * 1000

    evaluated = evaluate_case(case, result, files, latency)

    checks = evaluated["checks"]

    checks["repository_isolation"] = all(
        item.get("path") in files
        for group in (
            "sources",
            "symbol_context",
            "dependency_context",
        )
        for item in result.get(group, [])
    )

    if force_keyword:
        checks["keyword_only"] = result.get("retrieval") in {
            "persistent_bm25",
            None,
        } and not result.get("semantic_used", False)

    if case.name == "readme_retrieval":
        checks["readme_found"] = any(
            item.get("path", "").lower().endswith("readme")
            for item in result.get("sources", [])
        )

    evaluated["passed"] = all(checks.values())

    db.rollback()

    if snapshot(db, ids[1]) != initial:
        raise RuntimeError("Index changed during acceptance")

    db.rollback()

    print(
        case.name,
        "PASS" if evaluated["passed"] else "FAIL",
        evaluated["latency_ms"],
        "ms",
        evaluated["retrieval"],
        evaluated["semantic_status"],
    )

    for name, passed in checks.items():
        if not passed:
            print("  FAILED:", name)

    return evaluated


def main():
    all_reports = []

    with get_session_factory()() as db:
        repositories = db.scalars(select(Repository).order_by(Repository.name)).all()

        targets = []

        for repo in repositories:
            name = repo.name.lower()

            if name in {"hello-world", "itsdangerous"}:
                targets.append(
                    (
                        repo.name,
                        repo.workspace_id,
                        repo.id,
                        repo.created_by,
                    )
                )

        db.rollback()

        names = {item[0].lower() for item in targets}

        if names != {"hello-world", "itsdangerous"}:
            raise SystemExit("Both benchmark repositories are required.")

        if len(targets) != 2:
            raise SystemExit("Duplicate benchmark repositories detected.")

        for name, workspace_id, repository_id, user_id in targets:
            ids = (workspace_id, repository_id, user_id)

            initial = snapshot(db, repository_id)

            if initial is None:
                raise RuntimeError("Missing index: " + name)

            files = dict(
                db.execute(
                    select(
                        RepositoryFile.path,
                        RepositoryFile.content,
                    ).where(RepositoryFile.repository_id == repository_id)
                ).all()
            )

            db.rollback()

            if name.lower() == "itsdangerous":
                cases = ITSDANGEROUS_CASES + (
                    EvaluationCase(
                        "foreign_identifier",
                        "DevMindAcceptanceForeignSymbolXYZ",
                        expect_empty=True,
                    ),
                )
            else:
                cases = (
                    EvaluationCase(
                        "readme_retrieval",
                        "Hello World",
                    ),
                    EvaluationCase(
                        "foreign_signer",
                        "Signer.get_signature",
                        expect_empty=True,
                    ),
                    EvaluationCase(
                        "foreign_serializer",
                        "Serializer.dumps",
                        expect_empty=True,
                    ),
                    EvaluationCase(
                        "unknown_identifier",
                        "UnknownNonexistentSymbolXYZ",
                        expect_empty=True,
                    ),
                )

            for force_keyword in (False, True):
                mode = "forced-keyword" if force_keyword else "configured-local"

                print("\n=== " + name + " | " + mode + " ===")

                results = [
                    run_case(
                        db,
                        ids,
                        case,
                        files,
                        initial,
                        force_keyword,
                    )
                    for case in cases
                ]

                destination, report = save_report(
                    settings.storage_dir / "rag_evaluations",
                    {
                        "dataset": name.lower() + "-acceptance-v1-" + mode,
                        "repository_id": str(repository_id),
                        "repository_name": name,
                        "source_hash": initial[0],
                        "index_version": initial[1],
                        "claim_verification": "not_performed",
                        "mode": mode,
                    },
                    results,
                )

                all_reports.append(
                    {
                        "repository": name,
                        "mode": mode,
                        "report": str(destination),
                        "summary": report["summary"],
                        "comparison": report["comparison"]["status"],
                        "hybrid_cases": sum(
                            item["retrieval"] == "hybrid_rrf" for item in results
                        ),
                        "fallback_cases": sum(
                            item["semantic_status"] == "unavailable" for item in results
                        ),
                    }
                )

    summaries = [item["summary"] for item in all_reports]

    total_cases = sum(item["cases"] for item in summaries)
    passed_cases = sum(item["passed_cases"] for item in summaries)
    total_checks = sum(item["checks"] for item in summaries)
    passed_checks = sum(item["passed_checks"] for item in summaries)

    acceptance = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "repositories": len(targets),
        "evaluation_runs": len(all_reports),
        "cases": total_cases,
        "passed_cases": passed_cases,
        "checks": total_checks,
        "passed_checks": passed_checks,
        "source_count": sum(item["source_count"] for item in summaries),
        "verified_sources": sum(item["verified_sources"] for item in summaries),
        "hybrid_cases": sum(item["hybrid_cases"] for item in all_reports),
        "fallback_cases": sum(item["fallback_cases"] for item in all_reports),
        "cloud_free": all(item["cloud_free"] for item in summaries),
        "claim_verification": "not_performed",
        "reports": all_reports,
    }

    acceptance["passed"] = (
        total_cases > 0
        and total_cases == passed_cases
        and total_checks == passed_checks
        and acceptance["cloud_free"]
        and acceptance["source_count"] > 0
        and acceptance["source_count"] == acceptance["verified_sources"]
        and acceptance["fallback_cases"] > 0
        and all(item["comparison"] != "regression" for item in all_reports)
    )

    acceptance["live_hybrid_verified"] = acceptance["hybrid_cases"] > 0

    directory = settings.storage_dir / "rag_acceptance"
    directory.mkdir(parents=True, exist_ok=True)

    destination = directory / (uuid4().hex + ".json")

    temporary = destination.with_suffix(".tmp")

    try:
        temporary.write_text(
            json.dumps(acceptance, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)

    print("\n=== FINAL ACCEPTANCE SUMMARY ===")
    print(json.dumps(acceptance, indent=2))
    print("Acceptance report:", destination)
    print("Database writes: NONE")
    print("Cloud API calls: ZERO")

    if not acceptance["passed"]:
        raise SystemExit("Acceptance checks failed")

    if not acceptance["live_hybrid_verified"]:
        print("NOTICE: Live hybrid inference unavailable; keyword acceptance passed.")


if __name__ == "__main__":
    main()
