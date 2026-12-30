"""Prove that an answer is in the document. Plain code, no AI."""

import re
import unicodedata

from .ai import Answer, Finding

NOT_FOUND = "Not found in this document."
NOT_CONFIRMED = "I could not confirm an answer in this document. Please check it manually."
QUOTES_ONLY = "I could not confirm a short answer, but these parts of the document are about your question. Please read them."


def plain(text: str) -> str:
    """Ignore spacing, quote marks, bullets and dash styles, because PDF text and the AI often change them."""
    text = re.sub(r"[‐‑‒–—−]", "-", text)
    # Category "C" is hidden characters. Word bullets are saved in PDFs as one of these, and the AI writes back another one.
    text = "".join(c for c in text if unicodedata.category(c)[0] != "C")
    return re.sub(r"[\s\"'“”‘’|•▪●○◦*`]", "", text).lower()


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)*", text))


def is_list_item(intro: str, item: str, text: str) -> bool:
    """True if the item stands in the list that the intro line starts, with no new numbered heading between them."""
    part = ""   # the text since the last numbered heading, such as "6.0 CERTIFICATION"
    for line in text.splitlines() + ["0.0 END"]:
        if re.match(r"\s*\d+\.\d+(\.\d+)*\.?\s+\S", line):
            before, found, after = plain(part).partition(plain(intro))
            if found and plain(item) in after:
                return True
            part = ""
        part += line + "\n"
    return False


def find_quote(quote: str, chunks: list[dict]) -> tuple[dict, str] | None:
    """Return the chunk that really contains the quote and the words to show, or None if the AI made it up."""
    if len(plain(quote)) < 3:
        return None
    for chunk in chunks:
        if plain(quote) in plain(chunk["text"]):
            return chunk, quote
    # The AI often joins the first line of a list with one bullet: "The certificate shall state: heat number"
    intro, colon, item = quote.partition(":")
    if len(plain(intro)) >= 10 and len(plain(item)) >= 5:
        for chunk in chunks:
            if is_list_item(intro + colon, item, chunk["text"]):
                return chunk, f"{intro}: … {item.strip()}"
    return None


def codes_missing(question: str, chunks: list[dict]) -> bool:
    """True if the question names a grade or standard, such as X65 or A106, that the text does not contain.

    Without this, the AI sometimes answers a question about X65 with the values of X52.
    """
    codes = re.findall(r"\b[a-z]{1,4}-?\d+[a-z]?\b", question.lower())
    text = " ".join(plain(c["text"]) for c in chunks)
    return any(plain(code) not in text for code in codes)


def confirm_finding(finding: Finding, chunks: list[dict]) -> dict | None:
    source = find_quote(finding.quote, chunks)
    if source is None:
        return None
    chunk, shown = source
    if not numbers(finding.specification) <= numbers(finding.quote):
        return None
    if not numbers(finding.context) <= numbers(chunk["text"]):
        return None
    standard = finding.standard if plain(finding.standard) in plain(chunk["text"]) else ""
    return finding.model_dump() | {"quote": shown, "standard": standard, "page": chunk["page"]}


def confirm_answer(question: str, result: Answer, chunks: list[dict]) -> dict:
    if not result.found:
        return {"answer": NOT_FOUND, "pages": [], "quotes": []}
    proven = [source for source in (find_quote(q, chunks) for q in result.quotes) if source]
    if not proven:
        return {"answer": NOT_CONFIRMED, "pages": [], "quotes": []}
    quotes = list(dict.fromkeys(shown for _, shown in proven))
    allowed = numbers(" ".join(quotes)) | numbers(question)
    answer = result.answer if numbers(result.answer) <= allowed else QUOTES_ONLY  # real quotes, but a value is not in them
    return {"answer": answer, "pages": sorted({c["page"] for c, _ in proven}), "quotes": quotes}
