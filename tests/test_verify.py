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
    (True, [TEXT], "35 HRC", verify.NOT_CONFIRMED),                     # real quote, wrong value
    (True, [], "22 HRC", verify.NOT_CONFIRMED),                         # no proof given
    (False, [], "Usually 22 HRC", verify.NOT_FOUND),
])
def test_answer_must_be_proven(found, quotes, answer, expected):
    result = verify.confirm_answer("Max hardness?", ai.Answer(quotes=quotes, found=found, answer=answer), CHUNKS)
    assert result["answer"] == expected and result["pages"] == ([4] if expected == answer else [])


@pytest.mark.parametrize("same, supported, expected", [
    (True, True, "22 HRC"), (False, True, verify.NOT_FOUND), (True, False, verify.NOT_CONFIRMED),
])
def test_real_quote_for_the_wrong_question_is_refused(monkeypatch, same, supported, expected):
    review = ai.Review(asked_about="X65", quotes_about="X52", same_subject=same, answer_supported=supported)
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
