"""The RBAC matrix (security-boundaries.md §2), as data a test can read.

Two surfaces, structurally separate (code-layout.md rule 4):
- `api/v1/*` answers staff principals only; a candidate token there is 403.
- `api/candidate/*` answers the candidate's session credential only.

Inside api/v1, writes on jobs/rubrics/documents need `recruiter`
(FR-A-05: a hiring manager is read-only there but may record decisions).
Visibility: a recruiter sees the jobs they own; a hiring manager reads all.
Anything not visible is 404, never 403, so existence is not disclosed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from app.db.models.enums import UserRole

Action = Literal["read", "write", "decide", "assistant"]

MATRIX: dict[UserRole, frozenset[Action]] = {
    UserRole.recruiter: frozenset({"read", "write", "decide", "assistant"}),
    UserRole.hiring_manager: frozenset({"read", "decide", "assistant"}),
    UserRole.candidate: frozenset(),
}


@dataclass(frozen=True)
class StaffPrincipal:
    user_id: uuid.UUID
    role: UserRole

    def can(self, action: Action) -> bool:
        return action in MATRIX[self.role]

    @property
    def sees_all_jobs(self) -> bool:
        return self.role is UserRole.hiring_manager


@dataclass(frozen=True)
class CandidatePrincipal:
    """What the interview-session credential resolves to. It carries the one
    session and the one application it may touch, and nothing else."""

    user_id: uuid.UUID
    session_id: uuid.UUID
    application_id: uuid.UUID
