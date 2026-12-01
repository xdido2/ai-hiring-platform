"""CV -> profile, probing topics, match score (FR-C-03, sequences §1).

Runs in the worker after the resume is indexed. The CV is untrusted: it goes
to the model only inside the data block, sanitized, and the output is
schema-bound. `cv_match_score` is advisory ordering, never a filter that
drops a candidate on its own (schema.dbml).
"""

from __future__ import annotations

import json
import logging
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.gateway.limiter import Priority
from app.adapters.registry import Providers
from app.config import Settings
from app.db.models import Application, DocumentChunk, RubricCriterion
from app.domain.enums import DocumentKind
from app.services import prompts
from app.services.jobs import active_rubric
from app.services.retrieval import hybrid_search

log = logging.getLogger("app.cv")


def _parse_json(text: str) -> dict[str, Any]:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in model output")
    value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("model output is not an object")
    return value


async def analyze_resume(
    sessionmaker: async_sessionmaker[AsyncSession],
    providers: Providers,
    settings: Settings,
    document_id: uuid.UUID,
) -> None:
    async with sessionmaker() as db:
        application = (
            await db.execute(
                select(Application).where(Application.resume_document_id == document_id)
            )
        ).scalar_one_or_none()
        if application is None:
            return
        chunks = (
            (
                await db.execute(
                    select(DocumentChunk.content)
                    .where(DocumentChunk.document_id == document_id)
                    .order_by(DocumentChunk.chunk_index)
                )
            )
            .scalars()
            .all()
        )
        resume_text = "\n".join(chunks)

        profile_result = await providers.llm.complete(
            prompts.cv_profile(resume_text),
            priority=Priority.WORKER,
            json_schema=prompts.CV_PROFILE_SCHEMA,
            temperature=0,
            max_tokens=1200,
        )
        profile = _parse_json(profile_result.text)

        requirements: list[str] = []
        rubric = await active_rubric(db, application.job_id)
        if rubric is not None:
            criteria = (
                await db.execute(
                    select(RubricCriterion).where(RubricCriterion.rubric_id == rubric.id)
                )
            ).scalars()
            requirements = [
                f"{c.title}: {c.probe_hint or c.description or ''}".strip() for c in criteria
            ]
        snippets: list[str] = []
        skills = ", ".join(str(s) for s in profile.get("skills") or [])
        if skills:
            hits = await hybrid_search(
                db,
                providers,
                settings,
                query=skills,
                priority=Priority.WORKER,
                job_id=application.job_id,
                kinds=[DocumentKind.job_spec, DocumentKind.reference],
                trusted_only=True,
            )
            snippets = [hit.content[:600] for hit in hits]

        topics_result = await providers.llm.complete(
            prompts.probing_topics(
                cv_profile=profile, requirements=requirements, reference_snippets=snippets
            ),
            priority=Priority.WORKER,
            json_schema=prompts.PROBING_SCHEMA,
            temperature=0,
            max_tokens=600,
        )
        topics = _parse_json(topics_result.text)
        application.cv_profile = profile
        application.probing_topics = [str(t)[:200] for t in topics.get("topics") or []][:5]
        score = float(topics.get("match_score") or 0)
        application.cv_match_score = Decimal(str(round(min(1.0, max(0.0, score)), 4)))
        await db.commit()
        log.info("cv analyzed", extra={"application_id": str(application.id)})
