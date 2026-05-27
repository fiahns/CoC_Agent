from __future__ import annotations

import base64
from io import BytesIO


def extract_pdf_text_from_base64(pdf_base64: str, max_chars: int = 500_000) -> str:
    """Extract text from a base64-encoded PDF.

    This intentionally returns plain text only. The normal module importer then
    owns chunking, entity extraction, review, and package creation.
    """
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("PDF support requires pypdf. Install requirements.txt first.") from exc

    raw = base64.b64decode(pdf_base64)
    reader = PdfReader(BytesIO(raw))
    pages: list[str] = []
    for index, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"\n\n--- Page {index} ---\n{text}")
        if sum(len(part) for part in pages) >= max_chars:
            break
    return "\n".join(pages).strip()[:max_chars]
