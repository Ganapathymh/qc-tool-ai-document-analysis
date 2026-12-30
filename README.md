# QC Document Assistant (RAG)

Upload a technical specification. The app answers a standard QC checklist and any extra question, and shows the exact words and page behind every answer.

QC engineers normally read long specifications page by page to find each requirement. This tool finds them, so the engineer can confirm instead of search.

## How it works

```mermaid
flowchart LR
    A[PDF, DOCX or TXT] --> F{Same text<br/>seen before?}
    F -- yes --> R[(Saved results)]
    F -- no --> G{QC document?}
    G -- no --> X[Refused]
    G -- yes --> C[Chunks + embeddings] --> D[(PostgreSQL + pgvector)]
    Q[Checklist or question] --> S[Search by meaning + exact words]
    D --> S --> L[LLM answers with exact quotes]
    L --> V[Code checks quote and numbers]
    V --> O[Answer + quote + page]
    O --> R
```

| Problem | Solution |
|---|---|
| The AI invents a value | It must copy the exact words. Plain code checks that the words and numbers are in the document, and removes the answer if not |
| A real quote answers the wrong question (X52 values for X65) | A code rule refuses grades that are not in the text, and a second AI call compares the subject |
| Long documents hide codes such as `ASTM E309` | Search by meaning and by exact words, combined with reciprocal rank fusion |
| Two people check the same document | The text is hashed. The same text reuses the saved embeddings, checklist and confirmed answers |
| Someone uploads a CV | One small AI call refuses unrelated files before the main cost |
| Scanned pages | They are listed in a warning, so "Not found" is not misunderstood |
| Strangers use the public link | Team password, signed cookie, limit on wrong passwords, daily cost limits |

## Results

Measured with made-up documents, `gpt-4.1-mini` and `text-embedding-3-small`:

| Test | Meaning only | Meaning + exact words |
|---|---|---|
| 1,000 pages (A): facts found, with the correct page | 6 of 20 | **20 of 20** |
| 1,000 pages (B): other facts, reworded questions | not measured | **20 of 20** |
| Questions that A and B do not answer: refused | 5 of 5 (A) | **10 of 10** |

A 1,000-page text PDF is ready in about 12 seconds.

## Project layout

```
app/
  main.py         web API
  auth.py         team password and session cookie
  documents.py    read files, fingerprint, chunks
  search.py       search by meaning and exact words
  ai.py           every OpenAI call
  verify.py       proof that an answer is in the document (no AI)
  qc.py           checklist and questions
  categories.py   the QC categories
  db.py, schema.sql   PostgreSQL + pgvector
  static/index.html   the page
tests/            real database, fake AI
docs/             deployment guide and a sample document
```

## Run it on your computer

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
docker compose up -d          # local database
cp .env.example .env          # then add your OpenAI key and a password
uv run uvicorn app.main:app --port 8010
```

Open http://127.0.0.1:8010 and try [docs/sample-specification.txt](docs/sample-specification.txt). Run the tests with `uv run pytest`.

To put it online, see [docs/deploy-vercel.md](docs/deploy-vercel.md).

## Limits

- **Pictures are not read.** Scanned pages need OCR first. The app shows which pages it could not read.
- **The checklist is not a full list for very long documents.** Each category reads the 12 best chunks. On the two 1,000-page tests it listed 19 and 14 of 20 known facts. A QC engineer must review the result.
- **One team, one password.** Everyone who logs in can see and delete all documents.
- **Document text is sent to OpenAI and saved in your database.** Upload only documents you are allowed to share this way.
