"""Application configuration. All values come from environment variables (see .env.example)."""
from __future__ import annotations

from datetime import date, time
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "Zenith"
    environment: str = "development"  # development | test | production
    debug: bool = False
    secret_key: str = "dev-insecure-change-me"
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"
    cors_origins: list[str] = ["http://localhost:5173"]

    # Database. PostgreSQL in production; SQLite is accepted for local development and tests.
    database_url: str = f"sqlite:///{BASE_DIR / 'zenith_dev.db'}"

    # Sessions / auth
    session_cookie_name: str = "zenith_session"
    session_ttl_days: int = 30
    cookie_secure: bool = False
    email_verify_ttl_hours: int = 48
    password_reset_ttl_minutes: int = 30
    require_email_verification: bool = True

    # Rate limiting (requests per window per IP for auth endpoints)
    auth_rate_limit: int = 20
    auth_rate_window_seconds: int = 300
    api_rate_limit: int = 600
    api_rate_window_seconds: int = 60

    # Email delivery. email_provider = auto | resend | smtp | console
    #   auto    -> Resend if RESEND_API_KEY is set, else SMTP if SMTP_HOST is set, else console (development only).
    #   console -> prints messages to the API log; never used in production (emails are reported as not sent).
    email_provider: str = "auto"
    email_from: str = ""  # e.g. "Zenith <no-reply@mail.example.com>"; must be on a domain verified with the provider
    email_reply_to: str = ""
    resend_api_key: str = ""
    resend_webhook_secret: str = ""  # whsec_... from the Resend webhook settings, for delivered/bounced events
    smtp_host: str = ""
    smtp_port: int = 587  # 587 = STARTTLS, 465 = implicit TLS
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""  # legacy alias for email_from
    email_timeout_seconds: float = 10.0
    email_max_attempts: int = 3  # attempts for temporary provider failures (5xx, 429, timeouts)
    email_verify_ttl_minutes: int = 60
    verification_resend_cooldown_seconds: int = 60
    verification_resend_hourly_limit: int = 5
    admin_emails: list[str] = []  # accounts allowed to open the email diagnostics in production
    support_email: str = ""  # shown in the footer only when configured

    # Redis / Celery. Empty redis_url -> tasks run eagerly in-process (development).
    redis_url: str = ""

    # Object storage. storage_backend = local | s3
    storage_backend: str = "local"
    local_storage_dir: str = str(BASE_DIR / "storage")
    s3_endpoint_url: str = ""
    # Endpoint browsers use for presigned download links (e.g. https://files.example.com when
    # MinIO sits behind the reverse proxy). Defaults to s3_endpoint_url.
    s3_public_endpoint_url: str = ""
    s3_bucket: str = "zenith-resources"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "us-east-1"
    signed_url_ttl_seconds: int = 300

    # Quotas (bytes)
    default_storage_quota_bytes: int = 5 * 1024**3  # 5 GB total per user
    max_upload_file_bytes: int = 500 * 1024**2  # per-file limit, configurable separately
    upload_chunk_bytes: int = 8 * 1024**2

    # Vector store. Empty qdrant_url -> embedded local Qdrant at qdrant_path.
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_path: str = str(BASE_DIR / "qdrant_data")
    qdrant_collection: str = "zenith_chunks"

    # OCR
    ocr_page_timeout_seconds: int = 180
    # Send handwritten/scanned pages to the AI provider for transcription when one is configured (needs the user's
    # "allow AI to read my resources" preference). Classic OCR (RapidOCR/PaddleOCR) is used otherwise.
    ocr_use_ai_vision: bool = True

    # Embeddings
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # LLM
    # auto = the first provider that has a key, in the order anthropic, openai, gemini. VARC practice never needs one.
    llm_provider: str = "auto"  # auto | anthropic | openai | gemini | none
    openai_api_key: str = ""
    openai_model: str = ""  # required with openai_api_key; must support JSON-schema output
    openai_base_url: str = "https://api.openai.com/v1"
    gemini_api_key: str = ""
    gemini_model: str = ""  # required with gemini_api_key
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    anthropic_api_key: str = ""
    # Local development: use the credentials saved by `ant auth login` instead of an API key.
    llm_use_cli_profile: bool = False
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"
    llm_send_user_content: bool = True  # privacy switch; users can also opt out individually

    # Exam configuration. Update when the official CAT 2027 notification is published.
    cat_exam_year: int = 2027
    # All day boundaries (today, streaks, daily plans, revision due dates) use this timezone.
    app_timezone: str = "Asia/Kolkata"
    cat_exam_date: date | None = Field(default=date(2027, 11, 28))
    cat_exam_time: time = time(8, 30)  # start of the first slot, in app_timezone; the dashboard countdown ends here
    cat_exam_date_is_official: bool = False

    # ML
    model_artifact_dir: str = str(BASE_DIR.parent / "ml" / "artifacts")

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production and s.secret_key == "dev-insecure-change-me":
        raise RuntimeError("SECRET_KEY must be set in production")
    return s


settings = get_settings()
