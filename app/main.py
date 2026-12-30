"""The web API. Each route is short; the work is done in the other files."""

from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from openai import OpenAIError
from pydantic import BaseModel, Field

from . import ai, auth, config, db, documents, qc, search
from .categories import CATEGORIES


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.check_settings()
    db.create_tables()
    yield


app = FastAPI(title="QC Document Assistant", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
api = APIRouter(prefix="/api", dependencies=[Depends(auth.require_login)])


@app.exception_handler(OpenAIError)
def ai_problem(_: Request, exc: OpenAIError):
    print(f"OpenAI problem: {type(exc).__name__}")
    return JSONResponse({"detail": "The AI service is busy or not available. Please try again in a minute."}, 503)


class Login(BaseModel):
    password: str = Field(max_length=200)


class NewDocument(BaseModel):
    upload_id: UUID
    parts: int = Field(ge=1, le=config.MAX_PARTS)
    name: str = Field(min_length=1, max_length=200)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


def use_quota(kind: str) -> None:
    if db.add_one(kind) > config.DAILY_LIMITS[kind]:
        raise HTTPException(429, f"The daily {kind} limit is reached. Please try again tomorrow.")


def caller(request: Request) -> str:
    """The visitor's address. Vercel sets this header itself, so it can be trusted there and only there."""
    if config.ON_VERCEL:
        return request.headers.get("x-forwarded-for", "unknown").split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def find_document(doc_id: str) -> dict:
    doc = db.get_document(doc_id)
    if not doc:
        raise HTTPException(404, "Document not found. Please upload it again.")
    return doc


# ---------- page and login ----------

@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html", headers={
        "Cache-Control": "no-cache", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"})


@app.get("/api/brand")
def brand():
    return config.brand()


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    key = f"wrong-password:{caller(request)}"
    if db.count_today(key) >= config.MAX_WRONG_PASSWORDS:
        raise HTTPException(429, "Too many wrong passwords. Please try again tomorrow.")
    if not auth.password_ok(body.password):
        db.add_one(key)
        raise HTTPException(401, "Wrong password.")
    response.set_cookie(auth.COOKIE, auth.new_session(), max_age=auth.SESSION_SECONDS,
                        httponly=True, secure=config.ON_VERCEL, samesite="strict")
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


# ---------- documents ----------

@api.put("/uploads/{upload_id}/{part}")
def upload_part(upload_id: UUID, part: int, file: UploadFile):
    data = file.file.read(config.PART_MB * 1024 * 1024 + 1)
    if not 0 <= part < config.MAX_PARTS or len(data) > config.PART_MB * 1024 * 1024:
        raise HTTPException(413, f"This file is too big. The limit is {config.MAX_FILE_MB} MB.")
    db.save_part(str(upload_id), part, data)
    return {"ok": True}


@api.post("/documents")
def add_document(body: NewDocument):
    data = db.take_upload(str(body.upload_id), body.parts)
    if data is None:
        raise HTTPException(400, "The upload was not complete. Please try again.")
    if len(data) > config.MAX_FILE_MB * 1024 * 1024:
        raise HTTPException(413, f"This file is too big. The limit is {config.MAX_FILE_MB} MB.")
    try:
        pages, total = documents.read_pages(body.name, data)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception:
        raise HTTPException(400, "This file could not be read. It may be damaged or password-protected.")
    unreadable = documents.unreadable_pages(pages, total) if body.name.lower().endswith(".pdf") else []
    if not pages or len(unreadable) == total:
        raise HTTPException(400, "No text found. This looks like a scanned document, which needs OCR first.")

    doc_id = documents.fingerprint(pages)
    if saved := db.get_document(doc_id):  # already processed, so there is nothing to pay again
        return saved | {"reused": True}

    use_quota("document")
    chunks = documents.make_chunks(pages)
    check = ai.check_document(chunks)
    if not check.is_relevant:
        raise HTTPException(422, f"This looks like: {check.document_type}. Please upload a technical specification or QC document.")
    vectors = ai.embed([c["text"] for c in chunks])
    chunks = [c | {"words": sorted(search.words(c["text"]))} for c in chunks]
    db.save_document(doc_id, body.name, unreadable, chunks, vectors)
    return find_document(doc_id) | {"reused": False}


@api.get("/documents")
def recent_documents():
    return db.list_documents()


@api.delete("/documents/{doc_id}")
def remove_document(doc_id: str):
    if not db.delete_document(doc_id):
        raise HTTPException(404, "Document not found.")
    return {"ok": True}


# ---------- answers ----------

@api.post("/documents/{doc_id}/checklist")
def checklist(doc_id: str):
    """Answer the standard QC categories. Saved categories are reused, and only missing ones are paid for."""
    find_document(doc_id)
    saved = db.get_results(doc_id, "category")
    missing = {code for code, *_ in CATEGORIES} - saved.keys()
    new = {}
    if missing:
        use_quota("checklist")
        new = {row["code"]: row for row in qc.run_checklist(doc_id, missing)}
        db.save_results(doc_id, "category", {code: row for code, row in new.items() if not row["error"]})
    return [(saved | new)[code] for code, *_ in CATEGORIES]


@api.post("/documents/{doc_id}/ask")
def ask(doc_id: str, body: Question):
    find_document(doc_id)
    key = " ".join(body.question.lower().split())
    if saved := db.get_results(doc_id, "question").get(key):
        return saved
    use_quota("question")
    answer = qc.answer_question(doc_id, body.question)
    if answer["quotes"]:  # save only confirmed answers, so "not found" can be tried again
        db.save_results(doc_id, "question", {key: answer})
    return answer


app.include_router(api)
