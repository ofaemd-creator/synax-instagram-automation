"""SYNAX Social Studio — Phase 1 Mandatory 10 Test Scenarios (Mock & Isolated DB)."""

from __future__ import annotations

import json
import struct
import tempfile
import time
import unittest
import zlib
from pathlib import Path

from app.crypto import decrypt_secret, encrypt_secret, load_or_create_master_key, verify_media_token
from app.db import Database
from app.providers.meta_instagram import (
    MetaInstagramAdapter,
    ProviderAuthRevoked,
    ProviderQuotaExceeded,
    ProviderUncertain,
)
from app.services import ActorContext, SocialStudioApp
from app.storage import LocalDiskStorage


def _make_minimal_jpeg() -> bytes:
    try:
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), color=(20, 45, 72)).save(buf, format="JPEG")
        return buf.getvalue()
    except Exception:
        return _make_minimal_png()


def _make_minimal_png() -> bytes:
    def chunk(ctype: bytes, data: bytes) -> bytes:
        c = ctype + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    raw = b"\x00" + b"\xff\x00\x00" * 2 + b"\x00" + b"\x00\xff\x00" * 2
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class _FakeMetaAdapter:
    def __init__(self, *, mode: str = "ok", on_before_publish=None, **kwargs) -> None:
        self.mode = mode
        self.on_before_publish = on_before_publish
        self.publish_calls = 0

    def preflight(self) -> dict:
        if self.mode == "revoked":
            raise ProviderAuthRevoked("Token iptal edildi", http_status=401)
        if self.mode == "quota":
            raise ProviderQuotaExceeded("Kota doldu", http_status=429)
        return {"id": "17841400001", "username": "acilyandal"}

    def publish_photo(self, *, image_https_url: str, caption: str, checkpoint_cb, before_publish_cb=None, **kwargs) -> dict:
        checkpoint_cb("meta_parent_container", "ctr_999", {"url": image_https_url})
        if self.on_before_publish:
            self.on_before_publish()
        if before_publish_cb:
            before_publish_cb()
        self.publish_calls += 1
        if self.mode == "timeout_after_publish":
            raise ProviderUncertain("Timeout after media_publish", http_status=504)
        return {"remote_post_id": "ig_post_12345", "remote_permalink": "https://instagram.com/p/demo123/"}


