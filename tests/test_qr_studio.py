"""Unit & API tests for QR Studio."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

from cf_kv_client import CloudflareKVClient
from config import Settings
from main import create_app
from models import SLUG_ALPHABET, generate_slug
from qr_renderer import build_vcard_payload, build_wifi_uri


class MockKVClient(CloudflareKVClient):
    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.store: dict[str, dict] = {}
        self.legacy: dict[str, str] = {}
        self.scans: dict[str, list[dict]] = {}

    @property
    def configured(self) -> bool:
        return True

    def check_connection(self) -> dict:
        return {"configured": True, "reachable": True, "detail": "Mock KV connected"}

    def publish_tag(self, tag) -> dict:
        payload = tag.edge_payload()
        self.store[tag.slug] = payload
        if tag.legacy_filename:
            self.legacy[tag.legacy_filename] = tag.slug
        return payload

    def unpublish_tag(self, slug: str, legacy_filename: str | None = None) -> None:
        self.store.pop(slug, None)
        if legacy_filename:
            self.legacy.pop(legacy_filename, None)

    def pull_scan_events(self, slug: str) -> list[dict]:
        return list(self.scans.get(slug, []))


class QRStudioTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.import_dir = Path(self.tmpdir.name) / "greengeeks"
        self.import_dir.mkdir()
        self.settings = Settings(
            db_path=Path(self.tmpdir.name) / "test.db",
            public_tag_base_url="https://tag.example.com",
            studio_base_url="https://qr.home.example.com",
            greengeeks_import_dir=self.import_dir,
            cf_account_id="acct",
            cf_kv_namespace_id="ns",
            cf_api_token="tok",
        )
        self.kv = MockKVClient(self.settings)
        self.app = create_app(settings=self.settings, kv_client=self.kv)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_slug_generation_alphabet_and_length(self):
        slug = generate_slug(8)
        self.assertEqual(len(slug), 8)
        for ch in slug:
            self.assertIn(ch, SLUG_ALPHABET)

    def test_wifi_and_vcard_builders(self):
        uri = build_wifi_uri("Guest;Wi:Fi", r'p@ss\w"rd', security="WPA", hidden=True)
        self.assertEqual(uri, r'WIFI:T:WPA;S:Guest\;Wi\:Fi;P:p@ss\\w\"rd;H:true;;')

        ent = build_wifi_uri("CorpNet", "secret", security="enterprise", username="alice")
        self.assertIn("U:alice", ent)

        vc = build_vcard_payload("Alex", "Taylor", phone="555-1234", email="alex@example.com")
        self.assertIn("BEGIN:VCARD", vc)
        self.assertIn("FN:Alex Taylor", vc)

    def test_tag_lifecycle_publish_dirty_and_scan_sync(self):
        # Create tag
        res = self.client.post(
            "/api/tags",
            json={
                "owner_name": "Alex Taylor",
                "label": "Travel Backpack",
                "phone": "+1-555-111-2222",
                "email": "alex@example.com",
                "tag_type": "bag",
                "privacy_mode": "direct",
            },
        )
        self.assertEqual(res.status_code, 201)
        tag = res.json()
        self.assertEqual(len(tag["slug"]), 8)
        self.assertFalse(tag["is_published"])
        self.assertTrue(tag["has_unpublished_changes"])

        # Publish to KV
        pub = self.client.post(f"/api/tags/{tag['id']}/publish")
        self.assertEqual(pub.status_code, 200)
        pub_data = pub.json()
        self.assertTrue(pub_data["is_published"])
        self.assertFalse(pub_data["has_unpublished_changes"])
        self.assertIn(tag["slug"], self.kv.store)

        # Edit marks unpublished changes
        upd = self.client.put(f"/api/tags/{tag['id']}", json={"status": "lost", "reward_text": "$50 reward"})
        self.assertEqual(upd.status_code, 200)
        self.assertTrue(upd.json()["has_unpublished_changes"])

        # Simulate Cloudflare scan & finder message
        self.kv.scans[tag["slug"]] = [
            {"ts": "2026-12-11T15:00:00Z", "type": "scan", "city": "Boston", "country": "US", "ua_summary": "iPhone"},
            {
                "ts": "2026-12-11T15:02:00Z",
                "type": "message",
                "finder_name": "Alex",
                "finder_contact": "555-9999",
                "message": "Found at Gate B12",
                "lat": 42.3656,
                "lng": -71.0096,
                "accuracy": 15,
            },
        ]
        sync = self.client.post(f"/api/tags/{tag['id']}/sync-scans")
        self.assertEqual(sync.status_code, 200)
        self.assertEqual(sync.json()["new_events"], 2)

        # Second sync is deduplicated
        sync2 = self.client.post(f"/api/tags/{tag['id']}/sync-scans")
        self.assertEqual(sync2.json()["new_events"], 0)

        scans = self.client.get(f"/api/tags/{tag['id']}/scans").json()
        self.assertEqual(len(scans), 2)
        msg_ev = [e for e in scans if e["type"] == "message"][0]
        self.assertIn("maps.google.com", msg_ev["map_url"])

        # QR PNG, SVG, and PDF outputs
        png = self.client.get(f"/api/tags/{tag['id']}/qr.png")
        self.assertEqual(png.status_code, 200)
        self.assertTrue(png.content.startswith(b"\x89PNG"))

        svg = self.client.get(f"/api/tags/{tag['id']}/qr.svg")
        self.assertEqual(svg.status_code, 200)
        self.assertIn(b"<svg", svg.content)

        for layout in ("luggage", "keyfob"):
            pdf = self.client.get(f"/api/tags/{tag['id']}/pdf?layout={layout}&copies=4")
            self.assertEqual(pdf.status_code, 200)
            self.assertTrue(pdf.content.startswith(b"%PDF"))

        # Delete unpublishes from KV
        dele = self.client.delete(f"/api/tags/{tag['id']}")
        self.assertEqual(dele.status_code, 200)
        self.assertTrue(dele.json()["unpublished_from_cf"])
        self.assertNotIn(tag["slug"], self.kv.store)

    def test_static_wifi_qr_and_pdf(self):
        res = self.client.post(
            "/api/static-qrs",
            json={
                "kind": "wifi",
                "title": "Guest Wi-Fi",
                "ssid": "GuestWiFi",
                "password": "welcome123",
                "security": "WPA",
            },
        )
        self.assertEqual(res.status_code, 201)
        item = res.json()
        self.assertIn("WIFI:T:WPA;S:GuestWiFi;P:welcome123", item["payload"])

        pdf = self.client.get(f"/api/static-qrs/{item['id']}/pdf?show_password=true")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_greengeeks_importer_idempotent(self):
        sample_html = """<!DOCTYPE html><html><body>
        <div class="info"><span class="label">Owner</span><span class="value">Jane Doe</span></div>
        <div class="info"><span class="label">Phone</span><a href="tel:555-000-1111" class="value">555-000-1111</a></div>
        <div class="info"><span class="label">Email</span><a href="mailto:jane@example.com" class="value">jane@example.com</a></div>
        </body></html>"""
        (self.import_dir / "JaneDoe.html").write_text(sample_html, encoding="utf-8")

        r1 = self.client.post("/api/import/greengeeks").json()
        self.assertEqual(len(r1["imported"]), 1)
        self.assertEqual(r1["imported"][0]["owner_name"], "Jane Doe")

        # Re-running skips existing
        r2 = self.client.post("/api/import/greengeeks").json()
        self.assertEqual(len(r2["imported"]), 0)
        self.assertEqual(r2["skipped"], ["JaneDoe.html"])


if __name__ == "__main__":
    unittest.main()
