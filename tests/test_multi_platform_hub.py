"""Tests for SYNAX Social Studio Multi-Platform OAuth Hub, Composer, Media Vault & Analytics."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.crypto import load_or_create_master_key
from app.db import Database
from app.services import SocialStudioApp
from app.storage import LocalDiskStorage


class TestMultiPlatformHub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.db = Database(root / "studio.sqlite3")
        self.storage = LocalDiskStorage(root / "media")
        self.master = load_or_create_master_key(root / "master.key")
        self.app = SocialStudioApp(db=self.db, storage=self.storage, master_key=self.master, public_base_url="https://social.synaxcode.com")
        self.owner = self.app.bootstrap_owner()

    def tearDown(self):
        self.tmp.cleanup()

    def test_catalog_exposes_all_six_platforms(self):
        plats = self.app.list_platforms_with_status(self.owner)
        ids = {p["id"] for p in plats}
        self.assertEqual(ids, {"instagram", "facebook", "tiktok", "youtube", "x", "linkedin"})
        for p in plats:
            self.assertIn("/api/v1/oauth/", p["redirect_uri"])
            self.assertFalse(p["oauth_configured"])

    def test_encrypted_platform_app_config_and_oauth_start(self):
        res = self.app.save_platform_app_config(
            self.owner,
            platform="x",
            client_id="x_client_123456789",
            client_secret="super_secret_x_key",
        )
        self.assertTrue(res["oauth_configured"])

        # Secret must NEVER appear in public status listing
        plats = {p["id"]: p for p in self.app.list_platforms_with_status(self.owner)}
        self.assertTrue(plats["x"]["oauth_configured"])
        self.assertNotIn("super_secret_x_key", str(plats["x"]))

        # Starting OAuth generates authorize_url with PKCE challenge for X
        flow = self.app.start_oauth_flow(self.owner, platform="x", handle_hint="@dr_aydin")
        self.assertIn("https://x.com/i/oauth2/authorize?", flow["authorize_url"])
        self.assertIn("code_challenge_method=S256", flow["authorize_url"])

    def test_connect_and_disconnect_multiple_platforms(self):
        for plat, handle in [("instagram", "acilyandal"), ("tiktok", "acilyandal_tt"), ("facebook", "AcilYandalPage"), ("youtube", "AcilYandalTV"), ("x", "acilyandal"), ("linkedin", "dr-omer-aydin")]:
            res = self.app.connect_platform_account(
                self.owner,
                platform=plat,
                handle=handle,
                access_token=f"tok_{plat}_valid_secret_12345",
            )
            self.assertEqual(res["status"], "connected")
            self.assertEqual(res["platform"], plat)

        accounts = self.app.list_accounts(self.owner)
        self.assertEqual(len(accounts), 6)
        # Ensure raw access_token is NEVER leaked
        self.assertNotIn("valid_secret_12345", str(accounts))

        # Disconnect TikTok
        tt = next(a for a in accounts if a["platform"] == "tiktok")
        disc = self.app.disconnect_account(self.owner, social_account_id=tt["id"])
        self.assertEqual(disc["status"], "disconnected")

        an = self.app.analytics_summary(self.owner)
        self.assertEqual(an["media_count"], 0)
        self.assertIsInstance(an["accounts_by_platform"], list)


if __name__ == "__main__":
    unittest.main()
