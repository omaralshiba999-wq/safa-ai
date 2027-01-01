from __future__ import annotations

import csv
import io
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | IMAGE_EXTENSIONS | {".pdf", ".docx", ".xlsx"}


class DocumentError(ValueError):
    pass


@dataclass
class ExtractedDocument:
    text: str
    kind: str
    status: str = "indexed"
    metadata: dict[str, Any] = field(default_factory=dict)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1256", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise DocumentError("PDF support requires the pypdf package.") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"[صفحة {index}]\n{text}")
        return "\n\n".join(pages)
    except Exception as exc:
        raise DocumentError(f"Could not read this PDF: {exc}") from exc


def _extract_docx(data: bytes) -> str:
    try:
        from docx import Document
    except ImportError as exc:
        raise DocumentError("DOCX support requires the python-docx package.") from exc
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentError(f"Could not read this DOCX: {exc}") from exc
    parts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n\n".join(parts)


def _extract_xlsx(data: bytes) -> tuple[str, dict[str, Any]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise DocumentError("XLSX support requires the openpyxl package.") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise DocumentError(f"Could not read this XLSX: {exc}") from exc
    parts: list[str] = []
    sheet_names = []
    for sheet in workbook.worksheets:
        sheet_names.append(sheet.title)
        rows = []
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if value is None else str(value).strip() for value in row]
            if any(cells):
                rows.append(" | ".join(cells))
            if len(rows) >= 2000:
                rows.append("[تم إيقاف القراءة عند 2000 صف في هذه الورقة]")
                break
        if rows:
            parts.append(f"[ورقة: {sheet.title}]\n" + "\n".join(rows))
    return "\n\n".join(parts), {"sheets": sheet_names}


def _extract_csv(data: bytes) -> str:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = []
    for row in csv.reader(io.StringIO(text), dialect):
        cells = [cell.strip() for cell in row]
        if any(cells):
            rows.append(" | ".join(cells))
        if len(rows) >= 2000:
            rows.append("[تم إيقاف القراءة عند 2000 صف]")
            break
    return "\n".join(rows)


def _extract_image(
    filename: str,
    data: bytes,
    *,
    tesseract_cmd: str = "tesseract",
    ocr_languages: str = "ara+eng",
) -> ExtractedDocument:
    metadata: dict[str, Any] = {}
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            metadata = {
                "format": image.format,
                "width": image.width,
                "height": image.height,
                "mode": image.mode,
            }
    except Exception as exc:
        raise DocumentError(f"Could not read this image: {exc}") from exc

    executable = shutil.which(tesseract_cmd) or (
        tesseract_cmd if Path(tesseract_cmd).exists() else None
    )
    if not executable:
        # Honest degraded state: the image is stored/indexed as metadata only
        # until a Tesseract binary is available on the host.
        return ExtractedDocument(
            text=(
                f"[صورة: {filename} — {metadata.get('width')}×{metadata.get('height')}]\n"
                "لم يُستخرج نص من الصورة لأن محرك OCR (Tesseract) غير مثبت على الخادم. "
                "ثبّت tesseract-ocr وحزم اللغات العربية/الإنجليزية ثم أعد رفع الصورة."
            ),
            kind="image",
            status="ocr_unavailable",
            metadata={**metadata, "ocr": "unavailable"},
        )

    suffix = Path(filename).suffix.lower() or ".png"
    with tempfile.TemporaryDirectory(prefix="safa-ocr-") as tmp:
        image_path = Path(tmp) / f"input{suffix}"
        image_path.write_bytes(data)
        try:
            completed = subprocess.run(
                [executable, str(image_path), "stdout", "-l", ocr_languages],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DocumentError(f"OCR failed: {exc}") from exc
    text = completed.stdout.strip()
    if completed.returncode != 0 or not text:
        detail = (completed.stderr or "").strip()[:300]
        return ExtractedDocument(
            text=(
                f"[صورة: {filename}]\nتعذّر استخراج نص واضح عبر OCR."
                + (f" تفاصيل المحرك: {detail}" if detail else "")
            ),
            kind="image",
            status="ocr_failed",
            metadata={**metadata, "ocr": "failed"},
        )
    return ExtractedDocument(
        text=text,
        kind="image",
        status="indexed",
        metadata={**metadata, "ocr": "tesseract", "ocr_languages": ocr_languages},
    )


def extract_document(
    filename: str,
    data: bytes,
    *,
    tesseract_cmd: str = "tesseract",
    ocr_languages: str = "ara+eng",
) -> ExtractedDocument:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentError(
            "Supported file types are .txt, .md, .markdown, .csv, .pdf, .docx, "
            ".xlsx, .png, .jpg, .jpeg, .webp, .bmp, and .tiff."
        )
    metadata: dict[str, Any] = {}
    if extension == ".pdf":
        text, kind = _extract_pdf(data), "pdf"
    elif extension == ".docx":
        text, kind = _extract_docx(data), "docx"
    elif extension == ".xlsx":
        text, metadata = _extract_xlsx(data)
        kind = "xlsx"
    elif extension == ".csv":
        text, kind = _extract_csv(data), "csv"
    elif extension in IMAGE_EXTENSIONS:
        return _extract_image(
            filename, data, tesseract_cmd=tesseract_cmd, ocr_languages=ocr_languages
        )
    else:
        text, kind = _decode(data), "text"
    if not text.strip():
        raise DocumentError("No readable text was found in this file.")
    return ExtractedDocument(text=text, kind=kind, metadata=metadata)


def extract_text(filename: str, data: bytes) -> str:
    """Backward-compatible helper used by v1 code and tests."""
    return extract_document(filename, data).text


def ocr_available(tesseract_cmd: str = "tesseract") -> bool:
    return bool(shutil.which(tesseract_cmd) or Path(tesseract_cmd).exists())
