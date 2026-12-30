"""Find the best chunks by meaning AND by exact words.

Meaning alone (embeddings) misses codes such as "E309" or "DWTT" in long documents.
Words alone miss a question that is asked in other words. So both lists are combined.
"""

import re

from . import ai, db

CANDIDATES = 50   # taken from each list before they are combined

COMMON = set("""a an and any are as at be by can do does for from give how if in is it its list much must need needed
of on or other required requirement requirements shall should that the there this to what when which who will with""".split())

SHORT_FORMS = {
    "ut": "ultrasonic", "rt": "radiographic", "mpi": "magnetic particle", "mt": "magnetic particle",
    "lpt": "liquid penetrant", "pt": "liquid penetrant", "pmi": "positive material identification",
    "mtc": "material certificate", "tpi": "third party inspection", "od": "outside diameter", "wt": "wall thickness",
    "pwht": "post weld heat treatment", "igc": "intergranular corrosion", "dwtt": "drop weight tear",
    "fbe": "fusion bonded epoxy", "3lpe": "three layer polyethylene",
}


def words(text: str) -> set[str]:
    """Words for the exact search. "MR0175" also gives "mr" and "0175", because documents write it both ways."""
    found = set()
    for token in re.findall(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*", text.lower()):
        found |= {token, *re.split(r"[.\-/]", token), *re.findall(r"[a-z]+|[0-9]+", token)}
    found = {re.sub(r"(ing|ed|es|s)$", "", w) if w.isalpha() and len(w) > 4 else w for w in found}
    return {w for w in found if w not in COMMON and (len(w) > 1 or w.isdigit())}


def query_words(text: str) -> set[str]:
    found = words(text)
    return found | words(" ".join(SHORT_FORMS[w] for w in found if w in SHORT_FORMS))


def find_chunks(doc_id: str, questions: list[str], top_k: int) -> list[list[dict]]:
    """The best chunks for each question."""
    vectors = ai.embed(questions)
    results = []
    with db.connect() as conn:
        for question, vector in zip(questions, vectors, strict=True):
            lists = [db.closest_by_meaning(conn, doc_id, vector, CANDIDATES),
                     db.closest_by_words(conn, doc_id, sorted(query_words(question)), CANDIDATES)]
            scores: dict[int, float] = {}
            for positions in lists:
                for rank, position in enumerate(positions):  # "reciprocal rank fusion": high in either list wins
                    scores[position] = scores.get(position, 0) + 1 / (60 + rank)
            best = sorted(scores, key=scores.get, reverse=True)[:top_k]
            results.append(db.get_chunks(conn, doc_id, best))
    return results
