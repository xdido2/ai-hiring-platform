"""How a rubric turns into an interview plan, and the fixed fallback questions.

The fallback questions are what the candidate hears when the LLM fails
(EC-S-04/05): a bounded retry, then a fixed question built from the
criterion's probe_hint, flagged `fallback_question` on the turn. The
interview continues; a provider failure never ends it or costs the candidate.
"""

from __future__ import annotations

from typing import Any

from app.domain.interview.state import CriterionPlan, Message

_FALLBACK: dict[str, dict[str, str]] = {
    "en": {
        "greet": "Hello, I am the AI interviewer for this role. The interview is recorded and transcribed, "
        "and a person on the hiring team makes the decision. You can ask me to repeat any question. "
        "Could you briefly introduce yourself?",
        "question": "Let us talk about {topic}. Could you describe your experience with it?",
        "followup": "Could you give me a concrete example of that? What exactly did you do?",
        "cv_probe": "Your CV mentions {topic}. Could you tell me more about it?",
        "nudge": "Take your time. Whenever you are ready, please go ahead.",
        "rephrase": "Let me ask it differently: what is your experience with {topic}?",
        "wrap_up": "Thank you, that covers my questions. Do you have any questions about the next steps?",
        "closing": "Thank you for your time. The hiring team will review the interview and get back to you.",
    },
    "ru": {
        "greet": "Здравствуйте, я ИИ-интервьюер по этой вакансии. Интервью записывается и расшифровывается, "
        "а решение принимает человек из команды найма. Вы можете попросить повторить любой вопрос. "
        "Расскажите, пожалуйста, коротко о себе.",
        "question": "Давайте поговорим о теме: {topic}. Расскажите о своём опыте.",
        "followup": "Можете привести конкретный пример? Что именно делали вы?",
        "cv_probe": "В вашем резюме упомянуто: {topic}. Расскажите подробнее.",
        "nudge": "Не торопитесь. Когда будете готовы, отвечайте.",
        "rephrase": "Спрошу иначе: какой у вас опыт с темой «{topic}»?",
        "wrap_up": "Спасибо, мои вопросы закончились. Есть ли у вас вопросы о следующих шагах?",
        "closing": "Спасибо за уделённое время. Команда найма изучит интервью и свяжется с вами.",
    },
    "uz": {
        "greet": "Assalomu alaykum, men ushbu lavozim bo'yicha sun'iy intellekt suhbatdoshiman. Suhbat yozib "
        "olinadi va matnga o'giriladi, qarorni esa jamoadagi inson qabul qiladi. Istalgan savolni takrorlashni "
        "so'rashingiz mumkin. Iltimos, o'zingiz haqingizda qisqacha gapirib bering.",
        "question": "Keling, {topic} haqida gaplashamiz. Bu boradagi tajribangizni aytib bering.",
        "followup": "Aniq misol keltira olasizmi? Aynan siz nima qildingiz?",
        "cv_probe": "Rezyumengizda {topic} qayd etilgan. Batafsilroq aytib bera olasizmi?",
        "nudge": "Shoshilmang. Tayyor bo'lganingizda javob bering.",
        "rephrase": "Boshqacha so'rayman: {topic} bo'yicha tajribangiz qanday?",
        "wrap_up": "Rahmat, savollarim tugadi. Keyingi bosqichlar haqida savolingiz bormi?",
        "closing": "Vaqtingiz uchun rahmat. Jamoa suhbatni ko'rib chiqib, siz bilan bog'lanadi.",
    },
}


def fallback_text(kind: str, language: str, *, topic: str | None = None) -> str:
    table = _FALLBACK.get(language, _FALLBACK["en"])
    template = table.get(kind, table["question"])
    return template.format(topic=topic or "your recent work")


def plan_from_rubric(criteria: list[dict[str, Any]]) -> list[CriterionPlan]:
    """Rubric rows -> the coverage plan. Red flags are `passive`: never asked,
    scored only if they surface on their own (schema.dbml rubric_criteria.kind)."""
    return [
        CriterionPlan(
            criterion_id=str(c["id"]),
            code=c["code"],
            title=c["title"],
            kind=str(c["kind"]),
            weight=float(c["weight"]),
            probe_hint=c.get("probe_hint"),
            status="passive" if str(c["kind"]) == "red_flag" else "pending",
            followups=0,
            reason=None,
        )
        for c in criteria
    ]


def history_for_prompt(messages: list[Message], limit: int = 6) -> list[dict[str, str]]:
    return [
        {"speaker": m["role"], "text": m["text"]}
        for m in messages[-limit:]
        if m["role"] in ("interviewer", "candidate") and m["text"]
    ]
