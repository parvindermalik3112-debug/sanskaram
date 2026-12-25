"""Django settings for Sanskaram University Portal (SQLite + Pillow + JWT)."""

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

ENV = os.getenv("NODE_ENV", os.getenv("DJANGO_ENV", "development")).lower()
IS_PROD = ENV == "production"
DEBUG = not IS_PROD

# Keep JWT secret compatible with existing Node .dev_jwt_secret so active sessions carry over
_env_secret = os.getenv("JWT_SECRET", "")
if not _env_secret or _env_secret.startswith("change-this-"):
    if IS_PROD:
        raise RuntimeError("FATAL: JWT_SECRET must be set to a strong random value in production.")
    _secret_file = BASE_DIR / "data" / ".dev_jwt_secret"
    _secret_file.parent.mkdir(parents=True, exist_ok=True)
    if _secret_file.exists():
        JWT_SECRET = _secret_file.read_text(encoding="utf-8").strip()
    else:
        JWT_SECRET = secrets.token_hex(48)
        _secret_file.write_text(JWT_SECRET, encoding="utf-8")
        os.chmod(_secret_file, 0o600)
else:
    JWT_SECRET = _env_secret

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY") or JWT_SECRET
JWT_EXPIRES_HOURS = int(os.getenv("JWT_EXPIRES_HOURS", "8"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true" or (
    IS_PROD and os.getenv("COOKIE_SECURE", "").lower() != "false"
)
COOKIE_NAME = "su_admin_token"

PORT = int(os.getenv("PORT", "3000"))
HOST = os.getenv("HOST", "127.0.0.1")
ALLOWED_ORIGIN = os.getenv("ALLOWED_ORIGIN", "").strip()

_allowed_hosts_env = os.getenv("ALLOWED_HOSTS", "").strip()
if _allowed_hosts_env:
    ALLOWED_HOSTS = [h.strip() for h in _allowed_hosts_env.split(",") if h.strip()]
else:
    ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver", "0.0.0.0"]

# Configurable upload limits
MAX_PDF_SIZE_MB = max(1, int(os.getenv("MAX_PDF_SIZE_MB", "50")))
MAX_PDF_BYTES = MAX_PDF_SIZE_MB * 1024 * 1024
MAX_IMAGE_SIZE_MB = max(1, int(os.getenv("MAX_IMAGE_SIZE_MB", "10")))
MAX_IMAGE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024
MAX_FILES_PER_UPLOAD = max(1, min(50, int(os.getenv("MAX_FILES_PER_UPLOAD", "10"))))

# Allow large multipart uploads up to configured PDF limit (+ overhead)
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_PDF_BYTES + (5 * 1024 * 1024)
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# Storage paths
_db_path_env = os.getenv("DATABASE_PATH", "./data/university.db")
DATABASE_PATH = (BASE_DIR / _db_path_env).resolve() if not os.path.isabs(_db_path_env) else Path(_db_path_env)

_upload_dir_env = os.getenv("UPLOAD_DIR", "./storage/uploads")
UPLOAD_DIR = (BASE_DIR / _upload_dir_env).resolve() if not os.path.isabs(_upload_dir_env) else Path(_upload_dir_env)

# Ensure directories exist
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
for _sub in ("pdfs", "assignments", "people", "site", "general", "tmp"):
    (UPLOAD_DIR / _sub).mkdir(parents=True, exist_ok=True)

# Pillow optimization defaults (keeps images crisp while preventing huge multi-MB unoptimized uploads)
IMAGE_MAX_DIMENSIONS = {
    "people": (1000, 1000),
    "site": (2000, 2000),
    "general": (1800, 1800),
}
IMAGE_QUALITY = int(os.getenv("IMAGE_QUALITY", "88"))

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "portal.apps.PortalConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "su_portal.middleware.SecurityHeadersAndCorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "su_portal.middleware.ApiExceptionMiddleware",
]

ROOT_URLCONF = "su_portal.urls"
TEMPLATES = []
WSGI_APPLICATION = "su_portal.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(DATABASE_PATH),
        "OPTIONS": {
            "timeout": 10,
        },
    }
}

# Disable Django's trailing slash redirect so /api/people and /api/people/ both work seamlessly
APPEND_SLASH = False

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = False

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
