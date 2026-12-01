"""Deterministic scoring: verdicts in, numbers out, no model call (FR-E-07).

The model emits a verdict, never a number (FAIR-01). The numeric score is a
fixed function of the verdict and the criterion's scale, and the overall score
is the weighted mean over *assessed* criteria only, so a topic that never came
up neither helps nor hurts (FAIR-04).

Red flags are scored for review, not for the total: a `met` red flag means
the flag was observed, which routes to a human (FAIR-07) and must never add
points. So the weighted total and the "weights sum to 1" rule (FR-B-02)
both range over required_skill + must_check_topic.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.domain.enums import CriterionKind, CriterionVerdict, GradingRecommendation

V = CriterionVerdict
SCORED_KINDS = frozenset({CriterionKind.required_skill, CriterionKind.must_check_topic})


def score_for(verdict: CriterionVerdict, max_score: int) -> Decimal | None:
    """Mirrors CHECK ck_criterion_scores_score_from_verdict exactly."""
    if verdict is V.met:
        return Decimal(max_score)
    if verdict is V.partially_met:
        return (Decimal(max_score) / Decimal(2)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if verdict is V.not_met:
        return Decimal(0)
    return None


@dataclass(frozen=True)
class ScoredCriterion:
    kind: CriterionKind
    weight: Decimal
    max_score: int
    verdict: CriterionVerdict


def overall_score(items: list[ScoredCriterion]) -> Decimal | None:
    """0-100, weighted over assessed, scored criteria; None if nothing was assessed."""
    numerator = Decimal(0)
    denominator = Decimal(0)
    for item in items:
        if item.kind not in SCORED_KINDS or item.verdict is V.not_assessed:
            continue
        score = score_for(item.verdict, item.max_score)
        assert score is not None
        numerator += item.weight * score / Decimal(item.max_score)
        denominator += item.weight
    if denominator == 0:
        return None
    return (numerator / denominator * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def recommend(
    overall: Decimal | None, *, pass_threshold: Decimal, margin: Decimal
) -> tuple[GradingRecommendation, bool]:
    """(recommendation, is_borderline). Advisory only: only a human moves a stage.

    Derived from scores alone, so a red flag cannot produce `reject` by
    itself (FAIR-07); it raises needs_review instead.
    """
    if overall is None:
        return GradingRecommendation.borderline, True
    ratio = overall / 100
    if ratio >= pass_threshold + margin:
        return GradingRecommendation.advance, False
    if ratio <= pass_threshold - margin:
        return GradingRecommendation.reject, False
    return GradingRecommendation.borderline, True


def weights_problem(criteria: list[tuple[CriterionKind, Decimal]]) -> str | None:
    """FR-B-02: returns the error naming the sum, or None when valid."""
    total = sum((weight for kind, weight in criteria if kind in SCORED_KINDS), Decimal(0))
    if not any(kind in SCORED_KINDS for kind, _ in criteria):
        return "a rubric needs at least one required_skill or must_check_topic criterion"
    if total != Decimal(1):
        return f"weights of scored criteria sum to {total.normalize()}, must be exactly 1"
    return None


def budget_problem(max_turns: int, criteria: list[CriterionKind]) -> str | None:
    """FR-B-07: the turn budget must cover every criterion that needs a question."""
    needed = sum(1 for kind in criteria if kind in SCORED_KINDS)
    if max_turns < needed:
        return f"max_turns is {max_turns} but the rubric needs at least {needed} questions"
    return None
