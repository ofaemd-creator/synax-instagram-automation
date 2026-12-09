#!/usr/bin/env python3
"""
SYNAX Instagram Scheduled Queue Publisher (`scheduler.py`)
Processes due items in a JSON content queue (photo, carousel, reels) with --dry-run safety.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from ig_client import InstagramGraphClient


def parse_iso_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def select_due_items(items: List[Dict[str, Any]], now: datetime) -> List[Dict[str, Any]]:
    due = []
    for item in items:
        if item.get("status") != "pending":
            continue
        sched = item.get("scheduled_at")
        if not sched or parse_iso_utc(sched) <= now:
            due.append(item)
    return due


def process_queue(queue_path: Path, dry_run: bool = False, client: InstagramGraphClient | None = None) -> int:
    data = json.loads(queue_path.read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else data.get("items", [])
    now = datetime.now(timezone.utc)
    due = select_due_items(items, now)
    ig = client or InstagramGraphClient()
    published = 0

    for item in due:
        kind = str(item.get("type", "photo")).lower()
        caption = str(item.get("caption", "")).strip()
        if dry_run:
            print(f"[DRY-RUN] Would publish {kind}: {item.get('id')} — {caption[:60]}")
            published += 1
            continue
        if kind == "photo":
            res = ig.publish_photo(item["image_url"], caption)
        elif kind == "reel":
            res = ig.publish_reel(item["video_url"], caption)
        elif kind == "carousel":
            res = ig.publish_carousel(item["image_urls"], caption)
        else:
            continue
        item["status"] = "published"
        item["published_id"] = res.get("id")
        item["published_at"] = now.isoformat()
        published += 1

    if not dry_run and published > 0:
        queue_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return published


def main() -> None:
    p = argparse.ArgumentParser(description="SYNAX Instagram Kuyruk Zamanlayıcı")
    p.add_argument("--queue", default="content_queue.json")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    count = process_queue(Path(args.queue), dry_run=args.dry_run)
    print(f"✓ İşlenen gönderi sayısı: {count}")


if __name__ == "__main__":
    main()
