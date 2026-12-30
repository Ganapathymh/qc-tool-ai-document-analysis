"""The two things a user can do with a document: run the QC checklist, or ask a question."""

from concurrent.futures import ThreadPoolExecutor

from . import ai, config, search, verify
from .categories import CATEGORIES


def check_category(category: tuple, chunks: list[dict]) -> dict:
    """Answer one category from the chunks that the search found for it."""
    code, name, query = category
    row = {"code": code, "name": name, "findings": [], "removed": 0, "error": False}
    try:
        task = (
            f"List EVERY requirement in the extracts about {name}. Related topics: {query}, and similar. "
            "These topics are only examples, so include other items of the same kind. "
            "Go through each table row by row and give one finding per row or value. "
            "One sentence can hold values for several topics, so check every sentence and take the part that fits. "
            "Keep the full limit in the specification, such as maximum, minimum or not accepted. "
            f"Leave out requirements that are not about {name}. Return an empty list if there are none."
        )
        found = ai.ask_llm(task, chunks, ai.Findings).findings
    except Exception as exc:  # one failed category must not lose the others
        print(f"Category {code} failed: {type(exc).__name__}")
        return row | {"error": True}
    found = [f for f in found if f.specification.strip().upper() not in ("", "N/A")]
    confirmed = [f for f in (verify.confirm_finding(f, chunks) for f in found) if f]
    return row | {"findings": confirmed, "removed": len(found) - len(confirmed)}


def run_checklist(doc_id: str, codes: set[str]) -> list[dict]:
    """Check the given categories."""
    todo = [c for c in CATEGORIES if c[0] in codes]
    if not todo:
        return []
    chunk_lists = search.find_chunks(doc_id, [f"{name}: {query}" for _, name, query in todo], config.CHECKLIST_TOP_K)
    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(check_category, todo, chunk_lists))


def review_answer(question: str, answer: dict, chunks: list[dict]) -> dict:
    """Second AI call: a real quote can still answer a different question, such as X52 values for X65."""
    if not answer["quotes"]:
        return answer
    quotes = "\n".join(answer["quotes"])
    task = (
        "Check another assistant's answer strictly. If the question names a grade, standard, product or test that the "
        "document does not cover, the subject is not the same. An answer that corrects a wrong value in the question is fine.\n"
        f"QUESTION: {question}\nANSWER: {answer['answer']}\nQUOTES:\n{quotes}"
    )
    review = ai.ask_llm(task, chunks, ai.Review)
    if review.same_subject and review.answer_supported:
        return answer
    return {"answer": verify.NOT_CONFIRMED if review.same_subject else verify.NOT_FOUND, "pages": [], "quotes": []}


def answer_question(doc_id: str, question: str) -> dict:
    chunks = search.find_chunks(doc_id, [question], config.TOP_K)[0]
    if verify.codes_missing(question, chunks):
        return {"answer": verify.NOT_FOUND, "pages": [], "quotes": []}
    task = f"Answer this question from the extracts. If they do not answer it, set found to false.\nQUESTION: {question}"
    draft = verify.confirm_answer(question, ai.ask_llm(task, chunks, ai.Answer), chunks)
    return review_answer(question, draft, chunks)
