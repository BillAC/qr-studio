"""SQLAlchemy models, slug generator, and publish-hash helpers for QR Studio."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base

# Crockford Base32 lowercase (no ambiguous 0/o/1/i/l)
SLUG_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_slug(length: int = 8) -> str:
    return "".join(secrets.choice(SLUG_ALPHABET) for _ in range(length))


def default_display_name(full_name: str) -> str:
    parts = [p for p in full_name.strip().split() if p]
    if len(parts) >= 2:
        return f"{parts[0]} {parts[-1][0].upper()}."
    return parts[0] if parts else "Item Owner"


class LostTag(Base):
    __tablename__ = "lost_tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    legacy_filename: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    tag_type: Mapped[str] = mapped_column(String(24), default="bag", nullable=False)
    label: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)  # active | lost | paused
    privacy_mode: Mapped[str] = mapped_column(String(16), default="direct", nullable=False)  # direct | relay_only
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    owner_display_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    phone: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    email: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reward_text: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    notify_on_scan: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    scan_events: Mapped[list["ScanEvent"]] = relationship(
        back_populates="tag", cascade="all, delete-orphan", order_by="ScanEvent.event_ts.desc()"
    )

    def edge_payload(self) -> dict:
        return {
            "slug": self.slug,
            "tag_type": self.tag_type,
            "label": self.label,
            "status": self.status,
            "privacy_mode": self.privacy_mode,
            "owner_name": self.owner_name,
            "owner_display_name": self.owner_display_name or default_display_name(self.owner_name),
            "phone": self.phone,
            "email": self.email,
            "note": self.note,
            "reward_text": self.reward_text,
            "notify_on_scan": bool(self.notify_on_scan),
            "legacy_filename": self.legacy_filename,
        }

    def compute_publish_hash(self) -> str:
        raw = json.dumps(self.edge_payload(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    @property
    def is_published(self) -> bool:
        return self.published_at is not None

    @property
    def has_unpublished_changes(self) -> bool:
        if not self.published_hash:
            return True
        return self.published_hash != self.compute_publish_hash()


class StaticQR(Base):
    __tablename__ = "static_qrs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # wifi | url | vcard | text
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    meta_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    error_correction: Mapped[str] = mapped_column(String(4), default="H", nullable=False)
    fg_color: Mapped[str] = mapped_column(String(16), default="#000000", nullable=False)
    bg_color: Mapped[str] = mapped_column(String(16), default="#ffffff", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ScanEvent(Base):
    __tablename__ = "scan_events"
    __table_args__ = (UniqueConstraint("tag_id", "event_ts", "event_type", name="uq_tag_event_ts_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tag_id: Mapped[int] = mapped_column(Integer, ForeignKey("lost_tags.id", ondelete="CASCADE"), index=True)
    event_ts: Mapped[str] = mapped_column(String(48), nullable=False)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)  # scan | message
    country: Mapped[str | None] = mapped_column(String(16), nullable=True)
    region: Mapped[str | None] = mapped_column(String(80), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ua_summary: Mapped[str | None] = mapped_column(String(80), nullable=True)
    finder_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    finder_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy: Mapped[int | None] = mapped_column(Integer, nullable=True)

    tag: Mapped["LostTag"] = relationship(back_populates="scan_events")
