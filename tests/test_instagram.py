import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import ig_client
import scheduler


class TestSynaxInstagramAutomation(unittest.TestCase):
    def test_select_due_items(self):
        now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        items = [
            {"id": "1", "status": "pending", "scheduled_at": "2026-12-09T11:00:00Z"},
            {"id": "2", "status": "pending", "scheduled_at": "2026-12-10T11:00:00Z"},
            {"id": "3", "status": "published", "scheduled_at": "2026-12-09T10:00:00Z"},
        ]
        due = scheduler.select_due_items(items, now)
        self.assertEqual([d["id"] for d in due], ["1"])

    def test_dry_run_queue_does_not_mutate(self):
        with tempfile.TemporaryDirectory() as td:
            q = Path(td) / "queue.json"
            q.write_text(json.dumps([
                {"id": "p1", "type": "photo", "image_url": "https://example.com/a.png", "caption": "Test", "scheduled_at": "2020-01-01T00:00:00Z", "status": "pending"}
            ]), encoding="utf-8")
            n = scheduler.process_queue(q, dry_run=True)
            self.assertEqual(n, 1)
            self.assertEqual(json.loads(q.read_text())[0]["status"], "pending")

    def test_publish_photo_calls_two_steps(self):
        c = ig_client.InstagramGraphClient("tok", "12345")
        with mock.patch.object(c, "_request", side_effect=[{"id": "c_1"}, {"id": "pub_1"}]) as m:
            res = c.publish_photo("https://example.com/img.png", "Merhaba")
            self.assertEqual(res["id"], "pub_1")
            self.assertEqual(m.call_count, 2)

    def test_carousel_validation(self):
        c = ig_client.InstagramGraphClient("tok", "12345")
        with self.assertRaises(ValueError):
            c.publish_carousel(["https://example.com/only_one.png"], "Test")


if __name__ == "__main__":
    unittest.main()
