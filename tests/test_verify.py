import pytest

from app import ai, qc, verify

TEXT = "Maximum hardness is 22 HRC."
CHUNKS = [{"page": 4, "text": TEXT}]


def finding(**changes):
    base = {"quote": TEXT, "specification": "22 HRC max", "context": "hardness", "standard": ""}
    return ai.Finding(**(base | changes))


def test_real_finding_gets_the_page_where_the_words_are():
    assert verify.confirm_finding(finding(), CHUNKS)["page"] == 4


@pytest.mark.parametrize("changes", [
    {"quote": "Maximum hardness is 35 HRC.", "specification": "35 HRC max"},  # quote is not in the document
    {"specification": "35 HRC max"},                                          # value is not in the quote
    {"context": "hardness at 400 C"},                                         # number is not in the document
])
def test_invented_finding_is_removed(changes):
    assert verify.confirm_finding(finding(**changes), CHUNKS) is None


def test_invented_standard_is_blanked():
    assert verify.confirm_finding(finding(standard="NACE MR0175"), CHUNKS)["standard"] == ""


@pytest.mark.parametrize("found, quotes, answer, expected", [
    (True, [TEXT], "22 HRC", "22 HRC"),
    (True, ["maximum  hardness\nis 22 HRC."], "22 HRC", "22 HRC"),      # PDF spacing does not matter
    (True, ["Hardness is 35 HRC."], "35 HRC", verify.NOT_CONFIRMED),    # invented quote
    (True, [TEXT], "35 HRC", verify.QUOTES_ONLY),                       # real quote, wrong value: only the quote is shown
    (True, [], "22 HRC", verify.NOT_CONFIRMED),                         # no proof given
    (False, [], "Usually 22 HRC", verify.NOT_FOUND),
])
def test_answer_must_be_proven(found, quotes, answer, expected):
    result = verify.confirm_answer("Max hardness?", ai.Answer(quotes=quotes, found=found, answer=answer), CHUNKS)
    assert result["answer"] == expected and result["pages"] == ([4] if expected in (answer, verify.QUOTES_ONLY) else [])


@pytest.mark.parametrize("same, supported, expected", [
    (True, True, "22 HRC"), (False, True, verify.NOT_FOUND), (True, False, verify.QUOTES_ONLY),
])
def test_real_quote_for_the_wrong_question_is_refused(monkeypatch, same, supported, expected):
    review = ai.Review(thing_asked="hardness", thing_in_quotes="hardness", same_thing=True, asked_about="X65", quotes_about="X52", same_subject=same, answer_supported=supported)
    monkeypatch.setattr(ai, "ask_llm", lambda *a: review)
    draft = {"answer": "22 HRC", "pages": [4], "quotes": [TEXT]}
    assert qc.review_answer("Max hardness of X65?", draft, CHUNKS)["answer"] == expected


@pytest.mark.parametrize("question, missing", [
    ("Yield strength of X65?", True), ("Yield strength of X52?", False), ("What does MR0175 say?", False),
    ("Carbon limit of A106 Grade B?", True), ("Is 3LPE coating needed?", False), ("Max hardness at -46C?", False),
])
def test_question_about_a_grade_that_is_not_in_the_text(question, missing):
    chunks = [{"page": 1, "text": "API 5L X52 pipe to NACE MR 0175, three layer polyethylene coating"}]
    assert verify.codes_missing(question, chunks) is missing


LIST = """6.0 CERTIFICATION
THE CERTIFICATE SHALL STATE:
\uf0b7 THE HEAT NUMBER.
\uf0b7 MECHANICAL TEST RESULTS.
7.0 PACKING
ENDS SHALL BE CLOSED WITH PLASTIC CAPS."""


@pytest.mark.parametrize("quote, shown", [
    ("THE CERTIFICATE SHALL STATE: THE HEAT NUMBER. MECHANICAL TEST RESULTS.",) * 2,
    ("THE CERTIFICATE SHALL STATE: MECHANICAL TEST RESULTS.", "THE CERTIFICATE SHALL STATE: … MECHANICAL TEST RESULTS."),
    ("THE CERTIFICATE SHALL STATE: ENDS SHALL BE CLOSED WITH PLASTIC CAPS.", None),   # belongs to another section
    ("THE CERTIFICATE SHALL STATE: THE COLOUR.", None),                               # invented
    ("THE INVOICE SHALL STATE: THE HEAT NUMBER.", None),
])
def test_first_line_of_a_list_joined_with_one_bullet(quote, shown):
    found = verify.find_quote(quote, [{"page": 1, "text": LIST}])
    assert (found and found[1]) == shown



def test_related_thing_is_refused_by_the_review(monkeypatch):
    review = ai.Review(thing_asked="colour", thing_in_quotes="letters", same_thing=False,
                       asked_about="pipe", quotes_about="pipe", same_subject=True, answer_supported=True)
    monkeypatch.setattr(ai, "ask_llm", lambda *a: review)
    draft = {"answer": "22 HRC", "pages": [4], "quotes": [TEXT]}
    assert qc.review_answer("Colour?", draft, CHUNKS)["answer"] == verify.NOT_FOUND


@pytest.mark.parametrize("second_quote, calls, expected", [(TEXT, 3, "22 HRC"), ("still changed", 2, verify.NOT_CONFIRMED)])
def test_changed_quote_gets_one_more_try(monkeypatch, second_quote, calls, expected):
    review = ai.Review(thing_asked="", thing_in_quotes="", same_thing=True,
                       asked_about="", quotes_about="", same_subject=True, answer_supported=True)
    replies = [ai.Answer(quotes=[q], found=True, answer="22 HRC") for q in ("changed words", second_quote)] + [review]
    used = []
    monkeypatch.setattr(ai, "ask_llm", lambda *a: used.append(1) or replies[len(used) - 1])
    monkeypatch.setattr(qc.search, "find_chunks", lambda *a: [CHUNKS])
    assert qc.answer_question("doc", "Max hardness?")["answer"] == expected and len(used) == calls


@pytest.mark.parametrize("bullet", ["\uf0b7", "\x07", "\u2022", "\u200b", "\x7f", ""])
def test_bullet_written_as_another_character_is_the_same_quote(bullet):
    quote = f"THE CERTIFICATE SHALL STATE:\n{bullet} THE HEAT NUMBER.\n{bullet} MECHANICAL TEST RESULTS."
    assert verify.find_quote(quote, [{"page": 1, "text": LIST}])


def test_text_for_the_ai_is_simple_and_its_quotes_still_match():
    text = "\uf0b7 THE LETTERS \u201cG6\u201d SHALL BE ADDED \u2013 25\u00b0C\x07"
    assert ai.simple(text) == "* THE LETTERS 'G6' SHALL BE ADDED - 25\u00b0C"
    assert verify.find_quote(ai.simple(text), [{"page": 1, "text": text}])
