"""PDF / DOCX / TXT -> pages of text, with the type decided by content.

Text extraction only, no rendering (SEC-13). Bounded on every axis a hostile
file can attack: bytes (upload limit), pages, uncompressed DOCX size (zip
bomb), output characters. Lives in services/, not domain/, because it leans
on pypdf and python-docx; domain/ stays standard-library only.
"""

from __future__ import annotations

import io
import zipfile

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.domain.documents.chunking import Page

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT = "text/plain"

EXTENSIONS = {PDF: "pdf", DOCX: "docx", TXT: "txt"}


class UnsupportedType(Exception):
    pass


class ParseError(Exception):
    """Carries a human-readable reason; it ends up in documents.error (FR-B-10)."""


def sniff(data: bytes) -> str:
    """Magic bytes, never the client's Content-Type or file extension."""
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" in archive.namelist():
                    return DOCX
        except zipfile.BadZipFile:
            pass
        raise UnsupportedType("zip archive that is not a DOCX document")
    if b"\x00" in data[:4096]:
        raise UnsupportedType("binary file that is not PDF or DOCX")
    try:
        data[:65536].decode("utf-8")
    except UnicodeDecodeError as error:
        if error.start < 65536 - 4:  # a multi-byte char cut at the sample edge is fine
            raise UnsupportedType("text file that is not UTF-8") from None
    return TXT


def parse(
    data: bytes, mime: str, *, max_pages: int, max_docx_bytes: int, max_chars: int
) -> list[Page]:
    if mime == PDF:
        pages = _pdf(data, max_pages)
    elif mime == DOCX:
        pages = _docx(data, max_docx_bytes)
    elif mime == TXT:
        pages = [Page(1, data.decode("utf-8", errors="replace"))]
    else:
        raise ParseError(f"unsupported type {mime}")
    total = 0
    bounded: list[Page] = []
    for page in pages:
        remaining = max_chars - total
        if remaining <= 0:
            break
        bounded.append(Page(page.number, page.text[:remaining]))
        total += len(page.text)
    if not any(page.text.strip() for page in bounded):
        # "Parsed successfully, but empty" is a failure too: a scanned PDF with
        # no text layer must not silently become an empty corpus.
        raise ParseError("no extractable text (scanned image or empty document)")
    return bounded


def _pdf(data: bytes, max_pages: int) -> list[Page]:
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise ParseError("the PDF is password-protected")
        if len(reader.pages) > max_pages:
            raise ParseError(f"the PDF has {len(reader.pages)} pages; the limit is {max_pages}")
        return [Page(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]
    except ParseError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError, RecursionError) as error:
        raise ParseError(f"the PDF could not be read ({type(error).__name__})") from None


def _docx(data: bytes, max_uncompressed: int) -> list[Page]:
    from docx import Document as DocxDocument  # python-docx's parser has entity resolution off

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            total = sum(info.file_size for info in archive.infolist())
            if total > max_uncompressed:
                raise ParseError("the DOCX expands beyond the allowed size")
        document = DocxDocument(io.BytesIO(data))
    except ParseError:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as error:
        raise ParseError(f"the DOCX could not be read ({type(error).__name__})") from None
    lines: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            lines.append("")
            continue
        style = (paragraph.style.name or "") if paragraph.style is not None else ""
        lines.append(f"# {text}" if style.startswith("Heading") else text)
    for table in document.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    return [Page(1, "\n".join(lines))]
