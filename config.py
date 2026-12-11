"""Configuration settings loaded from .env for QR Studio."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _import_dir() -> Path:
    val = os.getenv("LEGACY_IMPORT_DIR") or os.getenv("GREENGEEKS_IMPORT_DIR") or str(BASE_DIR / "legacy-html")
    return Path(val)


@dataclass(frozen=True)
class Settings:
    base_dir: Path = BASE_DIR
    db_path: Path = Path(os.getenv("QR_STUDIO_DB_PATH", str(BASE_DIR / "qr_studio.db")))
    public_tag_base_url: str = os.getenv("PUBLIC_TAG_BASE_URL", "https://tag.example.com").rstrip("/")
    studio_base_url: str = os.getenv("STUDIO_BASE_URL", "http://127.0.0.1:8010").rstrip("/")
    greengeeks_import_dir: Path = _import_dir()
    cf_account_id: str = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_kv_namespace_id: str = os.getenv("CLOUDFLARE_KV_NAMESPACE_ID", "").strip()
    cf_api_token: str = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()

    @property
    def cf_configured(self) -> bool:
        return bool(self.cf_account_id and self.cf_kv_namespace_id and self.cf_api_token)


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env", override=True)
    return Settings(
        base_dir=BASE_DIR,
        db_path=Path(os.getenv("QR_STUDIO_DB_PATH", str(BASE_DIR / "qr_studio.db"))),
        public_tag_base_url=os.getenv("PUBLIC_TAG_BASE_URL", "https://tag.example.com").rstrip("/"),
        studio_base_url=os.getenv("STUDIO_BASE_URL", "http://127.0.0.1:8010").rstrip("/"),
        greengeeks_import_dir=_import_dir(),
        cf_account_id=os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip(),
        cf_kv_namespace_id=os.getenv("CLOUDFLARE_KV_NAMESPACE_ID", "").strip(),
        cf_api_token=os.getenv("CLOUDFLARE_API_TOKEN", "").strip(),
    )
