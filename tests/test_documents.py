from app import ai, config, documents, search


def test_chunks_keep_page_number_and_lose_no_words():
    words = [f"word{i}" for i in range(1000)]
    chunks = documents.make_chunks([(7, " ".join(words))])
    assert len(chunks) > 1
    assert all(c["page"] == 7 and len(c["text"]) <= config.CHUNK_SIZE for c in chunks)
    assert set(words) <= set(" ".join(c["text"] for c in chunks).split())


def test_characters_that_a_database_refuses_are_removed():
    assert documents.clean("22\x00 HRC\ud800 ") == "22 HRC"


def test_fingerprint_follows_the_text():
    assert documents.fingerprint([(1, "22 HRC")]) == documents.fingerprint([(1, "22 HRC")])
    assert documents.fingerprint([(1, "22 HRC")]) != documents.fingerprint([(1, "23 HRC")])


def test_document_check_reads_only_a_few_samples(monkeypatch):
    seen = []

    def fake_llm(task, chunks, output):
        seen.append(len(chunks))
        return ai.DocumentCheck(document_type="spec", is_relevant=True)

    monkeypatch.setattr(ai, "ask_llm", fake_llm)
    ai.check_document([{"page": 1, "text": "only one"}])
    ai.check_document([{"page": i, "text": "x"} for i in range(3000)])
    assert seen[0] == 1 and seen[1] <= 8


def test_picture_pages_are_reported():
    header = "General Specification\nPage: {} of 11\nConfidential document of the client company"
    pages = [(n, header.format(n)) for n in range(1, 11)]           # page 11 has no text at all
    pages[2] = (3, header.format(3) + "\nHardness shall not exceed 250 HV10 for all pipe and fittings.")
    assert documents.unreadable_pages(pages, 11) == [1, 2, 4, 5, 6, 7, 8, 9, 10, 11]


def test_words_match_different_ways_of_writing():
    assert "0175" in search.words("NACE MR0175/ISO15156") and "0175" in search.words("NACE MR 0175 / ISO 15156")
    assert "magnetic" in search.query_words("Which MPI standard?")
