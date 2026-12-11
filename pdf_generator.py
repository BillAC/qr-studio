"""Vector-crisp print-ready PDF tag/card sheets using ReportLab.

Supported v1 layouts (US Letter 8.5" x 11"):
  - luggage : 3.5" x 2.0" standard luggage tag inserts (8 per page, 2 cols x 4 rows)
  - keyfob  : 1.5" x 1.5" compact key-fob tags with round & square trim guides (15 per page, 3 cols x 5 rows)
  - wifi    : 4.0" x 6.0" tabletop guest Wi-Fi sign cards (2 per page, side-by-side)
"""

from __future__ import annotations

import io
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from qr_renderer import get_qr_matrix

BRAND_BLUE = colors.HexColor("#1d4ed8")
BRAND_DARK = colors.HexColor("#0f172a")
BRAND_MUTED = colors.HexColor("#475569")
CROP_GRAY = colors.HexColor("#94a3b8")
CARD_BG = colors.HexColor("#ffffff")
BANNER_RED = colors.HexColor("#dc2626")


def _draw_vector_qr(c: canvas.Canvas, payload: str, x: float, y: float, size: float, ec: str = "H") -> None:
    """Draw a razor-sharp vector QR code at (x, y) with total side length `size` (including quiet zone)."""
    matrix = get_qr_matrix(payload, error_correction=ec)
    n = len(matrix)
    quiet = 2
    total_modules = n + quiet * 2
    mod = size / total_modules

    c.saveState()
    c.setFillColor(colors.white)
    c.rect(x, y, size, size, stroke=0, fill=1)
    c.setFillColor(colors.black)
    for r, row in enumerate(matrix):
        for col, cell in enumerate(row):
            if cell:
                mx = x + (col + quiet) * mod
                my = y + size - (r + quiet + 1) * mod
                c.rect(mx, my, mod + 0.05, mod + 0.05, stroke=0, fill=1)
    c.restoreState()


def _draw_crop_marks(c: canvas.Canvas, x: float, y: float, w: float, h: float, mark: float = 6) -> None:
    c.saveState()
    c.setStrokeColor(CROP_GRAY)
    c.setLineWidth(0.5)
    # Corners
    for cx, dx in ((x, -mark), (x + w, mark)):
        for cy, dy in ((y, -mark), (y + h, mark)):
            c.line(cx, cy, cx + dx, cy)
            c.line(cx, cy, cx, cy + dy)
    c.restoreState()


def render_luggage_sheet_pdf(items: list[dict]) -> bytes:
    """Render 3.5" x 2.0" luggage tag cards (2x4 = 8 per Letter page)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    page_w, page_h = letter
    card_w, card_h = 3.5 * inch, 2.0 * inch
    cols, rows = 2, 4
    gap_x, gap_y = 0.35 * inch, 0.35 * inch
    start_x = (page_w - (cols * card_w + (cols - 1) * gap_x)) / 2
    start_y = page_h - (page_h - (rows * card_h + (rows - 1) * gap_y)) / 2 - card_h

    for idx, item in enumerate(items):
        pos = idx % (cols * rows)
        if idx > 0 and pos == 0:
            c.showPage()
        col = pos % cols
        row = pos // cols
        x = start_x + col * (card_w + gap_x)
        y = start_y - row * (card_h + gap_y)

        _draw_crop_marks(c, x, y, card_w, card_h)

        # Card border
        c.setFillColor(CARD_BG)
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.setLineWidth(0.75)
        c.roundRect(x, y, card_w, card_h, 8, stroke=1, fill=1)

        # Top banner
        banner_h = 0.38 * inch
        is_lost = item.get("status") == "lost"
        c.setFillColor(BANNER_RED if is_lost else BRAND_BLUE)
        c.roundRect(x, y + card_h - banner_h, card_w, banner_h, 8, stroke=0, fill=1)
        c.rect(x, y + card_h - banner_h, card_w, 8, stroke=0, fill=1)

        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 10.5)
        banner_label = item.get("banner_text") or ("LOST ITEM — SCAN TO RETURN" if is_lost else "IF FOUND, PLEASE SCAN QR")
        c.drawCentredString(x + card_w / 2, y + card_h - banner_h + 10, banner_label)

        # QR on left
        qr_size = 1.35 * inch
        qr_x = x + 0.16 * inch
        qr_y = y + (card_h - banner_h - qr_size) / 2
        _draw_vector_qr(c, item["url"], qr_x, qr_y, qr_size, ec="H")

        # Text on right
        tx = qr_x + qr_size + 0.14 * inch
        ty = y + card_h - banner_h - 0.30 * inch
        c.setFillColor(BRAND_DARK)
        c.setFont("Helvetica-Bold", 10.5)
        title = (item.get("label") or item.get("owner_display_name") or "Owner Contact")[:24]
        c.drawString(tx, ty, title)

        c.setFillColor(BRAND_MUTED)
        c.setFont("Helvetica", 8.5)
        c.drawString(tx, ty - 15, "Scan with phone camera")
        c.drawString(tx, ty - 27, "for contact info &")
        c.drawString(tx, ty - 39, "instant owner alert.")

        short_url = item["url"].replace("https://", "").replace("http://", "")
        c.setFillColor(BRAND_BLUE)
        c.setFont("Helvetica-Bold", 7.8)
        c.drawString(tx, y + 0.28 * inch, short_url[:30])

        if item.get("reward_text"):
            c.setFillColor(colors.HexColor("#15803d"))
            c.setFont("Helvetica-Bold", 8)
            c.drawString(tx, y + 0.14 * inch, item["reward_text"][:28])

    c.save()
    return buf.getvalue()


def render_keyfob_sheet_pdf(items: list[dict]) -> bytes:
    """Render 1.5" x 1.5" key-fob mini tags (3x5 = 15 per Letter page) with round trim guide."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    page_w, page_h = letter
    card_w, card_h = 1.5 * inch, 1.5 * inch
    cols, rows = 3, 5
    gap_x, gap_y = 0.5 * inch, 0.35 * inch
    start_x = (page_w - (cols * card_w + (cols - 1) * gap_x)) / 2
    start_y = page_h - (page_h - (rows * card_h + (rows - 1) * gap_y)) / 2 - card_h

    for idx, item in enumerate(items):
        pos = idx % (cols * rows)
        if idx > 0 and pos == 0:
            c.showPage()
        col = pos % cols
        row = pos // cols
        x = start_x + col * (card_w + gap_x)
        y = start_y - row * (card_h + gap_y)

        _draw_crop_marks(c, x, y, card_w, card_h, mark=5)

        # Outer square border + subtle circle trim guide for round key fobs
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.setLineWidth(0.6)
        c.rect(x, y, card_w, card_h, stroke=1, fill=0)

        c.saveState()
        c.setDash(2, 2)
        c.setStrokeColor(colors.HexColor("#94a3b8"))
        c.circle(x + card_w / 2, y + card_h / 2, card_w / 2 - 2, stroke=1, fill=0)
        c.restoreState()

        # Header
        c.setFillColor(BRAND_BLUE)
        c.setFont("Helvetica-Bold", 6.8)
        c.drawCentredString(x + card_w / 2, y + card_h - 14, "IF FOUND SCAN")

        # Centered QR
        qr_size = 0.94 * inch
        _draw_vector_qr(
            c,
            item["url"],
            x + (card_w - qr_size) / 2,
            y + (card_h - qr_size) / 2 - 2,
            qr_size,
            ec="H",
        )

        # Tiny label/slug footer
        c.setFillColor(BRAND_DARK)
        c.setFont("Helvetica-Bold", 6.2)
        footer = (item.get("short_label") or item.get("slug") or "")[:18]
        c.drawCentredString(x + card_w / 2, y + 8, footer)

    c.save()
    return buf.getvalue()


