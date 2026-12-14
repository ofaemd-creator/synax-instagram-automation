#!/usr/bin/env python3
"""Standalone SYNAX Social Studio Delivery Worker (lease + fencing_token + crash recovery)."""

from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from pathlib import Path

from app.crypto import load_or_create_master_key
from app.db import Database
from app.services import SocialStudioApp
from app.storage import LocalDiskStorage

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    ap = argparse.ArgumentParser(description="SYNAX Social Studio Delivery Worker")
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "social_v1"))
    ap.add_argument("--public-base-url", default=os.environ.get("SYNAX_SOCIAL_PUBLIC_URL", "https://social.synaxcode.com"))
    ap.add_argument("--live", action="store_true", help="Actually execute due deliveries (default: dry-run)")
    ap.add_argument("--loop", action="store_true", help="Run continuously every 20 seconds")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    db = Database(data_dir / "social_studio.sqlite3")
    storage = LocalDiskStorage(data_dir / "media")
    master_key = load_or_create_master_key(data_dir / "master.key")
    app = SocialStudioApp(db=db, storage=storage, master_key=master_key, public_base_url=args.public_base_url)
    app.bootstrap_owner()
    worker_id = f"worker-{uuid.uuid4().hex[:8]}"

    while True:
        recovered = app.recover_expired_leases()
        if not args.live:
            print(json.dumps({"worker": worker_id, "mode": "dry_run", "recovered_leases": recovered}), flush=True)
        else:
            claimed = app.claim_next_due(worker_id)
            if claimed:
                res = app.deliver_claimed(claimed, worker_id=worker_id)
                print(json.dumps({"worker": worker_id, "recovered": recovered, "result": res}, ensure_ascii=False), flush=True)
            else:
                print(json.dumps({"worker": worker_id, "idle": True, "recovered": recovered}), flush=True)
        if not args.loop:
            break
        time.sleep(20)


if __name__ == "__main__":
    main()
