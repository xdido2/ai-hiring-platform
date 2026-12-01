"""FR-E-06: quotes are matched back to their stored source."""

from __future__ import annotations

from app.domain.rubric.evidence import locate, span_ms

ANSWER = "Well, I ran Alembic migrations in production, and we always tested the downgrade first."


def test_exact_quote_is_verified_with_its_offset() -> None:
    match = locate("ran Alembic migrations in production", ANSWER)
    assert match.status == "verified_exact"
    assert (
        ANSWER[match.offset : match.offset + match.length] == "ran Alembic migrations in production"
    )  # type: ignore[operator]


def test_case_and_punctuation_noise_is_still_exact_or_fuzzy() -> None:
    assert locate("I RAN ALEMBIC MIGRATIONS IN PRODUCTION", ANSWER).status == "verified_exact"
    assert locate("we always tested the downgrade first.", ANSWER).status == "verified_exact"
    assert locate("we always tested downgrade first", ANSWER).status == "verified_fuzzy"


def test_invented_quote_is_unverified() -> None:
    assert locate("I designed the PostgreSQL query planner", ANSWER).status == "unverified"
    assert locate("ok", ANSWER).status == "unverified"  # too short to prove anything


def test_uzbek_apostrophes_match_across_variants() -> None:
    source = "Men oʻzim migratsiyalarni yozganman va gʻoyalarni sinab koʻrganman."
    assert locate("men o'zim migratsiyalarni yozganman", source).status == "verified_exact"
    split = "Men o 'zim migratsiyalarni yozganman"  # the STT split
    assert locate("o'zim migratsiyalarni", split).status == "verified_exact"


def test_quote_maps_to_word_timings() -> None:
    words = [
        {"w": w, "s": 1000 + i * 300, "e": 1250 + i * 300} for i, w in enumerate(ANSWER.split())
    ]
    start, end = span_ms("ran Alembic migrations", words, fallback=(0, 0))
    assert (start, end) == (1000 + 2 * 300, 1250 + 4 * 300)
    assert span_ms("nothing like this at all", words, fallback=(5, 6)) == (5, 6)


def test_quote_stitched_with_an_ellipsis_is_checked_fragment_by_fragment() -> None:
    source = "p99 dropped from 800 ms to 120 ms, throughput tripled. To measure it I ran k6 load tests in staging."
    stitched = locate("p99 dropped from 800 ms to 120 ms ... I ran k6 load tests", source)
    assert stitched.status == "verified_fuzzy"  # every fragment real, the join never said
    assert (
        locate("p99 dropped from 800 ms to 120 ms ... I ran JMeter load tests", source).status
        == "unverified"
    )
    assert (
        locate("I ran k6 load tests ... p99 dropped from 800 ms", source).status == "unverified"
    )  # order matters
