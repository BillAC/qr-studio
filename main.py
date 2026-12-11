"""QR Studio — Local FastAPI + SQLite web app for Dynamic Lost-Item Tags & Static QR Codes.

Runs natively behind your local reverse proxy (e.g. Caddy at https://qr.home.example.com/).
Publishes public lost-item tag records to Cloudflare Workers KV (https://tag.example.com/<slug>).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from cf_kv_client import CloudflareKVClient, CloudflareKVError
from config import Settings, load_settings
from database import Base, make_engine, make_session_factory
from import_greengeeks import import_greengeeks_directory
from models import LostTag, ScanEvent, StaticQR, default_display_name, generate_slug, utcnow
from pdf_generator import render_keyfob_sheet_pdf, render_luggage_sheet_pdf, render_wifi_card_pdf
from qr_renderer import build_vcard_payload, build_wifi_uri, render_qr_png, render_qr_svg

SLUG_RE = re.compile(r"^[a-z0-9]{4,24}$")


class TagCreate(BaseModel):
    tag_type: Literal["bag", "luggage", "keyfob", "pet", "device", "other"] = "bag"
    label: str = Field(default="", max_length=120)
    status: Literal["active", "lost", "paused"] = "active"
    privacy_mode: Literal["direct", "relay_only"] = "direct"
    owner_name: str = Field(min_length=1, max_length=120)
    owner_display_name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=64)
    email: str = Field(default="", max_length=160)
    note: str = Field(default="", max_length=1000)
    reward_text: str = Field(default="", max_length=120)
    notify_on_scan: bool = True
    legacy_filename: str | None = Field(default=None, max_length=120)
    slug: str | None = Field(default=None, max_length=24)


class TagUpdate(BaseModel):
    tag_type: Literal["bag", "luggage", "keyfob", "pet", "device", "other"] | None = None
    label: str | None = Field(default=None, max_length=120)
    status: Literal["active", "lost", "paused"] | None = None
    privacy_mode: Literal["direct", "relay_only"] | None = None
    owner_name: str | None = Field(default=None, min_length=1, max_length=120)
    owner_display_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=160)
    note: str | None = Field(default=None, max_length=1000)
    reward_text: str | None = Field(default=None, max_length=120)
    notify_on_scan: bool | None = None
    legacy_filename: str | None = Field(default=None, max_length=120)


class BatchPdfRequest(BaseModel):
    tag_ids: list[int] = Field(min_length=1)
    layout: Literal["luggage", "keyfob"] = "luggage"
    copies_each: int = Field(default=1, ge=1, le=20)


class StaticQRCreate(BaseModel):
    kind: Literal["wifi", "url", "vcard", "text"]
    title: str = Field(min_length=1, max_length=120)
    error_correction: Literal["L", "M", "Q", "H"] = "H"
    fg_color: str = Field(default="#000000", max_length=16)
    bg_color: str = Field(default="#ffffff", max_length=16)
    notes: str = Field(default="", max_length=500)
    # Kind-specific fields
    url: str | None = None
    text: str | None = None
    ssid: str | None = None
    password: str | None = ""
    security: Literal["WPA", "enterprise", "nopass"] = "WPA"
    username: str | None = ""
    hidden: bool = False
    first_name: str | None = None
    last_name: str | None = ""
    phone: str | None = ""
    email: str | None = ""
    org: str | None = ""


def _build_static_payload(data: StaticQRCreate) -> tuple[str, dict]:
    if data.kind == "wifi":
        if not data.ssid or not data.ssid.strip():
            raise HTTPException(status_code=400, detail="Wi-Fi SSID is required.")
        try:
            payload = build_wifi_uri(
                ssid=data.ssid.strip(),
                password=data.password or "",
                security=data.security,
                username=(data.username or "").strip(),
                hidden=data.hidden,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        meta = {
            "ssid": data.ssid.strip(),
            "security": data.security,
            "username": (data.username or "").strip(),
            "hidden": data.hidden,
            "password": data.password or "",
        }
        return payload, meta

    if data.kind == "url":
        if not data.url or not data.url.strip():
            raise HTTPException(status_code=400, detail="URL is required.")
        return data.url.strip(), {"url": data.url.strip()}

    if data.kind == "vcard":
        if not data.first_name or not data.first_name.strip():
            raise HTTPException(status_code=400, detail="First name is required for vCard.")
        payload = build_vcard_payload(
            first_name=data.first_name.strip(),
            last_name=(data.last_name or "").strip(),
            phone=(data.phone or "").strip(),
            email=(data.email or "").strip(),
            org=(data.org or "").strip(),
            url=(data.url or "").strip(),
        )
        meta = {
            "first_name": data.first_name.strip(),
            "last_name": (data.last_name or "").strip(),
            "phone": (data.phone or "").strip(),
            "email": (data.email or "").strip(),
            "org": (data.org or "").strip(),
        }
        return payload, meta

    if not data.text or not data.text.strip():
        raise HTTPException(status_code=400, detail="Text content is required.")
    return data.text.strip(), {"text": data.text.strip()}


def create_app(settings: Settings | None = None, kv_client: CloudflareKVClient | None = None) -> FastAPI:
    cfg = settings or load_settings()
    engine = make_engine(cfg.db_path)
    Base.metadata.create_all(bind=engine)
    SessionLocal = make_session_factory(engine)
    cf = kv_client or CloudflareKVClient(cfg)

    app = FastAPI(title="QR Studio — Homelab QR & Lost-Tag Hub", version="1.0.0")
    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    def get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    def serialize_tag(tag: LostTag) -> dict:
        scans = tag.scan_events or []
        return {
            "id": tag.id,
            "slug": tag.slug,
            "url": f"{cfg.public_tag_base_url}/{tag.slug}",
            "legacy_filename": tag.legacy_filename,
            "legacy_url": f"{cfg.public_tag_base_url}/legacy/{tag.legacy_filename}" if tag.legacy_filename else None,
            "tag_type": tag.tag_type,
            "label": tag.label,
            "status": tag.status,
            "privacy_mode": tag.privacy_mode,
            "owner_name": tag.owner_name,
            "owner_display_name": tag.owner_display_name or default_display_name(tag.owner_name),
            "phone": tag.phone,
            "email": tag.email,
            "note": tag.note,
            "reward_text": tag.reward_text,
            "notify_on_scan": tag.notify_on_scan,
            "is_published": tag.is_published,
            "has_unpublished_changes": tag.has_unpublished_changes,
            "published_at": tag.published_at.isoformat() if tag.published_at else None,
            "created_at": tag.created_at.isoformat() if tag.created_at else None,
            "updated_at": tag.updated_at.isoformat() if tag.updated_at else None,
            "scan_count": sum(1 for e in scans if e.event_type == "scan"),
            "message_count": sum(1 for e in scans if e.event_type == "message"),
        }

    def serialize_static_qr(item: StaticQR) -> dict:
        try:
            meta = json.loads(item.meta_json or "{}")
        except ValueError:
            meta = {}
        return {
            "id": item.id,
            "kind": item.kind,
            "title": item.title,
            "payload": item.payload,
            "meta": meta,
            "error_correction": item.error_correction,
            "fg_color": item.fg_color,
            "bg_color": item.bg_color,
            "notes": item.notes,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }

    def _allocate_slug(db: Session, requested: str | None = None) -> str:
        if requested:
            clean = requested.strip().lower()
            if not SLUG_RE.match(clean):
                raise HTTPException(status_code=400, detail="Slug must be 4–24 lowercase alphanumeric characters.")
            if db.query(LostTag).filter(LostTag.slug == clean).first():
                raise HTTPException(status_code=409, detail=f"Slug '{clean}' already exists.")
            return clean
        for _ in range(20):
            candidate = generate_slug(8)
            if not db.query(LostTag).filter(LostTag.slug == candidate).first():
                return candidate
        raise HTTPException(status_code=500, detail="Unable to generate a unique slug.")

    def _sync_tag_scans(db: Session, tag: LostTag) -> int:
        events = cf.pull_scan_events(tag.slug)
        added = 0
        for ev in events:
            ts = str(ev.get("ts") or "")
            etype = str(ev.get("type") or "scan")
            if not ts:
                continue
            exists = (
                db.query(ScanEvent)
                .filter(ScanEvent.tag_id == tag.id, ScanEvent.event_ts == ts, ScanEvent.event_type == etype)
                .first()
            )
            if exists:
                continue
            db.add(
                ScanEvent(
                    tag_id=tag.id,
                    event_ts=ts,
                    event_type=etype,
                    country=ev.get("country"),
                    region=ev.get("region"),
                    city=ev.get("city"),
                    ua_summary=ev.get("ua_summary"),
                    finder_name=ev.get("finder_name"),
                    finder_contact=ev.get("finder_contact"),
                    message=ev.get("message"),
                    lat=ev.get("lat"),
                    lng=ev.get("lng"),
                    accuracy=ev.get("accuracy"),
                )
            )
            added += 1
        if added:
            db.commit()
        return added

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "qr-studio", "cf_configured": cf.configured}

    @app.get("/")
    def index():
        idx = static_dir / "index.html"
        if not idx.exists():
            return {"service": "qr-studio", "docs": "/docs"}
        return FileResponse(str(idx))

    @app.get("/api/config")
    def get_config():
        return {
            "public_tag_base_url": cfg.public_tag_base_url,
            "studio_base_url": cfg.studio_base_url,
            "cf_configured": cf.configured,
            "greengeeks_import_dir": str(cfg.greengeeks_import_dir),
            "greengeeks_import_exists": cfg.greengeeks_import_dir.exists(),
        }

    @app.get("/api/cloudflare/status")
    def cf_status():
        return cf.check_connection()

    # ---------------------- Lost-Item Tags ----------------------

    @app.get("/api/tags")
    def list_tags(db: Session = Depends(get_db)):
        tags = db.query(LostTag).order_by(LostTag.updated_at.desc(), LostTag.id.desc()).all()
        return [serialize_tag(t) for t in tags]

    @app.post("/api/tags", status_code=201)
    def create_tag(body: TagCreate, db: Session = Depends(get_db)):
        slug = _allocate_slug(db, body.slug)
        legacy = (body.legacy_filename or "").strip() or None
        if legacy and db.query(LostTag).filter(LostTag.legacy_filename == legacy).first():
            raise HTTPException(status_code=409, detail=f"Legacy filename '{legacy}' is already mapped.")

        tag = LostTag(
            slug=slug,
            legacy_filename=legacy,
            tag_type=body.tag_type,
            label=body.label.strip() or f"{body.owner_name.strip().split()[0]}'s Tag",
            status=body.status,
            privacy_mode=body.privacy_mode,
            owner_name=body.owner_name.strip(),
            owner_display_name=body.owner_display_name.strip() or default_display_name(body.owner_name),
            phone=body.phone.strip(),
            email=body.email.strip(),
            note=body.note.strip(),
            reward_text=body.reward_text.strip(),
            notify_on_scan=body.notify_on_scan,
        )
        db.add(tag)
        db.commit()
        db.refresh(tag)
        return serialize_tag(tag)

    @app.put("/api/tags/{tag_id}")
    def update_tag(tag_id: int, body: TagUpdate, db: Session = Depends(get_db)):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")

        updates = body.model_dump(exclude_unset=True)
        if "legacy_filename" in updates:
            val = (updates["legacy_filename"] or "").strip() or None
            if val:
                dup = db.query(LostTag).filter(LostTag.legacy_filename == val, LostTag.id != tag_id).first()
                if dup:
                    raise HTTPException(status_code=409, detail=f"Legacy filename '{val}' is already mapped.")
            updates["legacy_filename"] = val

        for field, value in updates.items():
            if isinstance(value, str):
                value = value.strip()
            setattr(tag, field, value)
        tag.updated_at = utcnow()
        db.commit()
        db.refresh(tag)
        return serialize_tag(tag)

    @app.delete("/api/tags/{tag_id}")
    def delete_tag(tag_id: int, unpublish: bool = Query(default=True), db: Session = Depends(get_db)):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")
        unpublished = False
        if unpublish and tag.is_published and cf.configured:
            try:
                cf.unpublish_tag(tag.slug, tag.legacy_filename)
                unpublished = True
            except CloudflareKVError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
        db.delete(tag)
        db.commit()
        return {"deleted": True, "slug": tag.slug, "unpublished_from_cf": unpublished}

    @app.post("/api/tags/{tag_id}/publish")
    def publish_tag(tag_id: int, db: Session = Depends(get_db)):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")
        try:
            cf.publish_tag(tag)
        except CloudflareKVError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        tag.published_at = datetime.now(timezone.utc)
        tag.published_hash = tag.compute_publish_hash()
        db.commit()
        db.refresh(tag)
        return serialize_tag(tag)

    @app.post("/api/tags/publish-all")
    def publish_all_tags(db: Session = Depends(get_db)):
        tags = db.query(LostTag).all()
        published = 0
        errors = []
        for tag in tags:
            try:
                cf.publish_tag(tag)
                tag.published_at = datetime.now(timezone.utc)
                tag.published_hash = tag.compute_publish_hash()
                published += 1
            except CloudflareKVError as exc:
                errors.append({"slug": tag.slug, "error": str(exc)})
        db.commit()
        return {"published": published, "total": len(tags), "errors": errors}

    @app.post("/api/tags/{tag_id}/sync-scans")
    def sync_tag_scans(tag_id: int, db: Session = Depends(get_db)):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")
        try:
            added = _sync_tag_scans(db, tag)
        except CloudflareKVError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"slug": tag.slug, "new_events": added}

    @app.post("/api/tags/sync-all-scans")
    def sync_all_scans(db: Session = Depends(get_db)):
        tags = db.query(LostTag).filter(LostTag.published_at.isnot(None)).all()
        total_new = 0
        errors = []
        for tag in tags:
            try:
                total_new += _sync_tag_scans(db, tag)
            except CloudflareKVError as exc:
                errors.append({"slug": tag.slug, "error": str(exc)})
        return {"synced_tags": len(tags), "new_events": total_new, "errors": errors}

    @app.get("/api/tags/{tag_id}/scans")
    def get_tag_scans(tag_id: int, db: Session = Depends(get_db)):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")
        return [
            {
                "id": ev.id,
                "ts": ev.event_ts,
                "type": ev.event_type,
                "country": ev.country,
                "region": ev.region,
                "city": ev.city,
                "ua_summary": ev.ua_summary,
                "finder_name": ev.finder_name,
                "finder_contact": ev.finder_contact,
                "message": ev.message,
                "lat": ev.lat,
                "lng": ev.lng,
                "accuracy": ev.accuracy,
                "map_url": f"https://maps.google.com/?q={ev.lat:.6f},{ev.lng:.6f}"
                if ev.lat is not None and ev.lng is not None
                else None,
            }
            for ev in tag.scan_events
        ]

    @app.get("/api/tags/{tag_id}/qr.png")
    def tag_qr_png(tag_id: int, db: Session = Depends(get_db)):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")
        png = render_qr_png(f"{cfg.public_tag_base_url}/{tag.slug}", error_correction="H", box_size=14)
        return Response(
            content=png,
            media_type="image/png",
            headers={"Content-Disposition": f'inline; filename="tag-{tag.slug}.png"'},
        )

    @app.get("/api/tags/{tag_id}/qr.svg")
    def tag_qr_svg(tag_id: int, db: Session = Depends(get_db)):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")
        svg = render_qr_svg(f"{cfg.public_tag_base_url}/{tag.slug}", error_correction="H")
        return Response(
            content=svg,
            media_type="image/svg+xml",
            headers={"Content-Disposition": f'attachment; filename="tag-{tag.slug}.svg"'},
        )

    @app.get("/api/tags/{tag_id}/pdf")
    def tag_pdf(
        tag_id: int,
        layout: Literal["luggage", "keyfob"] = "luggage",
        copies: int = Query(default=8, ge=1, le=30),
        db: Session = Depends(get_db),
    ):
        tag = db.get(LostTag, tag_id)
        if not tag:
            raise HTTPException(status_code=404, detail="Tag not found.")
        item = {
            "url": f"{cfg.public_tag_base_url}/{tag.slug}",
            "slug": tag.slug,
            "label": tag.label,
            "short_label": tag.label or tag.slug,
            "owner_display_name": tag.owner_display_name or default_display_name(tag.owner_name),
            "status": tag.status,
            "reward_text": tag.reward_text,
        }
        items = [item] * copies
        pdf = render_keyfob_sheet_pdf(items) if layout == "keyfob" else render_luggage_sheet_pdf(items)
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="tag-{tag.slug}-{layout}.pdf"'},
        )

    @app.post("/api/tags/batch-pdf")
    def batch_tags_pdf(body: BatchPdfRequest, db: Session = Depends(get_db)):
        tags = db.query(LostTag).filter(LostTag.id.in_(body.tag_ids)).all()
        if not tags:
            raise HTTPException(status_code=404, detail="No matching tags found.")
        by_id = {t.id: t for t in tags}
        items = []
        for tid in body.tag_ids:
            tag = by_id.get(tid)
            if not tag:
                continue
            item = {
                "url": f"{cfg.public_tag_base_url}/{tag.slug}",
                "slug": tag.slug,
                "label": tag.label,
                "short_label": tag.label or tag.slug,
                "owner_display_name": tag.owner_display_name or default_display_name(tag.owner_name),
                "status": tag.status,
                "reward_text": tag.reward_text,
            }
            items.extend([item] * body.copies_each)
        pdf = render_keyfob_sheet_pdf(items) if body.layout == "keyfob" else render_luggage_sheet_pdf(items)
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="tags-sheet-{body.layout}.pdf"'},
        )

    @app.post("/api/import/greengeeks")
    def import_greengeeks(db: Session = Depends(get_db)):
        return import_greengeeks_directory(db, cfg.greengeeks_import_dir)

    # ---------------------- Static QR Codes ----------------------

    @app.get("/api/static-qrs")
    def list_static_qrs(db: Session = Depends(get_db)):
        items = db.query(StaticQR).order_by(StaticQR.created_at.desc(), StaticQR.id.desc()).all()
        return [serialize_static_qr(i) for i in items]

    @app.post("/api/static-qrs", status_code=201)
    def create_static_qr(body: StaticQRCreate, db: Session = Depends(get_db)):
        payload, meta = _build_static_payload(body)
        item = StaticQR(
            kind=body.kind,
            title=body.title.strip(),
            payload=payload,
            meta_json=json.dumps(meta),
            error_correction=body.error_correction,
            fg_color=body.fg_color,
            bg_color=body.bg_color,
            notes=body.notes.strip(),
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        return serialize_static_qr(item)

    @app.delete("/api/static-qrs/{qr_id}")
    def delete_static_qr(qr_id: int, db: Session = Depends(get_db)):
        item = db.get(StaticQR, qr_id)
        if not item:
            raise HTTPException(status_code=404, detail="Static QR not found.")
        db.delete(item)
        db.commit()
        return {"deleted": True, "id": qr_id}

    @app.get("/api/static-qrs/{qr_id}/qr.png")
    def static_qr_png(qr_id: int, db: Session = Depends(get_db)):
        item = db.get(StaticQR, qr_id)
        if not item:
            raise HTTPException(status_code=404, detail="Static QR not found.")
        png = render_qr_png(
            item.payload,
            error_correction=item.error_correction,
            fg_color=item.fg_color,
            bg_color=item.bg_color,
            box_size=14,
        )
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", item.title).strip("-") or f"qr-{item.id}"
        return Response(
            content=png,
            media_type="image/png",
            headers={"Content-Disposition": f'inline; filename="{safe}.png"'},
        )

    @app.get("/api/static-qrs/{qr_id}/qr.svg")
    def static_qr_svg(qr_id: int, db: Session = Depends(get_db)):
        item = db.get(StaticQR, qr_id)
        if not item:
            raise HTTPException(status_code=404, detail="Static QR not found.")
        svg = render_qr_svg(item.payload, error_correction=item.error_correction)
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", item.title).strip("-") or f"qr-{item.id}"
        return Response(
            content=svg,
            media_type="image/svg+xml",
            headers={"Content-Disposition": f'attachment; filename="{safe}.svg"'},
        )

    @app.get("/api/static-qrs/{qr_id}/pdf")
    def static_qr_pdf(qr_id: int, show_password: bool = False, db: Session = Depends(get_db)):
        item = db.get(StaticQR, qr_id)
        if not item:
            raise HTTPException(status_code=404, detail="Static QR not found.")
        try:
            meta = json.loads(item.meta_json or "{}")
        except ValueError:
            meta = {}
        ssid = meta.get("ssid") or item.title
        pw = meta.get("password") if (show_password and meta.get("password")) else None
        pdf = render_wifi_card_pdf(
            ssid=ssid,
            wifi_uri=item.payload,
            title=item.title,
            password_display=pw,
            subtitle=item.notes or "Point your phone camera at the QR code to connect",
        )
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", item.title).strip("-") or f"qr-{item.id}"
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe}-card.pdf"'},
        )

    @app.post("/api/preview/qr.png")
    def preview_qr(body: StaticQRCreate):
        payload, _ = _build_static_payload(body)
        png = render_qr_png(
            payload,
            error_correction=body.error_correction,
            fg_color=body.fg_color,
            bg_color=body.bg_color,
            box_size=10,
        )
        return Response(content=png, media_type="image/png")

    return app


app = create_app()
