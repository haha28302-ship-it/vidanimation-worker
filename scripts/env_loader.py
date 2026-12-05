"""Environment and path loader for vidanimation studio."""

from pathlib import Path
import os
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

OUTPUT_ROOT = Path(os.environ.get("OUTPUT_ROOT", "D:/AG/05_Output/vidanimation"))


def load_project_env() -> bool:
    """Load .env from project root without printing secrets. Returns True if .env exists."""
    if ENV_FILE.exists():
        load_dotenv(dotenv_path=ENV_FILE, override=False)
        return True
    return False


def has_gemini_key() -> bool:
    """Return True if GEMINI_API_KEY is present and non-empty."""
    load_project_env()
    val = os.environ.get("GEMINI_API_KEY", "").strip()
    return len(val) > 0
