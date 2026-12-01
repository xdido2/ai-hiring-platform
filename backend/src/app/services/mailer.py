"""Invitation email (the brief's stretch goal: "automated interview invitation emails").

The invite link carries the raw token, which is stored nowhere (only its
hash is). So the email is sent in the same request that creates the token,
straight from the API, not through the job queue: a queued job would park
the raw token in Redis. A failed send never fails the invite: the recruiter
still gets the link to pass on by hand, and the response says no email went.

Delivery is plain SMTP from the standard library, run in a thread. Locally
it goes to Mailpit, which catches every message and shows it in a web UI;
a real relay is a matter of SMTP_* settings.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from app.config import Settings

log = logging.getLogger("app.mail")

SUBJECT = {
    "uz": "Intervyuga taklif: {job}",
    "ru": "Приглашение на интервью: {job}",
    "en": "Interview invitation: {job}",
}
BODY = {
    "uz": (
        "Assalomu alaykum, {name}!\n\n"
        "Siz «{job}» lavozimi bo'yicha birinchi bosqich suhbatiga taklif qilindingiz. "
        "Suhbatni AI-intervyuer o'tkazadi; uni o'zingizga qulay vaqtda, brauzerda o'tishingiz mumkin. "
        "Til va formatni (ovozli yoki matnli) boshlashdan oldin tanlaysiz.\n\n"
        "Havola: {link}\n\n"
        "Havola shaxsiy, {hours} soat amal qiladi va faqat bir marta ishlaydi. Uni boshqalarga bermang.\n"
    ),
    "ru": (
        "Здравствуйте, {name}!\n\n"
        "Приглашаем вас на первый этап собеседования на позицию «{job}». "
        "Интервью проводит AI-интервьюер; пройти его можно в браузере в удобное время. "
        "Язык и формат (голосом или текстом) вы выберете перед началом.\n\n"
        "Ссылка: {link}\n\n"
        "Ссылка личная, действует {hours} ч. и открывает интервью один раз. Не пересылайте её.\n"
    ),
    "en": (
        "Hello {name},\n\n"
        "You are invited to the first-round interview for the {job} position. "
        "It is run by an AI interviewer, in your browser, whenever suits you. "
        "You choose the language and the format (voice or text) before you start.\n\n"
        "Link: {link}\n\n"
        "The link is personal, valid for {hours} hours, and opens the interview once. "
        "Please do not forward it.\n"
    ),
}


@dataclass(frozen=True)
class InviteMail:
    to: str
    subject: str
    body: str


def invite_mail(
    *, to: str, name: str, job_title: str, link: str, language: str, ttl_hours: int
) -> InviteMail:
    lang = language if language in BODY else "en"
    return InviteMail(
        to=to,
        subject=SUBJECT[lang].format(job=job_title),
        body=BODY[lang].format(name=name or to, job=job_title, link=link, hours=ttl_hours),
    )


def _deliver(settings: Settings, message: EmailMessage) -> None:
    assert settings.smtp_host is not None
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user and settings.smtp_password is not None:
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


async def send(settings: Settings, mail: InviteMail) -> bool:
    """True when the relay accepted the message; False when mail is not
    configured or the send failed (logged without the address or the link)."""
    if settings.smtp_host is None:
        return False
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = mail.to
    message["Subject"] = mail.subject
    message.set_content(mail.body)
    try:
        await asyncio.to_thread(_deliver, settings, message)
    except (OSError, smtplib.SMTPException) as error:
        log.warning("invite email not sent", extra={"error": type(error).__name__})
        return False
    return True
