"""Settings read from the environment (.env file). See .env.example."""
import os
import secrets
import warnings
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

APP_DIR = Path(__file__).resolve().parent
BASE_DIR = APP_DIR.parent

try:  # .env is optional; real environment variables win
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:  # pragma: no cover
    pass

SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY or SECRET_KEY.startswith("change-me"):
    SECRET_KEY = secrets.token_hex(32)
    warnings.warn("SECRET_KEY is not set: run `python manage.py setup`. Sign-ins reset on every restart.")

DB_PATH = Path(os.environ.get("DB_PATH", BASE_DIR / "data" / "sadaqah.db"))
HTTPS_ONLY = os.environ.get("HTTPS_ONLY", "0") == "1"
TRUST_PROXY = os.environ.get("TRUST_PROXY", "0") == "1"  # behind PythonAnywhere / Render proxy
SESSION_HOURS = int(os.environ.get("SESSION_HOURS", "12"))
TZ = ZoneInfo(os.environ.get("TIMEZONE", "Asia/Colombo"))
MAX_STAFF = 9  # requirement: fewer than 10 administrators

# Demo mode for free hosting (Render etc.): sample data is rebuilt at every start,
# because the free disk is wiped whenever the site sleeps or restarts.
DEMO_MODE = os.environ.get("DEMO_MODE", "0") == "1"
DEMO_LOGIN_NAME = os.environ.get("DEMO_LOGIN_NAME", "Committee Demo")
DEMO_LOGIN_EMAIL = os.environ.get("DEMO_LOGIN_EMAIL", "committee@demo.lk").strip().lower()
DEMO_LOGIN_PASSWORD = os.environ.get("DEMO_LOGIN_PASSWORD", "")
if DEMO_MODE and len(DEMO_LOGIN_PASSWORD) < 8:
    raise RuntimeError("DEMO_MODE=1 needs DEMO_LOGIN_PASSWORD (at least 8 characters) in the environment.")

WHATSAPP_MODE = os.environ.get("WHATSAPP_MODE", "off")  # off | cloud
WA_PHONE_NUMBER_ID = os.environ.get("WA_PHONE_NUMBER_ID", "")
WA_ACCESS_TOKEN = os.environ.get("WA_ACCESS_TOKEN", "")
WA_TEMPLATE_NAME = os.environ.get("WA_TEMPLATE_NAME", "sadaqah_reminder")
WA_TEMPLATE_LANG = os.environ.get("WA_TEMPLATE_LANG", "en")

EMAIL_MODE = os.environ.get("EMAIL_MODE", "off")  # off | smtp
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "")


def now() -> datetime:
    return datetime.now(TZ)


def today() -> date:
    return now().date()