def render_wifi_card_pdf(
    ssid: str,
    wifi_uri: str,
    title: str = "Guest Wi-Fi",
    password_display: str | None = None,
    subtitle: str = "Point your phone camera at the QR code to join automatically",
) -> bytes:
    """Render two 4" x 6" tabletop Wi-Fi cards side-by-side on a US Letter page."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    page_w, page_h = letter
    card_w, card_h = 4.0 * inch, 6.0 * inch
    gap_x = 0.25 * inch
    start_x = (page_w - (2 * card_w + gap_x)) / 2
    y = (page_h - card_h) / 2

    for col in range(2):
        x = start_x + col * (card_w + gap_x)
        _draw_crop_marks(c, x, y, card_w, card_h)

        # Card frame
        c.setFillColor(CARD_BG)
        c.setStrokeColor(BRAND_BLUE)
        c.setLineWidth(1.5)
        c.roundRect(x, y, card_w, card_h, 14, stroke=1, fill=1)

        # Header band
        band_h = 0.95 * inch
        c.setFillColor(BRAND_BLUE)
        c.roundRect(x, y + card_h - band_h, card_w, band_h, 14, stroke=0, fill=1)
        c.rect(x, y + card_h - band_h, card_w, 14, stroke=0, fill=1)

        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 19)
        c.drawCentredString(x + card_w / 2, y + card_h - 0.52 * inch, title[:26])
        c.setFont("Helvetica", 9.5)
        c.drawCentredString(x + card_w / 2, y + card_h - 0.78 * inch, "Welcome! Scan to connect")

        # Large vector QR
        qr_size = 2.85 * inch
        qr_x = x + (card_w - qr_size) / 2
        qr_y = y + 1.85 * inch
        _draw_vector_qr(c, wifi_uri, qr_x, qr_y, qr_size, ec="H")

        # Network details
        c.setFillColor(BRAND_MUTED)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawCentredString(x + card_w / 2, y + 1.52 * inch, "NETWORK NAME (SSID)")
        c.setFillColor(BRAND_DARK)
        c.setFont("Helvetica-Bold", 15)
        c.drawCentredString(x + card_w / 2, y + 1.24 * inch, ssid[:28])

        if password_display:
            c.setFillColor(BRAND_MUTED)
            c.setFont("Helvetica-Bold", 8.5)
            c.drawCentredString(x + card_w / 2, y + 0.95 * inch, "PASSWORD")
            c.setFillColor(BRAND_DARK)
            c.setFont("Courier-Bold", 12)
            c.drawCentredString(x + card_w / 2, y + 0.72 * inch, password_display[:32])

        c.setFillColor(BRAND_MUTED)
        c.setFont("Helvetica", 8)
        c.drawCentredString(x + card_w / 2, y + 0.28 * inch, subtitle[:58])

    c.save()
    return buf.getvalue()
