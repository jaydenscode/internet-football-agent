"""Settings, loaded from environment variables (or the .env file when running locally)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
ASSETS_DIR = ROOT / "assets"
for d in (DATA_DIR, OUTPUT_DIR):
    d.mkdir(exist_ok=True)


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None or v.strip() == "" else v.strip().lower() in ("1", "true", "yes", "on")


def _str(name: str, default: str) -> str:
    v = os.getenv(name)
    return default if v is None or v.strip() == "" else v.strip()


# --- Mode ---------------------------------------------------------------
# DRY_RUN=true  -> builds the post + graphic and saves it to output/, does NOT post.
# DRY_RUN=false -> posts to the Facebook Page for real.
DRY_RUN = _bool("DRY_RUN", True)

# --- Claude -------------------------------------------------------------
MODEL = _str("CLAUDE_MODEL", "claude-opus-5-5")
EFFORT = _str("CLAUDE_EFFORT", "medium")
MAX_WEB_SEARCHES = int(_str("MAX_WEB_SEARCHES", "5"))

# --- Facebook -------------------------------------------------------------
FB_PAGE_ID = _str("FB_PAGE_ID", "")
FB_PAGE_TOKEN = _str("FB_PAGE_ACCESS_TOKEN", "")
FB_API_VERSION = _str("FB_API_VERSION", "v27.0")

# --- Branding (shown on every graphic) -----------------------------------
PAGE_NAME = _str("PAGE_NAME", "Internet Football")
PAGE_HANDLE = _str("PAGE_HANDLE", "@internetfootball_")
BRAND_PRIMARY = _str("BRAND_PRIMARY", "#E63946")     # accent (red)
BRAND_SECONDARY = _str("BRAND_SECONDARY", "#2563EB")  # second color (blue)
BRAND_BG = _str("BRAND_BG", "#0B0F19")               # background (near black)

# --- Schedule -------------------------------------------------------------
MIN_POSTS_PER_DAY = int(_str("MIN_POSTS_PER_DAY", "3"))
MAX_POSTS_PER_DAY = int(_str("MAX_POSTS_PER_DAY", "5"))
MIN_MINUTES_BETWEEN_POSTS = int(_str("MIN_MINUTES_BETWEEN_POSTS", "75"))
TIMEZONE = _str("TIMEZONE", "America/Chicago")


def tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo(TIMEZONE)
