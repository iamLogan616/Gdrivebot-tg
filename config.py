"""Configuration from environment variables only. No secrets in code."""
import os


def _get(*names, default=""):
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return default


def _get_bool(name, default=False):
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    return value in {"1", "true", "yes", "y", "on"}


def _get_int(name, default=0):
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def _get_float(name, default=0.0):
    try:
        return float(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


BOT_TOKEN = _get("BOT_TOKEN")
API_ID = _get_int("API_ID") or _get_int("TELEGRAM_API")
API_HASH = _get("API_HASH", "TELEGRAM_HASH")
OWNER_ID = _get_int("OWNER_ID")

AUTHORIZED_IDS = {OWNER_ID} if OWNER_ID else set()
for _part in _get("AUTHORIZED_IDS", "AUTHORIZED_CHATS").replace(",", " ").split():
    try:
        AUTHORIZED_IDS.add(int(_part))
    except ValueError:
        pass

# Google Drive destination: folder ID, Shared Drive ID, or "root"
GDRIVE_ID = _get("GDRIVE_ID", default="root")

# Drive auth option 1 (recommended for personal Drive, env-only deploy):
GOOGLE_CLIENT_ID = _get("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = _get("GOOGLE_CLIENT_SECRET")
GOOGLE_REFRESH_TOKEN = _get("GOOGLE_REFRESH_TOKEN")

# /drive_login method: bot gets + saves the refresh token itself.
# BASE_URL is the public Koyeb URL, e.g. https://your-app.koyeb.app
BASE_URL = _get("BASE_URL").rstrip("/")
MONGODB_URI = _get("MONGODB_URI", "DATABASE_URL")

# Drive auth option 2: base64 of token.pickle, or a token.pickle file in app dir
TOKEN_PICKLE_B64 = _get("TOKEN_PICKLE_B64")

# Drive auth option 3: service account (Shared Drive only)
SERVICE_ACCOUNT_JSON_B64 = _get("SERVICE_ACCOUNT_JSON_B64")
SERVICE_ACCOUNT_FILE = _get("SERVICE_ACCOUNT_FILE", default="service_account.json")

DOWNLOAD_DIR = _get("DOWNLOAD_DIR", default="downloads")
PORT = _get_int("PORT", 8080)
MAX_FILE_SIZE_GB = _get_float("MAX_FILE_SIZE_GB", 0)  # 0 = no limit
STOP_DUPLICATE = _get_bool("STOP_DUPLICATE", False)
MAKE_PUBLIC = _get_bool("MAKE_PUBLIC", False)


def validate():
    """Return a list of human-readable config problems (never values)."""
    problems = []
    if not BOT_TOKEN:
        problems.append("BOT_TOKEN is missing")
    if not API_ID:
        problems.append("API_ID (or TELEGRAM_API) is missing")
    if not API_HASH:
        problems.append("API_HASH (or TELEGRAM_HASH) is missing")
    if not OWNER_ID:
        problems.append("OWNER_ID is missing")
    has_client = bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)
    has_pickle = bool(TOKEN_PICKLE_B64) or os.path.exists("token.pickle")
    has_sa = bool(SERVICE_ACCOUNT_JSON_B64) or os.path.exists(SERVICE_ACCOUNT_FILE)
    # Client ID + Secret alone is enough to start: the owner then sends
    # /drive_login and the bot saves the refresh token in MongoDB.
    if not (has_client or has_pickle or has_sa):
        problems.append(
            "Google Drive login is missing: set GOOGLE_CLIENT_ID + "
            "GOOGLE_CLIENT_SECRET (then send /drive_login to the bot), "
            "or TOKEN_PICKLE_B64, or SERVICE_ACCOUNT_JSON_B64 (Shared Drive)"
        )
    return problems
