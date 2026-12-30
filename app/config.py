"""All settings come from environment variables (.env on your PC, project settings on Vercel)."""

import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "")
APP_PASSWORD = os.getenv("APP_PASSWORD", "")
CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4.1-mini")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
ON_VERCEL = bool(os.getenv("VERCEL"))

CHUNK_SIZE = 1200         # characters
OVERLAP = 200             # characters repeated in the next chunk, so no sentence is lost
TOP_K = 8                 # chunks sent to the AI for each question
CHECKLIST_TOP_K = 12      # a category can have several requirements, so it reads more

MAX_FILE_MB = 25
PART_MB = 4               # Vercel refuses requests over 4.5 MB, so the browser sends files in parts
MAX_PARTS = -(-MAX_FILE_MB // PART_MB)

DAILY_LIMITS = {          # for the whole team; only work that costs money is counted
    "document": int(os.getenv("MAX_DOCUMENTS_PER_DAY", "50")),
    "checklist": int(os.getenv("MAX_CHECKLISTS_PER_DAY", "50")),
    "question": int(os.getenv("MAX_QUESTIONS_PER_DAY", "500")),
}
MAX_WRONG_PASSWORDS = 20  # per address and day


def brand() -> dict:
    """Optional company name, logo and colour. They are settings, so they never need to be in the code."""
    logo, color = os.getenv("BRAND_LOGO", ""), os.getenv("BRAND_COLOR", "")
    return {
        "name": os.getenv("BRAND_NAME", ""),
        "logo": logo if re.match(r"(https://|data:image/(png|jpeg|webp);base64,)", logo) else "",
        "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "",
    }


def check_settings() -> None:
    """Stop at the start with a clear message, instead of failing later."""
    missing = [n for n in ("OPENAI_API_KEY", "DATABASE_URL", "APP_PASSWORD") if not os.getenv(n)]
    if missing:
        raise RuntimeError("Missing settings: " + ", ".join(missing) + ". See .env.example.")
    if ON_VERCEL and len(APP_PASSWORD) < 12:
        raise RuntimeError("APP_PASSWORD must have at least 12 characters on a public site.")
