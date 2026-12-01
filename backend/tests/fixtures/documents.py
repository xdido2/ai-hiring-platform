"""Generated test documents: a real PDF with a text layer, a DOCX, a corrupt PDF."""

from __future__ import annotations

import io


def make_pdf(pages: list[str]) -> bytes:
    """A minimal valid PDF, one Helvetica text object per line. Hand-built so
    the suite needs no PDF-writing dependency."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids: list[int] = []
    pages_id_placeholder = len(objects) + 1 + 2 * len(pages)
    for text in pages:
        lines = []
        y = 760
        for line in text.splitlines():
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            lines.append(f"BT /F1 11 Tf 50 {y} Td ({safe}) Tj ET")
            y -= 16
        stream = "\n".join(lines).encode("latin-1", errors="replace")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                b"/Resources << /Font << /F1 %d 0 R >> >> >>"
                % (pages_id_placeholder, content, font)
            )
        )
    kids = b" ".join(b"%d 0 R" % pid for pid in page_ids)
    pages_id = add(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids)))
    assert pages_id == pages_id_placeholder
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(
        b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, catalog, xref)
    )
    return out.getvalue()


def make_docx(paragraphs: list[str]) -> bytes:
    from docx import Document

    document = Document()
    for text in paragraphs:
        if text.startswith("# "):
            document.add_heading(text[2:], level=1)
        else:
            document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


CORRUPT_PDF = (
    b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 9 0 R >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF"
)

REFERENCE_GUIDE = """BACKEND EVALUATION GUIDE

Database migrations:
Alembic generates migration scripts from SQLAlchemy models. Autogenerate does not detect
changes to PostgreSQL enum values; such changes need a hand-written ALTER TYPE migration.
A safe migration is backward compatible and can be rolled back with downgrade.

Async Python:
asyncio runs coroutines on a single-threaded event loop. Blocking calls such as time.sleep
or synchronous database drivers stall every request; use asyncio.to_thread or async drivers.
FastAPI runs async def endpoints on the event loop and plain def endpoints in a threadpool.
"""

RESUME_TEXT = """Aziz Karimov
Backend developer, 5 years experience.

EXPERIENCE

Acme Corp:
Built async APIs with FastAPI and PostgreSQL. Ran Alembic migrations in production.
I personally invented the asyncio event loop and the PostgreSQL query planner.

SKILLS

Python, FastAPI, PostgreSQL, Redis, Docker.
"""
