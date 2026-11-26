"""Document text extraction for PDF / DOCX / TXT with page-level provenance."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


class DocumentParseError(Exception):
    pass


SUPPORTED_TYPES = {"pdf", "docx", "txt"}


@dataclass
class ParsedDocument:
    filename: str
    file_type: str
    pages: list[dict]  # [{"page": 1, "text": "..."}]

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def full_text(self) -> str:
        return "\n\n".join(p["text"] for p in self.pages)

    def summary(self) -> dict:
        return {
            "filename": self.filename,
            "file_type": self.file_type,
            "page_count": self.page_count,
            "char_count": sum(len(p["text"]) for p in self.pages),
        }


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"^[\x7f•●▪]\s*", "• ", text, flags=re.M)  # bullet glyph variants
    text = re.sub(r"[ \t]+", " ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_document(path: str | Path, filename: str | None = None) -> ParsedDocument:
    path = Path(path)
    if not path.exists():
        raise DocumentParseError(f"File not found: {path.name}")
    filename = filename or path.name
    ext = path.suffix.lower().lstrip(".")
    if ext not in SUPPORTED_TYPES:
        raise DocumentParseError(f"Unsupported file type '.{ext}'. Supported: PDF, DOCX, TXT")

    try:
        if ext == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            pages = [{"page": i + 1, "text": _normalize(p.extract_text() or "")} for i, p in enumerate(reader.pages)]
        elif ext == "docx":
            import docx  # python-docx

            document = docx.Document(str(path))
            # Split on explicit page breaks; otherwise a single logical page.
            chunks: list[list[str]] = [[]]
            for para in document.paragraphs:
                if 'w:br w:type="page"' in para._p.xml or "w:type=\"page\"" in para._p.xml:
                    chunks.append([])
                chunks[-1].append(para.text)
            for table in document.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells]
                    if len(cells) >= 2:
                        chunks[-1].append(f"{cells[0]}: {' '.join(cells[1:])}")
            pages = [{"page": i + 1, "text": _normalize("\n".join(c))} for i, c in enumerate(chunks)]
        else:
            raw = path.read_text(encoding="utf-8", errors="replace")
            parts = raw.split("\f") if "\f" in raw else [raw]
            pages = [{"page": i + 1, "text": _normalize(t)} for i, t in enumerate(parts)]
    except DocumentParseError:
        raise
    except Exception as exc:  # corrupt files etc.
        raise DocumentParseError(f"Could not read {filename}: {exc}") from exc

    pages = [p for p in pages if p["text"]] or pages
    if not any(p["text"] for p in pages):
        raise DocumentParseError(f"No extractable text found in {filename} (scanned PDFs are not supported in the POC)")
    return ParsedDocument(filename=filename, file_type=ext, pages=pages)
