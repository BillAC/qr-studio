"""Idempotent importer for legacy GreenGeeks bag-tag HTML files."""

from __future__ import annotations

from pathlib import Path
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from models import LostTag, default_display_name, generate_slug


def parse_greengeeks_html(html_path: Path) -> dict | None:
    """Extract owner_name, phone, email, and banner label from a generated GreenGeeks bag-tag HTML file."""
    content = html_path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(content, "html.parser")

    owner_name = ""
    phone = ""
    email = ""

    for info in soup.select(".info"):
        label_el = info.select_one(".label")
        value_el = info.select_one(".value")
        if not label_el or not value_el:
            continue
        label_txt = label_el.get_text(strip=True).lower()
        val_txt = value_el.get_text(strip=True)
        if "owner" in label_txt or "name" in label_txt:
            owner_name = val_txt
        elif "phone" in label_txt:
            phone = val_txt
        elif "email" in label_txt:
            email = val_txt

    if not phone:
        tel_el = soup.select_one('a[href^="tel:"]')
        if tel_el:
            phone = tel_el.get("href", "").replace("tel:", "").strip()

    if not email:
        mail_el = soup.select_one('a[href^="mailto:"]')
        if mail_el:
            email = mail_el.get("href", "").replace("mailto:", "").strip()

    if not owner_name and not phone and not email:
        return None

    stem = html_path.stem
    owner_name = owner_name or stem
    return {
        "legacy_filename": html_path.name,
        "owner_name": owner_name,
        "owner_display_name": default_display_name(owner_name),
        "phone": phone,
        "email": email,
        "label": f"{owner_name.split()[0]}'s Bag Tag",
        "tag_type": "bag",
        "note": "Thank you for your honesty and kindness!",
    }


def _unique_slug(db: Session) -> str:
    for _ in range(20):
        candidate = generate_slug(8)
        if not db.query(LostTag).filter(LostTag.slug == candidate).first():
            return candidate
    raise RuntimeError("Could not allocate unique slug")


def import_greengeeks_directory(db: Session, directory: Path) -> dict:
    if not directory.exists() or not directory.is_dir():
        return {"imported": [], "skipped": [], "errors": [f"Directory not found: {directory}"]}

    imported: list[dict] = []
    skipped: list[str] = []
    errors: list[str] = []

    for html_file in sorted(directory.glob("*.html")):
        existing = db.query(LostTag).filter(LostTag.legacy_filename == html_file.name).first()
        if existing:
            skipped.append(html_file.name)
            continue

        try:
            parsed = parse_greengeeks_html(html_file)
            if not parsed:
                errors.append(f"{html_file.name}: could not extract contact fields")
                continue

            tag = LostTag(
                slug=_unique_slug(db),
                legacy_filename=parsed["legacy_filename"],
                tag_type=parsed["tag_type"],
                label=parsed["label"],
                status="active",
                privacy_mode="direct",
                owner_name=parsed["owner_name"],
                owner_display_name=parsed["owner_display_name"],
                phone=parsed["phone"],
                email=parsed["email"],
                note=parsed["note"],
                reward_text="",
                notify_on_scan=True,
            )
            db.add(tag)
            db.commit()
            db.refresh(tag)
            imported.append({"filename": html_file.name, "slug": tag.slug, "owner_name": tag.owner_name})
        except Exception as exc:
            db.rollback()
            errors.append(f"{html_file.name}: {exc}")

    return {"imported": imported, "skipped": skipped, "errors": errors}
