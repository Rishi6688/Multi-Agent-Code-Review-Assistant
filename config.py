"""Central configuration. Values can be overridden with environment variables or a .env file."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

try:  # python-dotenv is optional; the app still runs without it
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:  # pragma: no cover
    pass

# ---- limits --------------------------------------------------------------
MAX_LINES = int(os.getenv("MAX_CODE_LINES", "300"))
MAX_BYTES = int(os.getenv("MAX_CODE_BYTES", "200000"))
TOOL_TIMEOUT = int(os.getenv("TOOL_TIMEOUT", "30"))          # Pylint / Bandit, seconds

# ---- sandbox -------------------------------------------------------------
SANDBOX_MODE = os.getenv("SANDBOX_MODE", "subprocess").lower()  # subprocess | docker
SANDBOX_TIMEOUT = int(os.getenv("SANDBOX_TIMEOUT", "5"))        # seconds per test case
SANDBOX_MEMORY_MB = int(os.getenv("SANDBOX_MEMORY_MB", "256"))
DOCKER_IMAGE = os.getenv("DOCKER_IMAGE", "python:3.11-slim")

# ---- LLM -----------------------------------------------------------------
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()      # auto | gemini | openai | none
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "60"))

# ---- storage -------------------------------------------------------------
DB_PATH = Path(os.getenv("REVIEW_DB_PATH", str(BASE_DIR / "data" / "reviews.db")))
