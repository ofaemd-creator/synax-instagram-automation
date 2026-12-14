"""SYNAX Social Studio — ManyChat-Grade Comment-to-DM & Meta Webhook Engine."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


def verify_meta_webhook_signature(raw_body: bytes, signature_header: str, app_secret: str) -> bool:
    """Verify X-Hub-Signature-256 header from Meta Webhooks using constant-time HMAC-SHA256."""
    if not app_secret or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def match_keyword(incoming_text: str, keywords: list[str], match_mode: str = "contains") -> str | None:
    """Return matched keyword (Turkish case-insensitive) or None."""
    norm = incoming_text.strip().casefold()
    if match_mode == "any":
        return "*" if norm else None
    for kw in keywords:
        k = str(kw).strip().casefold()
        if not k:
            continue
        if match_mode == "exact" and norm == k:
            return str(kw).strip()
        if match_mode == "contains" and k in norm:
            return str(kw).strip()
    return None


def compose_dm_payload(dm_text: str, cta_label: str = "", cta_url: str = "") -> str:
    msg = dm_text.strip()
    if cta_url.strip():
        lbl = cta_label.strip() or "Bağlantı"
        msg = f"{msg}\n\n🔗 {lbl}: {cta_url.strip()}"
    return msg


def send_instagram_private_reply(
    *,
    graph_host: str,
    access_token: str,
    comment_id: str,
    dm_text: str,
    public_reply: str = "",
) -> dict[str, Any]:
    """Send official Meta Instagram Graph API comment private reply (+ optional public comment reply)."""
    results: dict[str, Any] = {}
    base = f"https://{graph_host}/v23.0"
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    # 1. Private DM reply to comment
    dm_body = json.dumps({"recipient": {"comment_id": comment_id}, "message": {"text": dm_text}}).encode("utf-8")
    req = urllib.request.Request(f"{base}/me/messages", data=dm_body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            results["dm"] = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        results["dm_error"] = f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')[:200]}"
    except Exception as exc:
        results["dm_error"] = str(exc)

    # 2. Optional public reply on the comment
    if public_reply.strip():
        pub_body = urllib.parse.urlencode({"message": public_reply.strip()}).encode("utf-8")
        req2 = urllib.request.Request(
            f"{base}/{comment_id}/replies",
            data=pub_body,
            headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req2, timeout=15) as r2:
                results["public_reply"] = json.loads(r2.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            results["public_reply_error"] = str(exc)
    return results
