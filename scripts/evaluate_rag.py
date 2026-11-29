"""Run the local repository benchmark without cloud inference."""

import argparse
import json
from time import perf_counter
from uuid import UUID

from sqlalchemy import select

from backend.ai.retrieval.evaluation import evaluate_case, save_report
from backend.ai.retrieval.evaluation_cases import (
    DATASET_VERSION,
    ITSDANGEROUS_CASES,
)
from backend.api.v1.lite import answer_question
from backend.core.config import settings
from backend.database.session import get_session_factory
from backend.models.repository import Repository, RepositoryFile
from backend.services.hybrid_service import snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository-id", type=UUID)
    args = parser.parse_args()

    with get_session_factory()() as db:
        statement = select(Repository)

        if args.repository_id:
            statement = statement.where(Repository.id == args.repository_id)
        else:
            statement = statement.where(Repository.name.ilike("%itsdangerous%"))

        repositories = db.scalars(statement.limit(2)).all()

        if len(repositories) != 1:
            raise SystemExit(
                "Exactly one repository must match. "
                "Specify --repository-id if necessary."
            )

        repository = repositories[0]

        repository_id = repository.id
        workspace_id = repository.workspace_id
        user_id = repository.created_by
        repository_name = repository.name

        if "itsdangerous" not in repository_name.lower():
            raise SystemExit("The current evaluation dataset is for itsdangerous.")

        initial = snapshot(db, repository_id)

        if initial is None:
            raise SystemExit("Repository knowledge index is unavailable.")

        files = dict(
            db.execute(
                select(
                    RepositoryFile.path,
                    RepositoryFile.content,
                ).where(RepositoryFile.repository_id == repository_id)
            ).all()
        )

        db.rollback()
        results = []

        for case in ITSDANGEROUS_CASES:
            started = perf_counter()

            result = answer_question(
                db,
                workspace_id,
                repository_id,
                user_id,
                case.question,
            )

            latency = (perf_counter() - started) * 1000

            evaluated = evaluate_case(
                case,
                result,
                files,
                latency,
            )

            results.append(evaluated)

            print(
                case.name,
                "PASS" if evaluated["passed"] else "FAIL",
                evaluated["latency_ms"],
                "ms",
                evaluated["retrieval"],
                evaluated["semantic_status"],
                evaluated["semantic_reason"] or "",
            )

            for name, passed in evaluated["checks"].items():
                if not passed:
                    print("  FAILED CHECK:", name)

            print("  Primary:", evaluated["primary_symbols"])

            db.rollback()

            if snapshot(db, repository_id) != initial:
                raise SystemExit("Index changed during evaluation. Report discarded.")

            db.rollback()

        destination, report = save_report(
            settings.storage_dir / "rag_evaluations",
            {
                "dataset": DATASET_VERSION,
                "repository_id": str(repository_id),
                "repository_name": repository_name,
                "source_hash": initial[0],
                "index_version": initial[1],
                "indexed_at": initial[2].isoformat(),
                "chunk_count": initial[3],
                "claim_verification": "not_performed",
            },
            results,
        )

        print("\n=== RAG EVALUATION SUMMARY ===")
        print(json.dumps(report["summary"], indent=2))
        print("\n=== HISTORICAL COMPARISON ===")
        print(json.dumps(report["comparison"], indent=2))
        print("Report:", destination)
        print("Database writes: NONE")
        print("Cloud API calls: ZERO")


if __name__ == "__main__":
    main()