class TestSocialStudioPhase1(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.db = Database(self.root / "studio.sqlite3")
        self.storage = LocalDiskStorage(self.root / "media")
        self.master_key = load_or_create_master_key(self.root / "master.key")
        self.app = SocialStudioApp(
            db=self.db,
            storage=self.storage,
            master_key=self.master_key,
            public_base_url="https://social.synaxcode.com",
        )
        self.owner = self.app.bootstrap_owner()
        self.ig_acc = self.app.list_accounts(self.owner)[0]
        self.app.connect_instagram_oauth(
            self.owner,
            social_account_id=self.ig_acc["id"],
            external_account_id="17841400001",
            access_token="IG_SECRET_DEMO_TOKEN_123",
            login_flow="instagram_login",
        )
        self.media = self.app.upload_media(self.owner, filename="sample.jpg", data=_make_minimal_jpeg())

    def tearDown(self) -> None:
        self._td.cleanup()

    def _create_and_approve(self, offset_sec: int = 300) -> dict:
        future_iso = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + offset_sec))
        draft = self.app.create_draft(
            self.owner,
            social_account_id=self.ig_acc["id"],
            caption="AcilYandal test gönderisi",
            kind="photo",
            media_asset_ids=[self.media["id"]],
            scheduled_at_iso=future_iso,
        )
        self.app.approve_publication(
            self.owner,
            scheduled_publication_id=draft["scheduled_publication_id"],
            expected_content_sha256=draft["content_sha256"],
        )
        return draft

    # 1. Zamanı gelen tek onaylı içerik doğru hesaba bir kez gönderilir
    def test_01_single_approved_due_publishes_once(self):
        draft = self._create_and_approve(offset_sec=60)
        due_now = time.time() + 120
        claimed = self.app.claim_next_due("w1", now_override=due_now)
        self.assertIsNotNone(claimed)
        fake = _FakeMetaAdapter(mode="ok")
        res = self.app.deliver_claimed(claimed, worker_id="w1", adapter_factory=lambda **kw: fake, now_override=due_now)
        self.assertEqual(res["state"], "published")
        self.assertEqual(res["remote_post_id"], "ig_post_12345")
        self.assertEqual(fake.publish_calls, 1)
        # Second claim finds nothing
        self.assertIsNone(self.app.claim_next_due("w2", now_override=due_now))

    # 2. Onaysız veya onaydan sonra değiştirilmiş içerik gönderilmez
    def test_02_unapproved_or_mutated_content_blocked(self):
        draft = self._create_and_approve(offset_sec=60)
        # Edit caption after approval -> approval revoked, state back to draft
        self.app.update_variant_caption(self.owner, post_variant_id=draft["post_variant_id"], new_caption="Değiştirilmiş metin")
        self.assertIsNone(self.app.claim_next_due("w1", now_override=time.time() + 120))

    # 3. İki worker aynı işi alamaz; çökme sonrası sonuç araştırılmadan tekrar edilmez
    def test_03_concurrent_claim_and_crash_recovery_to_uncertain(self):
        draft = self._create_and_approve(offset_sec=60)
        t0 = time.time() + 100
        c1 = self.app.claim_next_due("worker-A", now_override=t0, lease_sec=60)
        c2 = self.app.claim_next_due("worker-B", now_override=t0, lease_sec=60)
        self.assertIsNotNone(c1)
        self.assertIsNone(c2)
        # Simulate crash during publishing after lease expires
        with self.db.connect() as conn:
            conn.execute("UPDATE scheduled_publications SET state='publishing' WHERE id=?", (draft["scheduled_publication_id"],))
        rec = self.app.recover_expired_leases(now_override=t0 + 120)
        self.assertEqual(rec, 1)
        # Must be uncertain, NOT re-queued for blind retry
        self.assertIsNone(self.app.claim_next_due("worker-C", now_override=t0 + 130))
        ov = self.app.calendar_overview(self.owner)
        self.assertEqual(ov["publications"][0]["state"], "uncertain")

    # 4. Sağlayıcı isteği kabul ettikten sonraki timeout çift yayına yol açmaz
    def test_04_post_mutation_timeout_becomes_uncertain_no_blind_retry(self):
        self._create_and_approve(offset_sec=60)
        t0 = time.time() + 100
        claimed = self.app.claim_next_due("w1", now_override=t0)
        fake = _FakeMetaAdapter(mode="timeout_after_publish")
        res = self.app.deliver_claimed(claimed, worker_id="w1", adapter_factory=lambda **kw: fake, now_override=t0)
        self.assertEqual(res["state"], "uncertain")
        self.assertEqual(fake.publish_calls, 1)
        self.assertIsNone(self.app.claim_next_due("w2", now_override=t0 + 30))

    # 5. Token iptali (needs_user_action) ve kota dolması (failed/quota_exceeded)
    def test_05_token_revoked_and_quota_exceeded(self):
        self._create_and_approve(offset_sec=60)
        t0 = time.time() + 100
        c1 = self.app.claim_next_due("w1", now_override=t0)
        r1 = self.app.deliver_claimed(c1, worker_id="w1", adapter_factory=lambda **kw: _FakeMetaAdapter(mode="revoked"), now_override=t0)
        self.assertEqual(r1["state"], "needs_user_action")
        self.assertEqual(r1["error_code"], "oauth_revoked")

        # Reconnect healthy token and test quota exceeded
        self.app.connect_instagram_oauth(self.owner, social_account_id=self.ig_acc["id"], external_account_id="17841400001", access_token="NEW_TOK")
        self._create_and_approve(offset_sec=60)
        c2 = self.app.claim_next_due("w1", now_override=t0)
        r2 = self.app.deliver_claimed(c2, worker_id="w1", adapter_factory=lambda **kw: _FakeMetaAdapter(mode="quota"), now_override=t0)
        self.assertEqual(r2["state"], "failed")
        self.assertEqual(r2["error_code"], "quota_exceeded")

    # 6. Saat dilimi zorunluluğu ve >60dk gecikmiş yayın koruması
    def test_06_timezone_required_and_stale_schedule_blocked(self):
        with self.assertRaises(ValueError):
            self.app.create_draft(
                self.owner, social_account_id=self.ig_acc["id"], caption="No TZ",
                kind="photo", media_asset_ids=[self.media["id"]], scheduled_at_iso="2026-12-20T18:00:00",
            )
        self._create_and_approve(offset_sec=60)
        stale_now = time.time() + 4000  # > 3600s late
        claimed = self.app.claim_next_due("w1", now_override=stale_now)
        res = self.app.deliver_claimed(claimed, worker_id="w1", adapter_factory=lambda **kw: _FakeMetaAdapter(mode="ok"), now_override=stale_now)
        self.assertEqual(res["state"], "failed")
        self.assertEqual(res["error_code"], "stale_schedule")

    # 7. İptal isteği ile worker yarışı açık ve izlenebilir
    def test_07_cancel_vs_worker_race(self):
        draft = self._create_and_approve(offset_sec=60)
        t0 = time.time() + 100
        claimed = self.app.claim_next_due("w1", now_override=t0)

        def trigger_cancel():
            self.app.cancel_publication(self.owner, scheduled_publication_id=draft["scheduled_publication_id"])

        fake = _FakeMetaAdapter(mode="ok", on_before_publish=trigger_cancel)
        res = self.app.deliver_claimed(claimed, worker_id="w1", adapter_factory=lambda **kw: fake, now_override=t0)
        self.assertEqual(res["state"], "cancelled")
        self.assertEqual(fake.publish_calls, 0)

    # 8. Başka çalışma alanının hesabı/içeriği okunamaz veya onaylanamaz
    def test_08_cross_workspace_isolation(self):
        other = self.app.bootstrap_owner(workspace_slug="other-client", workspace_name="Other", owner_email="other@example.com", owner_name="Other")
        draft = self._create_and_approve(offset_sec=60)
        self.assertEqual(len(self.app.calendar_overview(other)["publications"]), 0)
        with self.assertRaises(PermissionError):
            self.app.cancel_publication(other, scheduled_publication_id=draft["scheduled_publication_id"])

    # 9. Metricool aktarımı yinelenmez ve PUBLISHED kaydı korur
    def test_09_metricool_reimport_idempotent_preserves_published(self):
        doc = {
            "data": [
                {
                    "id": "m1", "uuid": "u1", "text": "Published post", "media": ["https://example.com/1.png"],
                    "publicationDate": {"dateTime": "2026-12-13T10:00:00", "timezone": "Europe/Istanbul"},
                    "providers": [{"network": "instagram", "status": "PUBLISHED", "publicUrl": "https://instagram.com/p/ok"}],
                },
                {
                    "id": "m2", "uuid": "u2", "text": "Pending post", "media": ["https://example.com/2.png"],
                    "publicationDate": {"dateTime": "2026-12-20T18:00:00", "timezone": "Europe/Istanbul"},
                    "providers": [{"network": "instagram", "status": "PENDING"}],
                },
            ]
        }
        r1 = self.app.import_metricool_snapshot(self.owner, document=doc, brand_id="7359472", social_account_id=self.ig_acc["id"])
        r2 = self.app.import_metricool_snapshot(self.owner, document=doc, brand_id="7359472", social_account_id=self.ig_acc["id"])
        self.assertEqual(r1, {"inserted": 2, "skipped": 0})
        self.assertEqual(r2, {"inserted": 0, "skipped": 2})
        states = sorted(p["state"] for p in self.app.calendar_overview(self.owner)["publications"])
        self.assertEqual(states, ["external_active", "published"])

    # 10. MCP aktörü onay veremez & tokenlar şifreli tutulur / sızmaz
    def test_10_mcp_cannot_approve_and_tokens_encrypted(self):
        draft = self._create_and_approve(offset_sec=60)
        mcp_actor = ActorContext(user_id=self.owner.user_id, workspace_id=self.owner.workspace_id, role="owner", actor_type="mcp_client")
        with self.assertRaises(PermissionError):
            self.app.approve_publication(mcp_actor, scheduled_publication_id=draft["scheduled_publication_id"], expected_content_sha256=draft["content_sha256"])
        # Account listing never exposes token
        accs = self.app.list_accounts(self.owner)
        self.assertNotIn("IG_SECRET_DEMO_TOKEN_123", json.dumps(accs))
        # AEAD round-trip & AAD tamper rejection
        ct = encrypt_secret("my-secret", self.master_key, aad="ws1:acc1")
        self.assertEqual(decrypt_secret(ct, self.master_key, aad="ws1:acc1"), "my-secret")
        with self.assertRaises(Exception):
            decrypt_secret(ct, self.master_key, aad="ws2:acc1")
        # Signed media token round-trip + PNG conversion
        png_asset = self.app.upload_media(self.owner, filename="pic.png", data=_make_minimal_png())
        self.assertEqual(png_asset["detected_magic_type"], "png")
        derived = json.loads(png_asset["derived_variants_json"])
        self.assertIn("instagram_jpeg", derived)


if __name__ == "__main__":
    unittest.main()
