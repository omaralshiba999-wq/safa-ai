from __future__ import annotations

import io
from pathlib import Path

SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".pdf"}


class DocumentError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentError("Supported file types are .txt, .md, .markdown, and .pdf.")
    if extension == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise DocumentError("PDF support requires the pypdf package.") from exc
        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:
            raise DocumentError(f"Could not read this PDF: {exc}") from exc
    else:
        text = data.decode("utf-8", errors="replace")
    if not text.strip():
        raise DocumentError("No readable text was found in this file.")
    return text
