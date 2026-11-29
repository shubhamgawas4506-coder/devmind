"""Repository-scoped verification of retrieved evidence."""

from sqlalchemy import select

from backend.ai.retrieval.citations import (
    SOURCE_GROUPS,
    attach_citations,
    relationship_location,
)
from backend.models.repository import RepositoryFile
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace


def verify_repository_result(
    db,
    workspace_id,
    repository_id,
    user_id,
    result,
):
    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    paths = set()

    for group in SOURCE_GROUPS:
        for item in result.get(group, [])[:5]:
            path = item.get("path")

            if isinstance(path, str):
                paths.add(path)

            evidence_path, _ = relationship_location(item, group)

            if isinstance(evidence_path, str):
                paths.add(evidence_path)

    files = {}

    if paths:
        rows = db.execute(
            select(
                RepositoryFile.path,
                RepositoryFile.content,
            ).where(
                RepositoryFile.repository_id == repository_id,
                RepositoryFile.path.in_(sorted(paths)),
            )
        ).all()

        files = dict(rows)

    verified = attach_citations(result, files)

    if verified["citation_rejected"]:
        verified["answer"] = (
            "Some retrieved evidence could not be verified against "
            "the imported repository. Only verified source excerpts "
            "are shown. Rebuild the knowledge index if this persists."
        )

        verified["relevant_findings"] = []

    return verified
