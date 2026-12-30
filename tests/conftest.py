"""Tests use a real PostgreSQL (docker compose up -d) and a fake AI, so they cost nothing."""

import os

ADMIN_URL = os.getenv("TEST_ADMIN_URL", "postgresql://qc:local-only@127.0.0.1:5440/qc")
TEST_URL = ADMIN_URL.rsplit("/", 1)[0] + "/qc_test"   # a separate database, so your own data is never touched
os.environ.update(DATABASE_URL=TEST_URL, APP_PASSWORD="test-password-123", OPENAI_API_KEY="not-a-real-key")
os.environ.pop("VERCEL", None)

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import ai, config, db, main

WORDS = ["hardness", "marking", "coating", "tensile"]
TEXT = "Maximum hardness is 22 HRC."


def fake_embed(texts):
    """Counts a few words, so texts about the same topic are close to each other."""
    return [[float(t.lower().count(w)) for w in WORDS] + [0.01] + [0.0] * 1531 for t in texts]


def no_cost(*args):
    raise AssertionError("This should not have used the paid AI")


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = 'qc_test'").fetchone():
            conn.execute("CREATE DATABASE qc_test")
    db.create_tables()
    db.create_tables()  # starting twice must be safe


@pytest.fixture
def visitor(monkeypatch):
    """A browser that is not logged in, an empty database and a fake AI."""
    with db.connect() as conn:
        conn.execute("TRUNCATE documents, chunks, results, upload_parts, usage")
    monkeypatch.setattr(ai, "embed", fake_embed)
    monkeypatch.setattr(ai, "ask_llm", no_cost)
    monkeypatch.setattr(ai, "check_document", lambda chunks: ai.DocumentCheck(document_type="spec", is_relevant=True))
    return TestClient(main.app)


@pytest.fixture
def client(visitor):
    assert visitor.post("/api/login", json={"password": config.APP_PASSWORD}).status_code == 200
    return visitor


def send(client, data=TEXT, name="spec.txt", part_size=None):
    data = data.encode() if isinstance(data, str) else data
    size = part_size or max(len(data), 1)
    parts = [data[i:i + size] for i in range(0, len(data), size)] or [b""]
    upload_id = str(uuid.uuid4())
    for i, part in enumerate(parts):
        response = client.put(f"/api/uploads/{upload_id}/{i}", files={"file": part})
        if response.status_code != 200:
            return response
    return client.post("/api/documents", json={"upload_id": upload_id, "parts": len(parts), "name": name})
