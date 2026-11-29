from threading import BoundedSemaphore
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from backend.ai.retrieval.evidence_policy import (
    is_audit_question,
    relevant_findings,
)
from backend.ai.retrieval.lite import retrieve
from backend.ai.retrieval.reasoning import classify_intent
from backend.ai.retrieval.repository_overview import (
    overview_intent,
    select_overview_sources,
)
from backend.ai.retrieval.symbol_policy import (
    exact_occurrence,
    explicit_identifier,
    filter_audit_findings,
)
from backend.analysis.orchestrator import ENGINE_VERSION
from backend.api.v1.ai import read_payload
from backend.models.analysis import RepositoryAnalysis
from backend.models.repository import RepositoryFile
from backend.security.dependencies import Database, require_csrf
from backend.security.rate_limit import RateLimiter
from backend.services.citation_service import verify_repository_result
from backend.services.dependency_context_service import expand_context
from backend.services.hybrid_service import search_hybrid
from backend.services.lite_service import LiteQuestion, enhance
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

router = APIRouter(
    prefix="/workspaces/{workspace_id}/repositories/{repository_id}/lite",
    tags=["DevMind Lite"],
)

slots = BoundedSemaphore(1)
limiter = RateLimiter()


Question = LiteQuestion


def _answer_question(db, workspace_id, repository_id, user_id, question):
    require_workspace(db, workspace_id, user_id)
    repo = require_repository(db, workspace_id, repository_id)

    question = question.strip()

    if not question:
        raise HTTPException(status_code=422)

    name = repo.name
    total = repo.file_count
    lines = repo.total_lines

    latest = db.scalar(
        select(RepositoryAnalysis)
        .where(RepositoryAnalysis.repository_id == repository_id)
        .order_by(
            RepositoryAnalysis.created_at.desc(),
            RepositoryAnalysis.id.desc(),
        )
        .limit(1)
    )

    report = latest.result if latest else {}
    if is_audit_question(question):
        if not latest or latest.status == "failed":
            answer = (
                "No successful analysis is available. "
                "Run Engineering Intelligence first to detect "
                "potential security and code quality issues."
            )
        else:
            findings = filter_audit_findings(question, report.get("findings", []))
            findings = sorted(
                findings,
                key=lambda f: {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(
                    f.get("severity"), 4
                ),
            )

            if findings:
                parts = [
                    f"Latest static analysis contains {len(findings)} stored findings."
                ]

                for finding in findings[:5]:
                    parts.append(
                        f"{finding.get('severity', 'unknown').upper()}: "
                        f"{finding.get('path', finding.get('file', 'Source file'))}"
                        f":{finding.get('line', '?')} - "
                        f"{finding.get('message', '')} "
                        f"{finding.get('remediation', '')}"
                    )

                answer = "\n\n".join(parts)
            else:
                answer = (
                    "No matching findings were recorded by the latest analysis. "
                    "This does not prove the code is error-free."
                )

        return {
            "answer": answer,
            "sources": [],
            "mode": "local",
            "api_calls": 0,
        }

    broad_intent = overview_intent(question)

    if broad_intent:
        rows = db.execute(
            select(
                RepositoryFile.path,
                func.left(RepositoryFile.content, 12000),
            )
            .where(RepositoryFile.repository_id == repository_id)
            .order_by(RepositoryFile.path)
            .limit(1500)
        ).all()

        matches = select_overview_sources(rows, broad_intent)

        if matches:
            answer = (
                f"Repository-wide {broad_intent.replace('_', ' ')} evidence "
                f"for {name}.\n\n"
                "Selected implementation modules:\n"
                + "\n".join(
                    f"- {item['path']}:{item['start_line']}-{item['end_line']}"
                    for item in matches
                )
                + "\n\nThese are representative source excerpts, "
                "not a complete architecture map or confirmed runtime analysis."
            )

            if broad_intent == "security":
                answer += (
                    "\n\nSecurity-sensitive code was prioritized. "
                    "Selection alone does not establish a vulnerability."
                )

            if broad_intent == "implementation_guidance":
                answer += (
                    "\n\nPerformance-sensitive code was prioritized. "
                    "Actual bottlenecks require profiling."
                )

            return {
                "answer": answer,
                "sources": matches,
                "mode": "local",
                "api_calls": 0,
                "reasoning_intent": broad_intent,
                "retrieval": "repository_overview",
                "scan_limited": len(rows) < total,
                "symbol_context": [],
                "dependency_context": [],
                "relevant_findings": [],
            }

    indexed = search_hybrid(
        db,
        workspace_id,
        repository_id,
        user_id,
        question,
    )

    if indexed is not None:
        indexed = expand_context(
            db,
            workspace_id,
            repository_id,
            user_id,
            question,
            indexed,
            report,
        )

        matches = indexed["sources"]

        if indexed.get("dependency_status") == "index_changed":
            return {
                "answer": (
                    "The repository index changed during retrieval. "
                    "Please retry your question."
                ),
                "sources": [],
                "mode": "local",
                "api_calls": 0,
                "dependency_status": "index_changed",
            }

        if matches:
            answer = (
                f"Found {len(matches)} relevant code sections "
                f"in {name} using the repository knowledge index.\n\n"
                + "\n".join(
                    f"- {item['path']}:"
                    f"{item['start_line']}-{item['end_line']}"
                    + (f" ({item['symbol']})" if item["symbol"] else "")
                    for item in matches
                )
                + "\n\nInspect the indexed source excerpts below."
            )
        else:
            answer = (
                f"No matching indexed code sections were found "
                f"in {name}. Try a function, class, filename "
                "or technical keyword."
            )

        supporting = indexed.get("dependency_context", [])

        if supporting:
            answer += (
                "\n\nRelated static dependencies:\n"
                + "\n".join(
                    f"- {item['path']}:"
                    f"{item['start_line']}-{item['end_line']}"
                    + (
                        f" (imported by {item['related_to']})"
                        if item["relationship"] == "imports"
                        else f" (imports {item['related_to']})"
                    )
                    for item in supporting
                )
                + "\nThese are static import relationships, "
                "not verified runtime calls."
            )

        symbol_support = indexed.get("symbol_context", [])

        if symbol_support:
            answer += (
                "\n\nRelated static symbols:\n"
                + "\n".join(
                    f"- {item['symbol']} "
                    f"({item['relationship']}): "
                    f"{item['path']}:{item['start_line']}-{item['end_line']}. "
                    f"Relationship evidence: "
                    f"{item['evidence_path']}:{item['evidence_line']}"
                    for item in symbol_support
                )
                + "\nThese are static candidates, "
                "not verified runtime calls."
            )

        findings = []

        if (
            latest is not None
            and latest.status in {"completed", "partial"}
            and report.get("engine_version") == ENGINE_VERSION
            and indexed.get("dependency_status")
            not in {
                "analysis_refresh_required",
                "analysis_required",
                "index_changed",
            }
        ):
            findings = relevant_findings(
                question,
                report.get("findings", []),
                matches + supporting + symbol_support,
            )

        if findings:
            answer += (
                "\n\nRelevant static analysis findings:\n"
                + "\n".join(
                    f"- {item['severity'].upper()}: "
                    f"{item['path']}:{item['line']} - "
                    f"{item['message']}"
                    for item in findings
                )
                + "\nThese are static findings, not confirmed runtime failures."
            )

        intent = classify_intent(question)

        headings = {
            "execution_flow": "Static execution relationships",
            "impact_analysis": "Potential change impact",
            "architecture": "Repository architecture evidence",
            "security": "Security analysis evidence",
            "debugging": "Debugging evidence",
            "comparison": "Implementation comparison evidence",
            "implementation_guidance": "Implementation guidance evidence",
            "code_explanation": "Code explanation evidence",
            "repository_search": "Repository search results",
        }

        if matches:
            answer = headings[intent] + "\n\n" + answer

        if intent == "security" and not findings:
            answer += (
                "\n\nNo matching security findings were retrieved. "
                "This does not establish that the code is secure."
            )

        if intent == "impact_analysis":
            answer += (
                "\n\nImpact coverage is limited to retrieved static "
                "relationships. Verify affected behavior with tests."
            )

        if indexed.get("semantic_status") == "unavailable":
            reason = indexed.get("semantic_reason")

            explanations = {
                "insufficient_memory": "Insufficient RAM for safe inference.",
                "local_busy": "The local inference worker is busy.",
                "timeout": "Local inference exceeded its time limit.",
                "provider_disabled": "Local semantic inference is disabled.",
                "provider_not_configured": "Local embedding model is not configured.",
                "model_unavailable": "The local embedding model is unavailable.",
                "model_changed": "The embedding model changed during retrieval.",
                "local_inference_failed": "The local embedding worker failed.",
                "local_runtime_unavailable": "Local inference runtime is unavailable.",
            }

            answer += (
                "\n\nLocal semantic retrieval is unavailable. "
                "Keyword-based retrieval was used."
            )

            if reason in explanations:
                answer += " " + explanations[reason]

        if indexed["scan_limited"]:
            answer += (
                "\n\nThe repository index is partial. "
                "Some source code may not have been indexed."
            )

        return {
            "answer": answer,
            "mode": "local",
            "api_calls": 0,
            "reasoning_intent": classify_intent(question),
            "relevant_findings": findings,
            **indexed,
        }

    rows = db.execute(
        select(
            RepositoryFile.path,
            func.left(RepositoryFile.content, 60001),
        )
        .where(RepositoryFile.repository_id == repository_id)
        .order_by(RepositoryFile.path)
        .limit(1500)
    ).all()

    sources = []
    used = 0

    for path, content in rows:
        remaining = 2_000_000 - used

        if remaining <= 0:
            break

        excerpt = content[: min(remaining, 60000)]
        sources.append((path, excerpt))
        used += len(excerpt)

    db.rollback()

    matches = retrieve(question, sources)

    target = explicit_identifier(question)

    if target:
        matches = [
            item
            for item in matches
            if exact_occurrence(target, item["excerpt"])
            or exact_occurrence(target, item["path"])
        ]

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    if matches:
        answer = (
            f"Found {len(matches)} relevant code sections in {name}.\n\n"
            + "\n".join(
                f"- {item['path']}:{item['start_line']}-{item['end_line']}"
                for item in matches
            )
            + "\n\nInspect the source excerpts below. "
            "Local Lite retrieves evidence rather than "
            "generating an unverified explanation."
        )
    else:
        answer = (
            f"{name} contains {total} imported files "
            f"and {lines} lines. No matching code sections "
            "were found within the current scan limits. "
            "Try a function, class, filename or technical keyword."
        )

    return {
        "answer": answer,
        "sources": matches,
        "mode": "local",
        "api_calls": 0,
        "scanned_files": len(sources),
        "scan_limited": len(sources) < total
        or any(len(content) > 60000 for _, content in rows)
        or used >= 2_000_000,
    }


def answer_question(db, workspace_id, repository_id, user_id, question):
    result = _answer_question(
        db,
        workspace_id,
        repository_id,
        user_id,
        question,
    )

    return verify_repository_result(
        db,
        workspace_id,
        repository_id,
        user_id,
        result,
    )


@router.post("/ask")
async def ask(
    workspace_id: UUID,
    repository_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth
    user_id = user.id

    limiter.check(str(user_id), limit=10, window=60)
    limiter.check("global", limit=30, window=60)

    if not slots.acquire(blocking=False):
        raise HTTPException(status_code=429)

    try:
        payload = await read_payload(request, Question)

        result = await run_in_threadpool(
            answer_question,
            db,
            workspace_id,
            repository_id,
            user_id,
            payload.question,
        )

        if not payload.allow_cloud:
            return result

        require_workspace(db, workspace_id, user_id)
        require_repository(db, workspace_id, repository_id)
        db.rollback()

        result = await run_in_threadpool(enhance, payload, result)

        require_workspace(db, workspace_id, user_id)
        require_repository(db, workspace_id, repository_id)

        return result
    finally:
        slots.release()
