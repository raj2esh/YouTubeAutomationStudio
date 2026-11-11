"""Application configuration. All values come from environment variables (prefix STUDIO_) or a local .env file.
Secrets and OAuth credentials live OUTSIDE the repository, under STUDIO_CONFIG_DIR."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STUDIO_", env_file=str(ROOT / ".env"), extra="ignore")

    app_name: str = "YouTube Automation Studio"
    host: str = "127.0.0.1"
    port: int = 8000
    frontend_origins: list[str] = Field(default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000"])

    # storage (all inside the project by default; never committed)
    storage_dir: Path = ROOT / "storage"
    database_path: Path = ROOT / "data" / "database" / "studio.db"

    # secrets live outside the repository
    config_dir: Path = Path.home() / ".config" / "youtube-automation-studio"
    client_secrets_file: Path | None = None   # defaults to <config_dir>/client_secrets.json
    encryption_key: str | None = None         # defaults to key file <config_dir>/secret.key

    # OAuth
    oauth_redirect_uri: str = "http://127.0.0.1:8000/api/v1/oauth/callback"
    oauth_success_redirect: str = "http://127.0.0.1:5173/channel"

    # uploads
    upload_chunk_size: int = 8 * 1024 * 1024          # multiple of 256 KiB
    upload_concurrency: int = 1
    upload_max_attempts: int = 5
    retry_base_seconds: float = 5.0
    retry_max_seconds: float = 900.0
    progress_flush_seconds: float = 1.0               # limits SQLite writes while uploading
    worker_poll_seconds: float = 1.0
    max_import_bytes: int = 256 * 1024 ** 3
    max_request_bytes: int = 2 * 1024 ** 2            # JSON body limit (file upload route is exempt)
    enable_workers: bool = True

    # AI
    ai_provider: str = "fallback"                     # fallback | ollama | llama_cpp
    ai_endpoint: str = "http://127.0.0.1:11434"
    ai_model: str = ""
    ai_temperature: float = 0.6
    ai_max_tokens: int = 1200
    ai_timeout_seconds: float = 120.0

    default_timezone: str = "UTC"
    default_language: str = "en"
    default_privacy: str = "private"

    @property
    def inbox_dir(self) -> Path: return self.storage_dir / "inbox"
    @property
    def library_dir(self) -> Path: return self.storage_dir / "library"
    @property
    def thumbnails_dir(self) -> Path: return self.storage_dir / "thumbnails"
    @property
    def temp_dir(self) -> Path: return self.storage_dir / "temp"
    @property
    def logs_dir(self) -> Path: return self.storage_dir / "logs"
    @property
    def secrets_path(self) -> Path: return self.client_secrets_file or (self.config_dir / "client_secrets.json")
    @property
    def key_path(self) -> Path: return self.config_dir / "secret.key"

    def ensure_dirs(self) -> None:
        for d in (self.inbox_dir, self.library_dir, self.thumbnails_dir, self.temp_dir, self.logs_dir, self.database_path.parent):
            d.mkdir(parents=True, exist_ok=True)
        self.config_dir.mkdir(parents=True, exist_ok=True, mode=0o700)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
