"""Cloudflare Workers KV REST API client for 1-click tag publishing & scan-log syncing."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import quote
import requests

from config import Settings
from models import LostTag


class CloudflareKVError(RuntimeError):
    pass


class CloudflareKVClient:
    def __init__(self, settings: Settings, session: requests.Session | None = None):
        self.settings = settings
        self.session = session or requests.Session()

    @property
    def configured(self) -> bool:
        return self.settings.cf_configured

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.cf_api_token}"}

    def _value_url(self, key: str) -> str:
        encoded = quote(key, safe="")
        return (
            f"https://api.cloudflare.com/client/v4/accounts/{self.settings.cf_account_id}"
            f"/storage/kv/namespaces/{self.settings.cf_kv_namespace_id}/values/{encoded}"
        )

    def _ensure_configured(self) -> None:
        if not self.configured:
            raise CloudflareKVError(
                "Cloudflare KV is not configured. Set CLOUDFLARE_ACCOUNT_ID, "
                "CLOUDFLARE_KV_NAMESPACE_ID, and CLOUDFLARE_API_TOKEN in .env."
            )

    def check_connection(self) -> dict:
        if not self.configured:
            return {
                "configured": False,
                "reachable": False,
                "detail": "Missing CLOUDFLARE_KV_NAMESPACE_ID or CLOUDFLARE_API_TOKEN in .env",
            }
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/{self.settings.cf_account_id}"
            f"/storage/kv/namespaces/{self.settings.cf_kv_namespace_id}/keys?limit=10"
        )
        try:
            resp = self.session.get(url, headers=self._headers(), timeout=8)
            if resp.ok:
                return {"configured": True, "reachable": True, "detail": "Connected to Cloudflare Workers KV"}
            return {
                "configured": True,
                "reachable": False,
                "detail": f"Cloudflare API returned HTTP {resp.status_code}",
            }
        except requests.RequestException as exc:
            return {"configured": True, "reachable": False, "detail": str(exc)}

    def put_key(self, key: str, value: str) -> None:
        self._ensure_configured()
        resp = self.session.put(
            self._value_url(key),
            headers={**self._headers(), "Content-Type": "text/plain; charset=utf-8"},
            data=value.encode("utf-8"),
            timeout=10,
        )
        if not resp.ok:
            raise CloudflareKVError(f"KV PUT {key} failed (HTTP {resp.status_code}): {resp.text[:200]}")

    def delete_key(self, key: str) -> None:
        self._ensure_configured()
        resp = self.session.delete(self._value_url(key), headers=self._headers(), timeout=10)
        if not resp.ok and resp.status_code != 404:
            raise CloudflareKVError(f"KV DELETE {key} failed (HTTP {resp.status_code}): {resp.text[:200]}")

    def get_key_json(self, key: str):
        self._ensure_configured()
        resp = self.session.get(self._value_url(key), headers=self._headers(), timeout=10)
        if resp.status_code == 404:
            return None
        if not resp.ok:
            raise CloudflareKVError(f"KV GET {key} failed (HTTP {resp.status_code}): {resp.text[:200]}")
        try:
            return resp.json()
        except ValueError:
            return None

    def publish_tag(self, tag: LostTag) -> dict:
        payload = tag.edge_payload()
        payload["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.put_key(f"tag:{tag.slug}", json.dumps(payload))
        if tag.legacy_filename:
            self.put_key(f"legacy:{tag.legacy_filename}", tag.slug)
            if tag.legacy_filename.lower() != tag.legacy_filename:
                self.put_key(f"legacy:{tag.legacy_filename.lower()}", tag.slug)
        return payload

    def unpublish_tag(self, slug: str, legacy_filename: str | None = None) -> None:
        self.delete_key(f"tag:{slug}")
        if legacy_filename:
            self.delete_key(f"legacy:{legacy_filename}")
            if legacy_filename.lower() != legacy_filename:
                self.delete_key(f"legacy:{legacy_filename.lower()}")

    def pull_scan_events(self, slug: str) -> list[dict]:
        data = self.get_key_json(f"scans:{slug}")
        return data if isinstance(data, list) else []
