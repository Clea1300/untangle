"""Application configuration loaded from environment variables.

Never hard-code secrets here. Every value can be overridden via environment
variables or a local ``.env`` file (which is git-ignored).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CLIPFORGE_", extra="ignore")

    app_name: str = "Nexora ClipForge"
    environment: str = "development"  # development | production | test

    # Database: SQLite for local development, PostgreSQL in production.
    database_url: str = "sqlite:///./data/clipforge.db"
    auto_migrate: bool = True

    # Security
    secret_key: str = Field(default="", description="JWT signing key. REQUIRED in production.")
    session_hours: int = 12
    cookie_secure: bool = False
    owner_email: str = ""
    owner_password: str = ""
    owner_name: str = "Owner"
    # Public registration is intentionally unsupported in the private MVP phase.
    enable_public_registration: bool = False
    cors_origins: str = ""  # comma-separated, only needed when the frontend runs on another origin

    # Rate limits (requests per minute)
    rate_limit_login_per_min: int = 10
    rate_limit_default_per_min: int = 600
    rate_limit_api_key_per_min: int = 120

    # Storage
    storage_dir: str = "./data/storage"
    storage_quota_mb: int = 20_000
    retention_days_packages: int = 0  # 0 = keep forever
    retention_days_failed_jobs: int = 30

    # Upload / image limits
    max_upload_mb: int = 50
    max_files_per_upload: int = 50
    max_image_pixels: int = 80_000_000  # decompression-bomb guard (~ 9000 x 9000)
    max_output_pixels: int = 40_000_000  # cap for generated canvases (6000x6000 = 36M)
    duplicate_hash_distance: int = 4

    # Processing
    job_mode: str = "thread"  # thread | sync (sync is used by the test-suite)
    job_workers: int = 2
    rembg_model: str = "u2net"  # u2netp (fast, small) | u2net | isnet-general-use
    rembg_enabled: bool = True
    upscale_provider: str = "lanczos"  # lanczos | onnx
    upscale_onnx_model_path: str = ""

    # QC thresholds (heuristics)
    qc_min_side_px: int = 1000
    qc_max_padding_ratio: float = 0.35

    # Fonts used for preview graphics (first existing path wins)
    font_serif: str = ""
    font_sans: str = ""

    frontend_dist: str = "../frontend/dist"
    log_level: str = "INFO"

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
