"""Turn an uploaded file into clean text, a fingerprint and chunks. No AI is used here."""

import hashlib
import io
import re
from collections import Counter
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from . import config


def clean(text: str) -> str:
    """PDF text can hold characters that a database cannot store."""
    return text.replace("\x00", "").encode("utf-8", "ignore").decode().strip()


def read_pages(filename: str, data: bytes) -> tuple[list[tuple[int, str]], int]:
    """Return the pages as (number, text), and the total number of pages. DOCX and TXT have no pages, so they count as page 1."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        pages = [(i, p.extract_text() or "") for i, p in enumerate(PdfReader(io.BytesIO(data)).pages, 1)]
    elif ext == ".docx":
        doc = Document(io.BytesIO(data))
        rows = [" | ".join(c.text.strip() for c in r.cells) for t in doc.tables for r in t.rows]
        pages = [(1, "\n".join([p.text for p in doc.paragraphs] + rows))]
    elif ext == ".txt":
        pages = [(1, data.decode("utf-8", errors="replace"))]
    else:
        raise ValueError("Please upload a PDF, DOCX or TXT file.")
    return [(n, clean(t)) for n, t in pages if clean(t)], len(pages)


def unreadable_pages(pages: list[tuple[int, str]], total: int) -> list[int]:
    """Pages where the content is a picture, so only the page header (or nothing) can be read as text."""
    def lines(text: str) -> set[str]:
        return {re.sub(r"\d+", "#", line.strip()) for line in text.splitlines() if line.strip()}

    seen = Counter(line for _, text in pages for line in lines(text))
    header = {line for line, count in seen.items() if len(pages) >= 5 and count > len(pages) / 2}
    good = {n for n, text in pages if sum(map(len, lines(text) - header)) >= 40}
    return [n for n in range(1, total + 1) if n not in good]


def fingerprint(pages: list[tuple[int, str]]) -> str:
    """Same text gives the same ID, even with another file name. Any change in the text gives a new ID.

    The embedding settings are included, because vectors made with other settings cannot be compared.
    """
    settings = (config.EMBEDDING_MODEL, config.CHUNK_SIZE, config.OVERLAP)
    return hashlib.sha256(repr((settings, pages)).encode()).hexdigest()


def make_chunks(pages: list[tuple[int, str]]) -> list[dict]:
    chunks = []
    for page, text in pages:
        start = 0
        while start < len(text):
            end = min(start + config.CHUNK_SIZE, len(text))
            if end < len(text):  # cut at a line or word end, not in the middle of a value
                cut = max(text.rfind("\n", start + config.CHUNK_SIZE // 2, end), text.rfind(" ", start + config.CHUNK_SIZE // 2, end))
                end = cut if cut > 0 else end
            chunks.append({"page": page, "text": text[start:end].strip()})
            if end == len(text):
                break
            start = end - config.OVERLAP
    return chunks
