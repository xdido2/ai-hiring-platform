"""Deterministic LLM for the test suite and for running the stack without a key.

Every prompt the app builds ends with a `<data>{json}</data>` block whose
`task` names what is being asked (see services/prompts.py). The fake answers
from that structured block, so it never parses prose and the same input always
yields the same output: that is what makes the grading-consistency and
idempotency tests meaningful (code-layout.md rule 2).

Tests override any task with `FakeLLM(overrides={"score_criterion": fn})`.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Callable
from typing import Any

from app.adapters.gateway.limiter import Priority
from app.adapters.llm.base import ChatMessage, JsonSchema, LLMDelta, LLMResult, ReasoningEffort
from app.domain.text.normalize import fold, tokens

_DATA = re.compile(r"<data>(.*?)</data>", re.DOTALL)
MODEL_ID = "fake-llm-1"

Handler = Callable[[dict[str, Any]], Any]


def extract_data(messages: list[ChatMessage]) -> dict[str, Any]:
    for message in reversed(messages):
        match = _DATA.search(message.content)
        if match:
            data: dict[str, Any] = json.loads(match.group(1))
            return data
    return {"task": "unknown"}


def _question(data: dict[str, Any]) -> str:
    kind = data.get("kind")
    criterion = data.get("criterion") or {}
    hint = criterion.get("probe_hint") or criterion.get("title") or "your recent work"
    if kind == "greet":
        return (
            f"Hello, I am the AI interviewer for the {data.get('job_title', 'role')} position. "
            "This interview is recorded, and a person on the hiring team makes the decision. "
            "You can ask me to repeat a question at any time. "
            "To start, could you briefly introduce yourself?"
        )
    if kind == "cv_probe":
        return (
            f"Your CV mentions {data.get('topic', 'your experience')}. Can you walk me through it?"
        )
    if kind == "followup":
        return f"Could you give a concrete example about {hint}? What exactly did you do?"
    if kind == "nudge":
        return "Take your time. Whenever you are ready, please answer the question."
    if kind == "rephrase":
        return f"Let me put it differently. What is your experience with {hint}?"
    if kind == "wrap_up":
        if data.get("reason") in {"budget_exhausted", "candidate_left"}:
            return "Thank you for your time. The hiring team will review the interview and get back to you."
        return (
            "Thank you, that covers my questions. Do you have any questions about the next steps?"
        )
    if kind == "closing":
        return "Thank you. The hiring team will be in touch. Goodbye."
    return f"Thank you. Let us talk about {criterion.get('title', 'the next topic')}. {hint}?"


def _assess(data: dict[str, Any]) -> dict[str, Any]:
    answer = fold(data.get("answer", ""))
    words = tokens(answer)
    intent = "answer"
    if re.search(r"\b(repeat|again|takrorla)\b", answer):
        intent = "repeat"
    elif re.search(r"\b(stop the interview|i want to stop|end the interview)\b", answer):
        intent = "stop"
    return {
        "intent": intent,
        "is_vague": len(words) < 6,
        "contradicts_cv": "never used" in answer,
        "off_target": False,
        "confidence": 0.8,
    }


_SKILLS = (
    "python", "fastapi", "django", "postgresql", "postgres", "redis", "docker", "kubernetes",
    "asyncio", "sqlalchemy", "alembic", "migrations", "celery", "kafka", "aws", "react",
    "typescript", "go", "rust", "java", "pgvector", "testing", "pytest",
)  # fmt: skip


def _cv_profile(data: dict[str, Any]) -> dict[str, Any]:
    text = fold(data.get("resume_text", ""))
    found = sorted({skill for skill in _SKILLS if re.search(rf"\b{re.escape(skill)}\b", text)})
    years = re.findall(r"(\d{1,2})\+?\s*years", text)
    return {
        "skills": found,
        "roles": [],
        "years_experience": max((int(y) for y in years), default=0),
        "summary": f"{len(found)} skills detected",
    }


def _probing(data: dict[str, Any]) -> dict[str, Any]:
    skills = list((data.get("cv_profile") or {}).get("skills") or [])
    requirements = fold(" ".join(data.get("requirements") or []))
    matched = [s for s in skills if s in requirements]
    topics = [f"{s} experience" for s in (matched or skills)[:3]]
    score = round(len(matched) / max(1, len(set(tokens(requirements)) & set(_SKILLS)) or 1), 4)
    return {"topics": topics, "match_score": min(1.0, score)}


def _keywords(criterion: dict[str, Any]) -> set[str]:
    words = tokens(
        " ".join(
            str(criterion.get(k) or "") for k in ("code", "title", "probe_hint", "description")
        )
    )
    return {w for w in words if len(w) > 3}


def _score(data: dict[str, Any]) -> dict[str, Any]:
    criterion = data.get("criterion") or {}
    keywords = _keywords(criterion)
    best: tuple[int, int, str] | None = None
    for turn in data.get("transcript") or []:
        if turn.get("speaker", "candidate") != "candidate":
            continue  # only the candidate can be quoted as evidence
        for sentence in re.split(r"(?<=[.!?])\s+", turn.get("text") or ""):
            overlap = len(keywords & set(tokens(sentence)))
            if overlap and (best is None or overlap > best[0]):
                best = (overlap, int(turn["turn_index"]), sentence.strip())
    if best is None:
        return {
            "verdict": "not_assessed",
            "confidence": 0.9,
            "rationale": "The topic did not come up in the interview.",
            "quotes": [],
            "reference_ids": [],
        }
    verdict = "met" if best[0] >= 2 else "partially_met"
    return {
        "verdict": verdict,
        "confidence": 0.85 if verdict == "met" else 0.7,
        "rationale": f"The candidate addressed {criterion.get('title', 'the criterion')} directly.",
        "quotes": [{"turn_index": best[1], "quote": best[2]}],
        "reference_ids": [r["id"] for r in (data.get("references") or [])[:1]],
    }


_SMALL_TALK = frozenset({
    "hi", "hello", "hey", "thanks", "thank", "you", "привет", "здравствуйте", "здравствуй",
    "спасибо", "добрый", "день", "salom", "assalomu", "alaykum", "rahmat"
})  # fmt: skip
_FAKE_CHAT = {
    "uz": "Salom! Nomzodlar, ularning intervyulari va rezyumelari haqida so'rang.",
    "ru": "Здравствуйте! Спросите о кандидатах, их интервью и резюме.",
    "en": "Hello! Ask me about the candidates, their interviews and CVs.",
}


def _assistant(data: dict[str, Any]) -> dict[str, Any]:
    """Greets, quotes a named candidate's record, or cites answers sharing a content word.

    The answer says it is the fake, so a stack on fake providers is never
    mistaken for the model.
    """
    words = set(tokens(data.get("question", "")))
    language = str(data.get("language") or "en")
    if words and words <= _SMALL_TALK:
        return {
            "mode": "chat",
            "answer": _FAKE_CHAT.get(language, _FAKE_CHAT["en"]),
            "citations": [],
        }
    content = {w for w in words if len(w) > 3}
    sources = data.get("sources") or []
    cited = [s for s in sources if s.get("kind") == "candidate_record"][:3]
    cited += [
        s
        for s in sources
        if s.get("kind") in ("interview_answer", "cv_excerpt")
        and content & set(tokens(s.get("text", "")))
    ][:3]
    if not cited:
        return {"mode": "no_answer", "answer": "", "citations": []}
    excerpts = [
        f"{s.get('candidate') or ''}: {' / '.join(str(s.get('text', '')).splitlines())[:280]}"
        for s in cited
    ]
    return {
        "mode": "answer",
        "answer": "[fake LLM] " + "\n\n".join(excerpts),
        "citations": [s["id"] for s in cited],
    }


DEFAULT_HANDLERS: dict[str, Handler] = {
    "interview_question": _question,
    "assess_answer": _assess,
    "cv_profile": _cv_profile,
    "probing_topics": _probing,
    "score_criterion": _score,
    "assistant_answer": _assistant,
}


class FakeLLM:
    def __init__(self, overrides: dict[str, Handler] | None = None) -> None:
        self.handlers = {**DEFAULT_HANDLERS, **(overrides or {})}
        self.calls: list[dict[str, Any]] = []

    def _answer(self, messages: list[ChatMessage]) -> str:
        data = extract_data(messages)
        self.calls.append(data)
        handler = self.handlers.get(str(data.get("task")))
        if handler is None:
            return "OK."
        result = handler(data)
        if isinstance(result, Exception):
            raise result
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        priority: Priority,
        max_tokens: int = 1024,
        temperature: float | None = None,
        json_schema: JsonSchema | None = None,
        reasoning_effort: ReasoningEffort | None = None,
        seed: int | None = None,
    ) -> LLMResult:
        text = self._answer(messages)
        prompt = sum(len(m.content) for m in messages) // 4
        return LLMResult(text, MODEL_ID, prompt, max(1, len(text) // 4), "stop")

    async def stream(
        self,
        messages: list[ChatMessage],
        *,
        priority: Priority,
        max_tokens: int = 512,
        temperature: float | None = None,
        reasoning_effort: ReasoningEffort | None = None,
    ) -> AsyncIterator[LLMDelta]:
        text = self._answer(messages)
        # Word-sized pieces so sentence splitting is exercised the way a real stream would.
        for piece in re.findall(r"\S+\s*", text):
            yield LLMDelta(text=piece)
        prompt = sum(len(m.content) for m in messages) // 4
        yield LLMDelta(
            text="", final=LLMResult(text, MODEL_ID, prompt, max(1, len(text) // 4), "stop")
        )
