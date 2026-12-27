from __future__ import annotations

import io
import re
from pathlib import Path

from pypdf import PdfReader


def normalize_text(raw_text: str) -> str:
    """Clean line endings and collapse excessive blank lines."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_document_text(file_bytes: bytes, filename: str = "document.txt") -> str:
    """Extract clean plain text from an uploaded PDF, TXT, or Markdown file."""
    suffix = Path(filename).suffix.lower()

    if suffix == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
        except Exception as exc:  # noqa: BLE001 - pypdf raises many kinds of errors on bad files
            raise ValueError(f"We could not read '{filename}'. Is it a valid, unlocked PDF?") from exc
        return normalize_text("\n\n".join(p for p in pages if p))

    # Plain text / Markdown
    decoded = file_bytes.decode("utf-8", errors="replace")
    cleaned = normalize_text(decoded)
    if not cleaned:
        raise ValueError(f"Uploaded file '{filename}' contains no readable text.")
    return cleaned
