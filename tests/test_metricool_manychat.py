"""Tests for SYNAX Social Studio Phase 3: Metricool Auto-Pilot + ManyChat Comment-to-DM + SmartLinks."""

from __future__ import annotations

import hashlib
import hmac
import tempfile
import unittest
from pathlib import Path

from app.crypto import load_or_create_master_key
from app.db import Database
from app.manychat import verify_meta_webhook_signature
from app.services import SocialStudioApp
from app.storage import LocalDiskStorage


class TestMetricoolAndManychat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.db = Database(root / "studio.sqlite3")
        self.storage = LocalDiskStorage(root / "media")
        self.master = load_or_create_master_key(root / "master.key")
        self.app = SocialStudioApp(db=self.db, storage=self.storage, master_key=self.master, public_base_url="https://social.synaxcode.com")
        self.owner = self.app.bootstrap_owner()
        self.brands = self.app.ensure_flagship_brands(self.owner)

    def tearDown(self):
        self.tmp.cleanup()

    def test_flagship_brands_idempotent_and_seeded(self):
        self.assertIn("acilyandal", self.brands["account_ids"])
        self.assertIn("acilsariseron", self.brands["account_ids"])
        # Idempotent second call
        again = self.app.ensure_flagship_brands(self.owner)
        self.assertEqual(again["account_ids"], self.brands["account_ids"])

        autos = self.app.list_automations(self.owner)
        self.assertEqual(len(autos["rules"]), 4)

        bio_ay = self.app.get_public_bio_page("acilyandal")
        bio_ss = self.app.get_public_bio_page("acilsariseron")
        self.assertIsNotNone(bio_ay)
        self.assertIsNotNone(bio_ss)
        self.assertGreaterEqual(len(bio_ay["links"]), 3)

    def test_autopilot_generates_branded_1080_jpegs_and_drafts(self):
        ay_id = self.brands["account_ids"]["acilyandal"]
        ss_id = self.brands["account_ids"]["acilsariseron"]

        pack_ay = self.app.generate_autopilot_pack(self.owner, social_account_id=ay_id, days=3)
        self.assertEqual(pack_ay["created_count"], 3)

        pack_ss = self.app.generate_autopilot_pack(self.owner, social_account_id=ss_id, days=2, custom_topic="Sarı Serum Gerçekleri Test")
        self.assertEqual(pack_ss["created_count"], 2)

        media = self.app.list_media(self.owner)
        self.assertEqual(len(media), 5)
        for m in media:
            self.assertEqual(m["width"], 1080)
            self.assertEqual(m["height"], 1080)
            self.assertEqual(m["detected_magic_type"], "jpeg")

    def test_manychat_comment_to_dm_simulation_and_webhook_hmac(self):
        ay_id = self.brands["account_ids"]["acilyandal"]
        ss_id = self.brands["account_ids"]["acilsariseron"]

        sim1 = self.app.simulate_automation(self.owner, social_account_id=ay_id, incoming_text="Hocam ekg özetini alabilir miyim?")
        self.assertTrue(sim1["matched"])
        self.assertEqual(sim1["matched_keyword"], "EKG")
        self.assertIn("acilyandal.com", sim1["dm_message"])

        sim2 = self.app.simulate_automation(self.owner, social_account_id=ss_id, incoming_text="sarı serum linki pls")
        self.assertTrue(sim2["matched"])
        self.assertIn("acilsariseron", sim2["dm_message"])

        sim_none = self.app.simulate_automation(self.owner, social_account_id=ss_id, incoming_text="harika paylaşım elinize sağlık")
        self.assertFalse(sim_none["matched"])

        # HMAC-SHA256 webhook verification
        body = b'{"object":"instagram","entry":[]}'
        secret = "test_meta_app_secret"
        good_sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        self.assertTrue(verify_meta_webhook_signature(body, good_sig, secret))
        self.assertFalse(verify_meta_webhook_signature(body + b"x", good_sig, secret))


if __name__ == "__main__":
    unittest.main()
