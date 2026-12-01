"""S11 domain: chunk boundaries from VAD traces, sentence cuts from awkward text.
Millisecond tests, no audio device, no network (code-layout.md "Two placements")."""

from __future__ import annotations

from app.domain.interview.chunking import (
    FRAME_MS,
    ChunkClosed,
    ChunkerConfig,
    SpeechStarted,
    TurnChunker,
    TurnEnded,
)
from app.domain.interview.sentences import SentenceSplitter


def trace(pattern: list[tuple[bool, int]]) -> list[tuple[int, bool]]:
    """[(is_speech, duration_ms)] -> 32 ms frames."""
    frames: list[tuple[int, bool]] = []
    t = 0
    for speech, duration in pattern:
        for _ in range(duration // FRAME_MS):
            frames.append((t, speech))
            t += FRAME_MS
    return frames


def run(pattern: list[tuple[bool, int]], config: ChunkerConfig | None = None) -> list[object]:
    chunker = TurnChunker(config or ChunkerConfig())
    events: list[object] = []
    for start, speech in trace(pattern):
        events.extend(chunker.feed(start, speech))
    return events


def test_short_pause_inside_a_short_chunk_does_not_close_it() -> None:
    events = run([(False, 320), (True, 1000), (False, 320), (True, 800), (False, 700)])
    chunks = [e for e in events if isinstance(e, ChunkClosed)]
    # The 320 ms pause after only 1 s of speech does not cut; one chunk spans both parts.
    assert len(chunks) == 1 and (chunks[0].start_ms, chunks[0].end_ms) == (320, 2432)
    assert isinstance(events[0], SpeechStarted) and isinstance(events[-1], TurnEnded)


def test_long_answer_uploads_chunks_while_talking() -> None:
    # 3 s, pause, 3 s, pause, 1 s, end: two pause-closed chunks before the turn ends.
    events = run(
        [(True, 3008), (False, 320), (True, 3008), (False, 320), (True, 992), (False, 704)]
    )
    reasons = [e.reason for e in events if isinstance(e, ChunkClosed)]
    assert reasons == ["pause", "pause", "turn_end"]
    ended = [e for e in events if isinstance(e, TurnEnded)]
    assert len(ended) == 1


def test_monologue_is_capped() -> None:
    events = run([(True, 26_016), (False, 704)])
    reasons = [e.reason for e in events if isinstance(e, ChunkClosed)]
    assert reasons[0] == "cap"


def test_noise_blip_does_not_start_a_turn() -> None:
    assert run([(True, 96), (False, 1000)]) == []


def test_force_end_closes_the_open_chunk() -> None:
    chunker = TurnChunker(ChunkerConfig())
    for start, speech in trace([(True, 1500)]):
        chunker.feed(start, speech)
    events = chunker.force_end()
    assert isinstance(events[0], ChunkClosed) and isinstance(events[1], TurnEnded)


def split_all(pieces: list[str]) -> list[str]:
    splitter = SentenceSplitter()
    out: list[str] = []
    for piece in pieces:
        out.extend(splitter.feed(piece))
    return out + splitter.flush()


def test_sentences_stream_in_order() -> None:
    text = "Thank you for that. Now, could you tell me about migrations? What went wrong once?"
    assert split_all([w + " " for w in text.split()]) == [
        "Thank you for that.",
        "Now, could you tell me about migrations?",
        "What went wrong once?",
    ]


def test_abbreviations_and_numbers_do_not_split() -> None:
    text = "We used e.g. Alembic and Postgres 16.4 in prod. Dr. Smith reviewed it. Next question please."
    assert split_all([text]) == [
        "We used e.g. Alembic and Postgres 16.4 in prod.",
        "Dr. Smith reviewed it.",
        "Next question please.",
    ]


def test_short_fragments_are_merged() -> None:
    assert split_all(["Ok. ", "Tell me about your last project. "]) == [
        "Ok. Tell me about your last project."
    ]


def test_a_reply_that_never_ends_a_sentence_is_still_cut() -> None:
    text = "and then " * 40
    parts = split_all([text])
    assert len(parts) > 1 and all(len(p) <= 221 for p in parts)


def test_uzbek_question() -> None:
    assert split_all(["Rahmat. Keyingi savol: PostgreSQL bilan qanday ishlagansiz? "]) == [
        "Rahmat. Keyingi savol: PostgreSQL bilan qanday ishlagansiz?"
    ]
