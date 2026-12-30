CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id          text PRIMARY KEY,              -- fingerprint of the text
    name        text NOT NULL,
    chunk_count int  NOT NULL,
    unreadable_pages int[] NOT NULL,          -- pages that are only a picture
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    document_id text NOT NULL REFERENCES documents ON DELETE CASCADE,
    position    int  NOT NULL,
    page        int  NOT NULL,
    text        text NOT NULL,
    words       text[] NOT NULL,               -- for the exact word search
    embedding   vector(1536) NOT NULL,         -- size of text-embedding-3-small
    PRIMARY KEY (document_id, position)
);

-- Finished work, so the same check or question is never paid for twice.
-- "version" changes with the AI model or prompts, so old results are not reused after an update.
CREATE TABLE IF NOT EXISTS results (
    document_id text NOT NULL REFERENCES documents ON DELETE CASCADE,
    kind        text NOT NULL,                 -- 'category' or 'question'
    key         text NOT NULL,                 -- category code, or the question
    version     text NOT NULL,
    result      jsonb NOT NULL,
    PRIMARY KEY (document_id, kind, key, version)
);

-- Parts of a file while it is being uploaded. Removed as soon as the file is read.
CREATE TABLE IF NOT EXISTS upload_parts (
    upload_id   uuid NOT NULL,
    part        int  NOT NULL,
    data        bytea NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (upload_id, part)
);

-- Daily counters for the cost limits and wrong passwords.
CREATE TABLE IF NOT EXISTS usage (
    day   date NOT NULL DEFAULT current_date,
    key   text NOT NULL,
    count int  NOT NULL DEFAULT 1,
    PRIMARY KEY (day, key)
);
