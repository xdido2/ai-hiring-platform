"""Importing this package registers every table on Base.metadata.

migrations/env.py imports it, which is what makes autogenerate see the models.
One aggregate per file (code-layout.md).
"""

from app.db.models.application import Application, InterviewInvite
from app.db.models.assistant import AssistantConversation, AssistantMessage
from app.db.models.audit import AuditLog
from app.db.models.document import Document, DocumentChunk
from app.db.models.enums import *  # noqa: F403
from app.db.models.grading import (
    CriterionOverride,
    CriterionScore,
    Evidence,
    GradingRun,
    RunHighlight,
)
from app.db.models.interview import InterviewSession, InterviewTurn
from app.db.models.job import Job
from app.db.models.review import ReviewDecisionRow
from app.db.models.rubric import Rubric, RubricCriterion
from app.db.models.user import User

__all__ = [
    "Application",
    "AssistantConversation",
    "AssistantMessage",
    "AuditLog",
    "CriterionOverride",
    "CriterionScore",
    "Document",
    "DocumentChunk",
    "Evidence",
    "GradingRun",
    "InterviewInvite",
    "InterviewSession",
    "InterviewTurn",
    "Job",
    "ReviewDecisionRow",
    "Rubric",
    "RubricCriterion",
    "RunHighlight",
    "User",
]
