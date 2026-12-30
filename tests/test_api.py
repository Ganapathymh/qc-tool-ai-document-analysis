import uuid

import pytest
from openai import OpenAIError

from app import ai, auth, config, db, search
from app.categories import CATEGORIES

from .conftest import TEXT, no_cost, send


def empty_llm(task, chunks, output):
    return ai.Findings(findings=[])


# ---------- login ----------

@pytest.mark.parametrize("method, path", [
    ("GET", "/api/documents"), ("POST", "/api/documents"), ("DELETE", "/api/documents/x"),
    ("PUT", f"/api/uploads/{uuid.uuid4()}/0"), ("POST", "/api/documents/x/checklist"), ("POST", "/api/documents/x/ask"),
])
def test_everything_needs_a_login(visitor, method, path):
    assert visitor.request(method, path).status_code == 401


@pytest.mark.parametrize("cookie", ["", "x", "99999999999.wrong", "99999999999.", "abc." + auth._sign("1")])
def test_false_cookie_is_refused(visitor, cookie):
    visitor.cookies.set(auth.COOKIE, cookie)
    assert visitor.get("/api/documents").status_code == 401


def test_old_session_is_refused():
    assert auth.session_ok(auth.new_session())
    assert not auth.session_ok("1." + auth._sign("1"))


def test_wrong_passwords_are_limited(visitor, monkeypatch):
    monkeypatch.setattr(config, "MAX_WRONG_PASSWORDS", 2)
    codes = [visitor.post("/api/login", json={"password": "guess"}).status_code for _ in range(3)]
    assert codes == [401, 401, 429]
    assert visitor.post("/api/login", json={"password": config.APP_PASSWORD}).status_code == 429


def test_logout(client):
    assert client.get("/api/documents").status_code == 200
    client.post("/api/logout")
    assert client.get("/api/documents").status_code == 401


def test_brand_is_public_and_refuses_unsafe_values(visitor, monkeypatch):
    monkeypatch.setenv("BRAND_NAME", "Acme")
    monkeypatch.setenv("BRAND_LOGO", "data:image/png;base64,AAAA")
    monkeypatch.setenv("BRAND_COLOR", "#e60002")
    assert visitor.get("/api/brand").json() == {"name": "Acme", "logo": "data:image/png;base64,AAAA", "color": "#e60002"}
    monkeypatch.setenv("BRAND_LOGO", "javascript:alert(1)")
    monkeypatch.setenv("BRAND_COLOR", "red;background:url(x)")
    assert visitor.get("/api/brand").json() == {"name": "Acme", "logo": "", "color": ""}


# ---------- upload ----------

def test_file_in_parts_is_joined_and_the_parts_are_deleted(client):
    text = " ".join(f"hardness {i} HRC" for i in range(300))
    doc = send(client, text, part_size=1000).json()
    with db.connect() as conn:
        saved = " ".join(r[0] for r in conn.execute("SELECT text FROM chunks WHERE document_id = %s", (doc["id"],)))
        assert conn.execute("SELECT count(*) FROM upload_parts").fetchone()[0] == 0
    assert "hardness 0 HRC" in saved and "hardness 299 HRC" in saved


def test_missing_part_is_refused(client):
    upload_id = str(uuid.uuid4())
    client.put(f"/api/uploads/{upload_id}/1", files={"file": b"end"})
    body = {"upload_id": upload_id, "parts": 2, "name": "a.txt"}
    assert client.post("/api/documents", json=body).status_code == 400


def test_bad_files_are_refused_without_cost(client, monkeypatch):
    monkeypatch.setattr(ai, "check_document", no_cost)
    monkeypatch.setattr(config, "PART_MB", 1)
    assert send(client, b"x", "a.xlsx").status_code == 400
    assert send(client, b"not a pdf", "a.pdf").status_code == 400
    assert send(client, "   ").status_code == 400
    assert send(client, b"x" * (1024 * 1024 + 1)).status_code == 413
    assert db.count_today("document") == 0


def test_unrelated_file_is_refused_before_embedding(client, monkeypatch):
    monkeypatch.setattr(ai, "embed", no_cost)
    monkeypatch.setattr(ai, "check_document", lambda c: ai.DocumentCheck(document_type="CV", is_relevant=False))
    response = send(client, "Work experience and education")
    assert response.status_code == 422 and "CV" in response.json()["detail"]
    assert client.get("/api/documents").json() == []


def test_daily_limit_stops_new_documents_but_not_saved_ones(client, monkeypatch):
    monkeypatch.setitem(config.DAILY_LIMITS, "document", 1)
    assert send(client).status_code == 200
    assert send(client, "Another hardness document").status_code == 429
    assert send(client).status_code == 200


# ---------- answers ----------

def test_search_finds_the_right_page(client):
    doc = send(client, "marking by stencil. " * 80 + "hardness 22 HRC. " * 80).json()
    best = search.find_chunks(doc["id"], ["max hardness?"], 1)[0][0]
    assert "hardness" in best["text"]


