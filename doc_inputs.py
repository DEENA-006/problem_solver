"""Extended file upload handling for images, PDFs (text + scanned page render), and code."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from PIL import Image
import pymupdf

ALLOWED_UPLOAD_TYPES = ["jpg", "jpeg", "png", "webp", "pdf", "py", "cpp", "java", "txt", "md"]
MAX_UPLOAD_MB = 10
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
_MAX_PDF_PAGES = 10
_MAX_SCANNED_PAGES = 3
_MAX_TEXT_CHARS = 14_000


def process_uploaded_files(files: list[Any]) -> dict[str, Any]:
    """Process uploaded Streamlit files into normalized image parts and text context."""
    images: list[dict[str, Any]] = []
    text_sections: list[str] = []
    file_names: list[str] = []
    errors: list[str] = []

    for f in files or []:
        name = str(getattr(f, "name", "attachment") or "attachment")
        ext = Path(name).suffix.lower().lstrip(".")
        raw = f.getvalue()

        if len(raw) > MAX_UPLOAD_BYTES:
            errors.append(
                f"'{name}' is {len(raw) / (1024 * 1024):.1f} MB (limit is {MAX_UPLOAD_MB} MB)."
            )
            continue

        if ext in ("jpg", "jpeg", "png", "webp"):
            try:
                with Image.open(io.BytesIO(raw)) as img:
                    img.verify()
                mime = getattr(f, "type", None) or (
                    "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
                )
                images.append({"bytes": raw, "mime_type": mime, "name": name})
                file_names.append(name)
            except Exception:
                errors.append(f"Could not read image '{name}'. Please try PNG or JPG.")
            continue

        if ext == "pdf":
            pdf_res = _process_pdf(raw, name)
            if pdf_res["error"]:
                errors.append(pdf_res["error"])
                continue
            file_names.append(name)
            if pdf_res["text"]:
                text_sections.append(f"--- PDF: {name} ---\n{pdf_res['text']}")
            images.extend(pdf_res["images"])
            continue

        if ext in ("py", "cpp", "java", "txt", "md"):
            if b"\x00" in raw[:4096]:
                errors.append(f"'{name}' appears to be binary rather than source text.")
                continue
            try:
                decoded = raw.decode("utf-8")
            except UnicodeDecodeError:
                decoded = raw.decode("latin-1", errors="replace")
            if len(decoded) > _MAX_TEXT_CHARS:
                decoded = decoded[:_MAX_TEXT_CHARS] + "\n... [truncated for length]"
            file_names.append(name)
            text_sections.append(f"--- File: {name} ---\n```{ext}\n{decoded}\n```")
            continue

        errors.append(f"Unsupported file type '.{ext}' for '{name}'.")

    return {
        "images": images,
        "file_context": "\n\n".join(text_sections),
        "file_names": file_names,
        "errors": errors,
    }


def _process_pdf(raw_bytes: bytes, filename: str) -> dict[str, Any]:
    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    except Exception:
        return {"text": "", "images": [], "error": f"Could not open PDF '{filename}'."}

    try:
        if doc.is_encrypted:
            return {
                "text": "",
                "images": [],
                "error": f"PDF '{filename}' is password-protected. Please unlock it first.",
            }
        page_count = min(len(doc), _MAX_PDF_PAGES)
        extracted_pages: list[str] = []
        scanned_images: list[dict[str, Any]] = []
        char_budget = _MAX_TEXT_CHARS

        for p_idx in range(page_count):
            page = doc[p_idx]
            txt = (page.get_text("text") or "").strip()
            if len(txt) >= 40:
                chunk = f"[Page {p_idx + 1}]\n{txt}"
                if char_budget > 0:
                    extracted_pages.append(chunk[:char_budget])
                    char_budget -= len(chunk[:char_budget])
            elif len(scanned_images) < _MAX_SCANNED_PAGES:
                # Scanned or diagram-only PDF page -> rasterize cleanly for vision model
                pix = page.get_pixmap(dpi=144, alpha=False)
                scanned_images.append(
                    {
                        "bytes": pix.tobytes("png"),
                        "mime_type": "image/png",
                        "name": f"{filename}_page_{p_idx + 1}.png",
                    }
                )

        if not extracted_pages and not scanned_images:
            return {
                "text": "",
                "images": [],
                "error": f"No readable text or pages found in '{filename}'.",
            }
        note = (
            f"\n[Showing first {page_count} of {len(doc)} pages]"
            if len(doc) > _MAX_PDF_PAGES
            else ""
        )
        return {
            "text": ("\n\n".join(extracted_pages) + note).strip(),
            "images": scanned_images,
            "error": None,
        }
    finally:
        doc.close()
