"""Document text -> retrieval chunks. Section-aware, page-tracked, deterministic.

(Not audio: STT chunking is domain/interview/chunking.py.)

Each chunk carries `section_path` ("Experience > Acme Corp"), which restores
the context a bare chunk loses and measurably helps both retrieval and how
the model reads a quote. Size is estimated at ~4 chars per token: there is no
tokenizer for a hosted model, and the estimate only has to bound a prompt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class Page:
    number: int
    text: str


@dataclass(frozen=True)
class Chunk:
    index: int
    content: str
    token_count: int
    page_from: int
    page_to: int
    section_path: str | None


_MD_HEADING = re.compile(r"^(#{1,3})\s+(.+)$")


def _heading_level(line: str) -> tuple[int, str] | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 80:
        return None
    md = _MD_HEADING.match(stripped)
    if md:
        return len(md.group(1)), md.group(2).strip()
    words = stripped.rstrip(":").split()
    if len(words) > 8 or stripped.endswith((".", ",", ";")):
        return None
    if stripped.isupper() and any(c.isalpha() for c in stripped):
        return 1, stripped.rstrip(":").title()
    if stripped.endswith(":") and len(words) <= 6:
        return 2, stripped.rstrip(":")
    return None


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def chunk_pages(
    pages: list[Page], *, target_tokens: int = 400, overlap_ratio: float = 0.15
) -> list[Chunk]:
    target_chars = target_tokens * CHARS_PER_TOKEN
    overlap_chars = int(target_chars * overlap_ratio)
    chunks: list[Chunk] = []
    headings: list[str] = []
    buffer: list[str] = []
    buffer_pages: list[int] = []
    buffer_section: str | None = None

    def flush(carry: bool) -> None:
        nonlocal buffer, buffer_pages
        content = "\n".join(buffer).strip()
        if content:
            chunks.append(
                Chunk(
                    index=len(chunks),
                    content=content,
                    token_count=estimate_tokens(content),
                    page_from=min(buffer_pages),
                    page_to=max(buffer_pages),
                    section_path=buffer_section,
                )
            )
        if carry and content:
            # Overlap: keep the tail sentences so a fact split across the
            # boundary is whole in at least one chunk.
            tail = content[-overlap_chars:]
            cut = tail.find(". ")
            tail = tail[cut + 2 :] if 0 <= cut < len(tail) - 2 else tail
            buffer, buffer_pages = [tail], [buffer_pages[-1]]
        else:
            buffer, buffer_pages = [], []

    for page in pages:
        for paragraph in re.split(r"\n\s*\n|\n(?=[-•*]\s)", page.text):
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            heading = _heading_level(paragraph.splitlines()[0]) if paragraph else None
            if heading:
                level, title = heading
                if buffer:
                    flush(carry=False)
                headings = [*headings[: level - 1], title]
                buffer_section = " > ".join(headings)
                rest = "\n".join(paragraph.splitlines()[1:]).strip()
                if not rest:
                    continue
                paragraph = rest
            if buffer_section is None and headings:
                buffer_section = " > ".join(headings)
            # A paragraph longer than a chunk is split on sentence boundaries.
            pieces = [paragraph]
            if len(paragraph) > target_chars:
                pieces = _split_long(paragraph, target_chars)
            for piece in pieces:
                if buffer and sum(len(b) for b in buffer) + len(piece) > target_chars:
                    flush(carry=True)
                buffer.append(piece)
                buffer_pages.append(page.number)
    if buffer:
        flush(carry=False)
    return chunks


def _split_long(text: str, limit: int) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out: list[str] = []
    current = ""
    for sentence in sentences:
        while len(sentence) > limit:  # one giant "sentence": hard cut
            out.append(sentence[:limit])
            sentence = sentence[limit:]
        if current and len(current) + len(sentence) + 1 > limit:
            out.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        out.append(current)
    return out
