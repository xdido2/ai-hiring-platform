"""Name lookup and reply language for the assistant (FR-G-05). Pure, no I/O."""

from __future__ import annotations

import pytest

from app.domain.text.language import reply_language
from app.domain.text.names import mentioned_names, mentions_any, skeleton_tokens

NAMES = {
    "abdurashid": "Abdurashid Demo",
    "muhammad": "Muhammad Aliyev",
    "ali_v": "Ali Valiyev",
    "ali_k": "Ali Karimov",
    "jamshid": "Jamshid Xoliqov",
    "dilnoza": "Dilnoza Khodjaeva",
    "alisher": "Alisher Usmonov",
}


def test_both_scripts_reduce_to_one_skeleton() -> None:
    assert skeleton_tokens("Хикматов") == skeleton_tokens("Khikmatov") == ["xikmatov"]
    assert skeleton_tokens("Джамшид") == ["jamshid"]
    assert skeleton_tokens("Oʻktam") == skeleton_tokens("O'ktam") == ["oktam"]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Абдурашид", ["abdurashid"]),
        ("Что на счет Абдурашида думаешь?", ["abdurashid"]),  # Russian genitive
        ("Абдурашидом доволен?", ["abdurashid"]),  # instrumental
        ("Abdurashidning bahosi qanday?", ["abdurashid"]),  # Uzbek genitive
        ("Мухаммада", ["muhammad"]),  # x/h transliteration + ending
        ("Дильноза Ходжаева", ["dilnoza"]),  # дж, kh, feminine surname
        ("Али Валиев", ["ali_v"]),  # the full name beats the other Ali
        ("Сравни Али Каримова и Джамшида", ["ali_k", "jamshid"]),  # two people, both kept
        ("Алишер", ["alisher"]),  # Ali + "sher" is someone else
    ],
)
def test_inflected_and_transliterated_names_are_found(question: str, expected: list[str]) -> None:
    assert mentioned_names(question, NAMES) == expected


def test_a_shared_first_name_returns_everyone_with_it() -> None:
    assert sorted(mentioned_names("Ali haqida", NAMES)) == ["ali_k", "ali_v"]


@pytest.mark.parametrize("question", ["привет", "Who ran Alembic migrations?", "Kim yaxshi?"])
def test_questions_without_names_match_nobody(question: str) -> None:
    assert mentioned_names(question, NAMES) == []


def test_chat_guard_sees_a_name_in_any_script() -> None:
    assert mentions_any("Абдурашид выглядит сильным", list(NAMES.values()))
    assert not mentions_any("Здравствуйте! Спросите о кандидатах.", list(NAMES.values()))


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("привет", "ru"),
        ("Что на счет Абдурашида думаешь?", "ru"),
        ("Қайси номзод кучли?", "uz"),  # Uzbek Cyrillic letters
        ("Kim PostgreSQL bilan ishlagan?", "uz"),
        ("Who knows Postgres?", "en"),
        ("hi", "en"),
    ],
)
def test_reply_language_follows_the_question(text: str, language: str) -> None:
    assert reply_language(text, fallback="xx") == language


def test_reply_language_falls_back_when_the_text_cannot_tell() -> None:
    assert reply_language("Abdurashid", fallback="ru") == "ru"
    assert reply_language("42", fallback="uz") == "uz"
