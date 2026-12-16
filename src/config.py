"""Settings, read from the environment / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / os.getenv("DATA_DIR", "data")
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "olist.duckdb"))
if not DB_PATH.exists() and "DB_PATH" not in os.environ:
    DB_PATH = ROOT / "demo" / "olist_demo.duckdb"  # slim copy (no geolocation) for Streamlit Cloud / quick start
CACHE_DIR = ROOT / ".cache"

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
GEMINI_FALLBACK_MODELS = [m for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite").split(",") if m]

MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", 6))
TOKEN_BUDGET = int(os.getenv("AGENT_TOKEN_BUDGET", 40_000))
ROW_LIMIT = int(os.getenv("SQL_ROW_LIMIT", 200))
QUERY_TIMEOUT_S = int(os.getenv("SQL_TIMEOUT_S", 20))
