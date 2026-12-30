"""Prove that an answer is in the document. Plain code, no AI."""

import re

from .ai import Answer, Finding

NOT_FOUND = "Not found in this document."
NOT_CONFIRMED = "I could not confirm an answer in this document. Please check it manually."


def plain(text: str) -> str:
    """Ignore spacing, quote marks and dash styles, because PDF text often changes them."""
    return re.sub(r"[\s\"'“”‘’|•*`]", "", re.sub(r"[‐‑‒–—−]", "-", text)).lower()


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", text))


def find_quote(quote: str, chunks: list[dict]) -> dict | None:
    """Return the chunk that really contains the quote, or None if the AI made it up."""
    wanted = plain(quote)
    if len(wanted) < 3:
        return None
    return next((c for c in chunks if wanted in plain(c["text"])), None)


def codes_missing(question: str, chunks: list[dict]) -> bool:
    """True if the question names a grade or standard, such as X65 or A106, that the text does not contain.

    Without this, the AI sometimes answers a question about X65 with the values of X52.
    """
    codes = re.findall(r"\b[a-z]{1,4}-?\d+[a-z]?\b", question.lower())
    text = " ".join(plain(c["text"]) for c in chunks)
    return any(plain(code) not in text for code in codes)


def confirm_finding(finding: Finding, chunks: list[dict]) -> dict | None:
    chunk = find_quote(finding.quote, chunks)
    if chunk is None:
        return None
    if not numbers(finding.specification) <= numbers(finding.quote):
        return None
    if not numbers(finding.context) <= numbers(chunk["text"]):
        return None
    standard = finding.standard if plain(finding.standard) in plain(chunk["text"]) else ""
    return finding.model_dump() | {"standard": standard, "page": chunk["page"]}


def confirm_answer(question: str, result: Answer, chunks: list[dict]) -> dict:
    if not result.found:
        return {"answer": NOT_FOUND, "pages": [], "quotes": []}
    sources = [(q, find_quote(q, chunks)) for q in result.quotes]
    proven = [(q, c["page"]) for q, c in sources if c]
    allowed = numbers(" ".join(q for q, _ in proven)) | numbers(question)
    if not proven or not numbers(result.answer) <= allowed:
        return {"answer": NOT_CONFIRMED, "pages": [], "quotes": []}
    return {"answer": result.answer, "pages": sorted({p for _, p in proven}), "quotes": [q for q, _ in proven]}
