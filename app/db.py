"""Everything that is saved: PostgreSQL with the pgvector extension."""

from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from . import config

# Change this when prompts or checks change, so that old saved results are not reused.
RESULT_VERSION = f"1:{config.CHAT_MODEL}"


def connect() -> psycopg.Connection:
    # prepare_threshold=None is needed for pooled connections, such as Neon's
    return psycopg.connect(config.DATABASE_URL, prepare_threshold=None, connect_timeout=15)


def create_tables() -> None:
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(7201)")  # two starting servers must not collide
        conn.execute((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))


# ---------- uploads ----------

def save_part(upload_id: str, part: int, data: bytes) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM upload_parts WHERE created_at < now() - interval '1 hour'")
        conn.execute(
            "INSERT INTO upload_parts (upload_id, part, data) VALUES (%s, %s, %s) "
            "ON CONFLICT (upload_id, part) DO UPDATE SET data = EXCLUDED.data", (upload_id, part, data))


def take_upload(upload_id: str, parts: int) -> bytes | None:
    """Join the parts into the file and delete them. None if a part is missing."""
    with connect() as conn:
        rows = conn.execute(
            "DELETE FROM upload_parts WHERE upload_id = %s RETURNING part, data", (upload_id,)).fetchall()
    rows.sort()
    if [part for part, _ in rows] != list(range(parts)):
        return None
    return b"".join(data for _, data in rows)


# ---------- documents ----------

COLUMNS = "id, name, chunk_count, unreadable_pages, created_at"
KEYS = ("id", "name", "chunks", "unreadable_pages", "created_at")

def get_document(doc_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute(f"SELECT {COLUMNS} FROM documents WHERE id = %s", (doc_id,)).fetchone()
    return dict(zip(KEYS, row)) if row else None


def list_documents() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            f"SELECT {COLUMNS} FROM documents ORDER BY created_at DESC LIMIT 50").fetchall()
    return [dict(zip(KEYS, row)) for row in rows]


def save_document(doc_id: str, name: str, unreadable: list[int], chunks: list[dict], vectors: list[list[float]]) -> None:
    """One transaction, so a half-saved document is never visible."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO documents (id, name, chunk_count, unreadable_pages) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT DO NOTHING", (doc_id, name, len(chunks), unreadable))
        if cur.rowcount == 0:  # a colleague saved the same document a moment ago
            return
        with cur.copy("COPY chunks (document_id, position, page, text, words, embedding) FROM STDIN") as copy:
            for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
                copy.write_row((doc_id, i, chunk["page"], chunk["text"], chunk["words"], str(vector)))


def delete_document(doc_id: str) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM documents WHERE id = %s", (doc_id,)).rowcount > 0


# ---------- search ----------

def closest_by_meaning(conn, doc_id: str, vector: list[float], limit: int) -> list[int]:
    rows = conn.execute("SELECT position FROM chunks WHERE document_id = %s ORDER BY embedding <=> %s::vector LIMIT %s",
                        (doc_id, str(vector), limit))
    return [row[0] for row in rows]


def closest_by_words(conn, doc_id: str, words: list[str], limit: int) -> list[int]:
    """Chunks that share the most words. Rare words, such as "E309", count more than common ones."""
    rows = conn.execute("""
        WITH hits AS (
            SELECT c.position, w.word FROM chunks c JOIN unnest(%s::text[]) AS w(word) ON w.word = ANY(c.words)
            WHERE c.document_id = %s
        ), weights AS (
            SELECT word, ln(1 + (SELECT chunk_count FROM documents WHERE id = %s)::float / count(*)) AS weight
            FROM hits GROUP BY word
        )
        SELECT position FROM hits JOIN weights USING (word)
        GROUP BY position ORDER BY sum(weight) DESC, position LIMIT %s""", (words, doc_id, doc_id, limit))
    return [row[0] for row in rows]


def get_chunks(conn, doc_id: str, positions: list[int]) -> list[dict]:
    rows = conn.execute("SELECT position, page, text FROM chunks WHERE document_id = %s AND position = ANY(%s)",
                        (doc_id, positions))
    found = {position: {"page": page, "text": text} for position, page, text in rows}
    return [found[p] for p in positions if p in found]


# ---------- saved results ----------

def get_results(doc_id: str, kind: str) -> dict[str, dict]:
    with connect() as conn:
        return dict(conn.execute(
            "SELECT key, result FROM results WHERE document_id = %s AND kind = %s AND version = %s",
            (doc_id, kind, RESULT_VERSION)).fetchall())


def save_results(doc_id: str, kind: str, results: dict[str, dict]) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO results (document_id, kind, key, version, result) "
            "SELECT id, %s, %s, %s, %s FROM documents WHERE id = %s ON CONFLICT DO NOTHING",  # skips deleted documents
            [(kind, key, RESULT_VERSION, Jsonb(result), doc_id) for key, result in results.items()])


# ---------- daily counters ----------

def count_today(key: str) -> int:
    with connect() as conn:
        row = conn.execute("SELECT count FROM usage WHERE day = current_date AND key = %s", (key,)).fetchone()
    return row[0] if row else 0


def add_one(key: str) -> int:
    with connect() as conn:
        return conn.execute(
            "INSERT INTO usage (key) VALUES (%s) ON CONFLICT (day, key) DO UPDATE SET count = usage.count + 1 "
            "RETURNING count", (key,)).fetchone()[0]
