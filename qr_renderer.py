"""QR code PNG/SVG renderer plus Wi-Fi & vCard payload builders."""

from __future__ import annotations

import io
import qrcode
import qrcode.image.svg
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q

EC_MAP = {
    "L": ERROR_CORRECT_L,
    "M": ERROR_CORRECT_M,
    "Q": ERROR_CORRECT_Q,
    "H": ERROR_CORRECT_H,
}


def escape_wifi_field(value: str) -> str:
    for ch in ("\\", ";", ",", ":", '"'):
        value = value.replace(ch, "\\" + ch)
    return value


def build_wifi_uri(
    ssid: str,
    password: str = "",
    security: str = "WPA",
    username: str = "",
    hidden: bool = False,
) -> str:
    sec = (security or "WPA").strip().lower()
    if sec in ("nopass", "open", "none"):
        parts = ["T:nopass", f"S:{escape_wifi_field(ssid)}"]
    elif sec == "enterprise":
        if not username:
            raise ValueError("Enterprise Wi-Fi requires a username.")
        parts = [
            "T:WPA",
            f"S:{escape_wifi_field(ssid)}",
            f"P:{escape_wifi_field(password)}",
            f"U:{escape_wifi_field(username)}",
        ]
    else:
        parts = [
            "T:WPA",
            f"S:{escape_wifi_field(ssid)}",
            f"P:{escape_wifi_field(password)}",
        ]
    parts.append(f"H:{'true' if hidden else 'false'}")
    return "WIFI:" + ";".join(parts) + ";;"


def build_vcard_payload(
    first_name: str,
    last_name: str = "",
    phone: str = "",
    email: str = "",
    org: str = "",
    url: str = "",
) -> str:
    full = f"{first_name} {last_name}".strip()
    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"N:{last_name};{first_name};;;",
        f"FN:{full}",
    ]
    if org:
        lines.append(f"ORG:{org}")
    if phone:
        lines.append(f"TEL;TYPE=CELL:{phone}")
    if email:
        lines.append(f"EMAIL:{email}")
    if url:
        lines.append(f"URL:{url}")
    lines.append("END:VCARD")
    return "\n".join(lines)


def _make_qr(payload: str, error_correction: str = "H", box_size: int = 12, border: int = 4) -> qrcode.QRCode:
    qr = qrcode.QRCode(
        version=None,
        error_correction=EC_MAP.get(error_correction.upper(), ERROR_CORRECT_H),
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    return qr


def render_qr_png(
    payload: str,
    error_correction: str = "H",
    box_size: int = 12,
    border: int = 4,
    fg_color: str = "#000000",
    bg_color: str = "#ffffff",
) -> bytes:
    qr = _make_qr(payload, error_correction=error_correction, box_size=box_size, border=border)
    img = qr.make_image(fill_color=fg_color or "#000000", back_color=bg_color or "#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def render_qr_svg(
    payload: str,
    error_correction: str = "H",
    box_size: int = 12,
    border: int = 4,
) -> bytes:
    qr = _make_qr(payload, error_correction=error_correction, box_size=box_size, border=border)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()


def get_qr_matrix(payload: str, error_correction: str = "H") -> list[list[bool]]:
    qr = _make_qr(payload, error_correction=error_correction, box_size=1, border=0)
    return qr.get_matrix()