def test_exact_code_is_found_when_meaning_does_not_help(client, monkeypatch):
    monkeypatch.setattr(ai, "embed", lambda texts: [[1.0] + [0.0] * 1535 for _ in texts])  # every text looks the same
    lines = [f"The item {i} shall be tested to the project procedure. " * 25 for i in range(80)]
    lines[60] = "Tubes shall be tested to ASTM E309. " * 30
    doc = send(client, "\n".join(lines)).json()
    found = search.find_chunks(doc["id"], ["Which part of the document uses E309?"], 3)[0]
    assert any("E309" in chunk["text"] for chunk in found)


def test_busy_ai_gives_a_clear_message(client, monkeypatch):
    def busy(*args):
        raise OpenAIError("too many requests")

    monkeypatch.setattr(ai, "embed", busy)
    response = send(client)
    assert response.status_code == 503 and "try again" in response.json()["detail"]
    assert client.get("/api/documents").json() == []


def test_checklist_covers_every_category(client, monkeypatch):
    def fake_llm(task, chunks, output):
        if "about HARDNESS" not in task:
            return ai.Findings(findings=[])
        real = ai.Finding(quote=TEXT, specification="22 HRC max", context="hardness", standard="")
        return ai.Findings(findings=[real, real.model_copy(update={"specification": "35 HRC"})])

    monkeypatch.setattr(ai, "ask_llm", fake_llm)
    rows = client.post(f"/api/documents/{send(client).json()['id']}/checklist").json()
    assert [r["code"] for r in rows] == [c[0] for c in CATEGORIES]
    hardness = next(r for r in rows if r["code"] == "9.3")
    assert len(hardness["findings"]) == 1 and hardness["removed"] == 1


def test_only_the_failed_category_is_paid_for_again(client, monkeypatch):
    def broken(task, chunks, output):
        if "about MARKING" in task:
            raise RuntimeError("AI is down")
        return ai.Findings(findings=[])

    url = f"/api/documents/{send(client).json()['id']}/checklist"
    monkeypatch.setattr(ai, "ask_llm", broken)
    assert [r["code"] for r in client.post(url).json() if r["error"]] == ["17"]

    asked = []
    monkeypatch.setattr(ai, "ask_llm", lambda task, *a: asked.append(task) or ai.Findings(findings=[]))
    assert not any(r["error"] for r in client.post(url).json())
    assert len(asked) == 1 and "MARKING" in asked[0]


def test_second_employee_pays_nothing_even_after_a_restart(client, monkeypatch):
    """Nothing is kept in memory, so results come from the database."""
    monkeypatch.setattr(ai, "ask_llm", empty_llm)
    first = send(client).json()
    rows = client.post(f"/api/documents/{first['id']}/checklist").json()

    for paid in ("embed", "check_document", "ask_llm"):
        monkeypatch.setattr(ai, paid, no_cost)
    second = send(client, name="other-name.txt").json()
    assert second["id"] == first["id"] and second["reused"] and not first["reused"]
    assert client.post(f"/api/documents/{second['id']}/checklist").json() == rows


def test_new_ai_version_does_not_reuse_old_results(client, monkeypatch):
    monkeypatch.setattr(ai, "ask_llm", empty_llm)
    doc_id = send(client).json()["id"]
    client.post(f"/api/documents/{doc_id}/checklist")
    assert len(db.get_results(doc_id, "category")) == len(CATEGORIES)
    monkeypatch.setattr(db, "RESULT_VERSION", "2:new-model")
    assert db.get_results(doc_id, "category") == {}


def test_same_question_is_paid_for_once(client, monkeypatch):
    def fake_llm(task, chunks, output):
        if output is ai.Review:
            return ai.Review(thing_asked="hardness", thing_in_quotes="hardness", same_thing=True, asked_about="", quotes_about="", same_subject=True, answer_supported=True)
        return ai.Answer(quotes=[TEXT], found=True, answer="22 HRC")

    monkeypatch.setattr(ai, "ask_llm", fake_llm)
    url = f"/api/documents/{send(client).json()['id']}/ask"
    first = client.post(url, json={"question": "Max hardness?"}).json()
    assert first == {"answer": "22 HRC", "pages": [1], "quotes": [TEXT]}
    monkeypatch.setattr(ai, "ask_llm", no_cost)
    assert client.post(url, json={"question": "  max   HARDNESS? "}).json() == first


def test_delete_removes_everything(client, monkeypatch):
    monkeypatch.setattr(ai, "ask_llm", empty_llm)
    url = f"/api/documents/{send(client).json()['id']}"
    client.post(url + "/checklist")
    assert client.delete(url).status_code == 200
    with db.connect() as conn:
        assert conn.execute("SELECT (SELECT count(*) FROM chunks) + (SELECT count(*) FROM results)").fetchone()[0] == 0
    assert client.post(url + "/checklist").status_code == 404
