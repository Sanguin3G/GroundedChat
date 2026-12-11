"""Django settings for the GroundedChat project."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: list[str]) -> list[str]:
    value = os.getenv(name)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer") from error


def _configured_path(value: str | None, default: Path) -> Path:
    if not value:
        return default
    path = Path(value)
    return path if path.is_absolute() else BASE_DIR / path


DEBUG = _env_bool("DJANGO_DEBUG", True)
configured_secret_key = os.getenv("DJANGO_SECRET_KEY")
if configured_secret_key:
    SECRET_KEY = configured_secret_key
elif DEBUG:
    SECRET_KEY = "django-insecure-development-only-change-me"
else:
    raise ValueError("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false")

ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", ["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "groundedchat.apps.chat.apps.ChatConfig",
    "groundedchat.apps.knowledge.apps.KnowledgeConfig",
    "groundedchat.apps.evaluation.apps.EvaluationConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "groundedchat" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "data" / "db.sqlite3",
        # Background indexing writes from a second thread; wait, don't fail.
        "OPTIONS": {"timeout": 20},
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Ho_Chi_Minh"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "groundedchat" / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "data" / "media"
TRANSCRIPT_ROOT = MEDIA_ROOT / "transcripts"

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# These values are intentionally available for future features only. Startup
# does not require a Gemini key and no provider client is created here.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_DEFAULT_MODEL = os.getenv(
    "GEMINI_DEFAULT_MODEL",
    "gemini-3.5-flash-lite",
)
GEMINI_DEMO_MODEL = os.getenv("GEMINI_DEMO_MODEL", "gemini-4-hydrogen")
GEMINI_EMBEDDING_MODEL = os.getenv(
    "GEMINI_EMBEDDING_MODEL",
    "gemini-embedding-2",
)
GEMINI_EMBEDDING_DIMENSIONS = _env_int("GEMINI_EMBEDDING_DIMENSIONS", 768)
GROUNDING_EMBEDDING_MODEL = os.getenv(
    "GROUNDING_EMBEDDING_MODEL",
    GEMINI_EMBEDDING_MODEL,
)
GROUNDING_EMBEDDING_DIMENSIONS = _env_int(
    "GROUNDING_EMBEDDING_DIMENSIONS",
    GEMINI_EMBEDDING_DIMENSIONS,
)
RAG_BALANCED_CANDIDATE_K = _env_int("RAG_BALANCED_CANDIDATE_K", 12)
RAG_BALANCED_RETAINED_K = _env_int("RAG_BALANCED_RETAINED_K", 5)
RAG_BALANCED_RELEVANCE_THRESHOLD = float(
    os.getenv("RAG_BALANCED_RELEVANCE_THRESHOLD", "0.45")
)
RAG_STRICT_CANDIDATE_K = _env_int("RAG_STRICT_CANDIDATE_K", 10)
RAG_STRICT_RETAINED_K = _env_int("RAG_STRICT_RETAINED_K", 5)
RAG_STRICT_RELEVANCE_THRESHOLD = float(
    os.getenv("RAG_STRICT_RELEVANCE_THRESHOLD", "0.70")
)
RAG_CHUNK_SIZE = _env_int("RAG_CHUNK_SIZE", 1000)
RAG_CHUNK_OVERLAP = _env_int("RAG_CHUNK_OVERLAP", 150)
GOOGLE_SEARCH_GROUNDING_ENABLED = _env_bool(
    "GOOGLE_SEARCH_GROUNDING_ENABLED",
    False,
)
GROUNDEDCHAT_FAKE_PROVIDER = _env_bool("GROUNDEDCHAT_FAKE_PROVIDER", False)
# Uploads/reindexing return at once and index in a daemon thread; the Knowledge
# panel polls processing rows. Tests turn this off to stay synchronous.
KNOWLEDGE_INDEX_IN_BACKGROUND = _env_bool("KNOWLEDGE_INDEX_IN_BACKGROUND", True)
CHROMA_PERSIST_DIRECTORY = _configured_path(
    os.getenv("CHROMA_PERSIST_DIRECTORY"),
    BASE_DIR / "data" / "chroma",
)
CHAT_MAX_ATTACHMENT_MB = _env_int("CHAT_MAX_ATTACHMENT_MB", 15)
CHAT_MAX_ATTACHMENT_BYTES = CHAT_MAX_ATTACHMENT_MB * 1024 * 1024
