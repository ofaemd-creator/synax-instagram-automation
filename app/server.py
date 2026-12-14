#!/usr/bin/env python3
"""SYNAX Social Studio — Multi-Platform Production HTTP Server (social.synaxcode.com)."""

from __future__ import annotations

import argparse
import base64
import hmac
import json
import os
import secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from app.crypto import load_or_create_master_key
from app.db import Database
from app.manychat import verify_meta_webhook_signature
from app.services import ActorContext, SocialStudioApp
from app.storage import LocalDiskStorage
import hashlib
import html as html_lib

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"

STATIC_FILES = {
    "/static/pro.css": ("pro.css", "text/css; charset=utf-8"),
    "/static/pro.js": ("pro.js", "application/javascript; charset=utf-8"),
}


def load_or_create_access_key(path: Path) -> str:
    env_k = os.environ.get("SYNAX_SOCIAL_ACCESS_KEY", "").strip()
    if env_k:
        return env_k
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(secrets.token_urlsafe(32))
    path.chmod(0o600)
    return path.read_text(encoding="utf-8").strip()


def make_handler(app: SocialStudioApp, owner: ActorContext, access_key: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SYNAXSocialStudio/2.0"

        def log_message(self, fmt, *args):
            return

        def _send(
            self,
            code: int,
            body: bytes | dict,
            content_type: str = "application/json; charset=utf-8",
            cookie: str | None = None,
            location: str | None = None,
            head_only: bool = False,
        ):
            raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if cookie:
                self.send_header("Set-Cookie", cookie)
            if location:
                self.send_header("Location", location)
            self.end_headers()
            if not head_only:
                self.wfile.write(raw)

        def _is_authed(self) -> bool:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer ") and hmac.compare_digest(auth[7:].strip(), access_key):
                return True
            c = SimpleCookie()
            try:
                c.load(self.headers.get("Cookie", ""))
                return "synax_social" in c and hmac.compare_digest(c["synax_social"].value, access_key)
            except Exception:
                return False

        def do_HEAD(self):
            path = urlsplit(self.path).path
            if path == "/health":
                return self._send(200, b"", head_only=True)
            if path == "/":
                html = (WEB_DIR / "pro.html").read_bytes()
                return self._send(200, html, "text/html; charset=utf-8", head_only=True)
            if path in STATIC_FILES:
                fname, mime = STATIC_FILES[path]
                return self._send(200, (WEB_DIR / fname).read_bytes(), mime, head_only=True)
            return self._send(404, b"", head_only=True)

        def do_GET(self):
            parts = urlsplit(self.path)
            path = parts.path
            if path == "/health":
                return self._send(200, {"status": "ok", "service": "synax-social-studio", "phase": 3, "platforms": 6, "features": ["metricool_autopilot", "manychat_dm", "smartlinks"]})
            if path == "/":
                return self._send(200, (WEB_DIR / "pro.html").read_bytes(), "text/html; charset=utf-8")
            if path in STATIC_FILES:
                fname, mime = STATIC_FILES[path]
                return self._send(200, (WEB_DIR / fname).read_bytes(), mime)
            if path.startswith("/u/"):
                handle = path[3:].strip("/")
                bio = app.get_public_bio_page(handle)
                if not bio:
                    return self._send(404, b"<h1>Sayfa bulunamadi</h1>", "text/html; charset=utf-8")
                links_html = "".join(
                    f'<a class="link" href="{html_lib.escape(l.get("url","#"))}" target="_blank" rel="noopener">{html_lib.escape(l.get("label","Link"))}</a>'
                    for l in bio.get("links", [])
                )
                color = html_lib.escape(bio.get("theme_color") or "#0ea5a4")
                page = f"""<!DOCTYPE html><html lang="tr"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{html_lib.escape(bio['title'])} — SYNAX Bio</title>
<style>body{{margin:0;min-height:100vh;background:#f8fafc;color:#0f172a;font-family:-apple-system,Inter,sans-serif;display:flex;flex-direction:column}}
.bar{{display:flex;align-items:center;justify-content:space-between;height:52px;padding:0 20px;background:rgba(255,255,255,.94);border-bottom:1px solid #e2e8f0;position:sticky;top:0}}
.bar a{{color:#0f172a;text-decoration:none;font-weight:800;font-size:13.5px;display:inline-flex;align-items:center;gap:8px}}.mk{{width:24px;height:24px;border-radius:6px;background:#0f766e;color:#fff;display:inline-flex;align-items:center;justify-content:center;font-size:11px}}
.wrap{{flex:1;display:flex;align-items:center;justify-content:center;padding:28px 18px}}.box{{max-width:420px;width:100%;text-align:center;background:#fff;border:1px solid #e2e8f0;border-radius:20px;padding:28px 22px;box-shadow:0 8px 24px rgba(15,23,42,.06)}}
.av{{width:76px;height:76px;margin:0 auto 14px;border-radius:50%;background:{color};display:flex;align-items:center;justify-content:center;font-size:25px;font-weight:900;color:#fff}}
h1{{margin:0 0 6px;font-size:21px;color:#0f172a}}p{{margin:0 0 22px;color:#475569;font-size:13.5px}}
.link{{display:block;padding:13px 16px;margin-bottom:10px;border-radius:12px;background:#f8fafc;border:1px solid #e2e8f0;color:#0f172a;text-decoration:none;font-weight:700;transition:.15s}}
.link:hover{{border-color:{color};background:#fff;transform:translateY(-1px)}}.ft{{margin-top:20px;font-size:11.5px;color:#64748b}}</style></head>
<body><nav class="bar"><a href="https://synaxcode.com"><span class="mk">SX</span>SYNAX</a><a href="https://social.synaxcode.com" style="font-weight:600;color:#0f766e;font-size:12.5px;">Social Studio →</a></nav>
<div class="wrap"><div class="box"><div class="av">@{html_lib.escape(bio['handle'][:2].upper())}</div><h1>{html_lib.escape(bio['title'])}</h1><p>{html_lib.escape(bio['subtitle'])}</p>{links_html}<div class="ft">⚡ SYNAX Social Studio SmartLink</div></div></div></body></html>"""
                return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/api/v1/webhooks/meta":
                qs = parse_qs(parts.query)
                expected_tok = os.environ.get("SYNAX_META_WEBHOOK_VERIFY_TOKEN") or hashlib.sha256(app.master_key + b":meta_webhook").hexdigest()[:24]
                if (qs.get("hub.mode") or [""])[0] == "subscribe" and hmac.compare_digest((qs.get("hub.verify_token") or [""])[0], expected_tok):
                    return self._send(200, (qs.get("hub.challenge") or [""])[0].encode("utf-8"), "text/plain; charset=utf-8")
                return self._send(403, {"error": "Webhook doğrulama tokenı eşleşmedi."})
            if path.startswith("/m/"):
                token = path[3:].strip("/")
                try:
                    file_path, mime = app.resolve_signed_media(token)
                    return self._send(200, file_path.read_bytes(), mime)
                except Exception as exc:
                    return self._send(403, {"error": str(exc)})

            # Official OAuth 2.0 callback handler: /api/v1/oauth/<platform>/callback
            if path.startswith("/api/v1/oauth/") and path.endswith("/callback"):
                segs = path.strip("/").split("/")
                platform = segs[3] if len(segs) == 5 else ""
                qs = parse_qs(parts.query)
                if "error" in qs:
                    err = qs.get("error_description", qs["error"])[0]
                    return self._send(302, b"", location="/?" + urlencode({"tab": "connections", "oauth_err": err}))
                code = (qs.get("code") or [""])[0]
                state = (qs.get("state") or [""])[0]
                if not code or not state:
                    return self._send(302, b"", location="/?" + urlencode({"tab": "connections", "oauth_err": "Eksik OAuth kodu veya state."}))
                try:
                    app.complete_oauth_callback(owner, platform=platform, code=code, state=state)
                    return self._send(302, b"", location="/?" + urlencode({"tab": "connections", "oauth_ok": platform}))
                except Exception as exc:
                    return self._send(302, b"", location="/?" + urlencode({"tab": "connections", "oauth_err": str(exc)[:180]}))

            if not self._is_authed():
                return self._send(401, {"error": "Oturum gerekli."})
            if path == "/api/v1/calendar":
                return self._send(200, app.calendar_overview(owner))
            if path == "/api/v1/accounts":
                return self._send(200, {"accounts": app.list_accounts(owner)})
            if path == "/api/v1/platforms":
                return self._send(200, {"platforms": app.list_platforms_with_status(owner)})
            if path == "/api/v1/media":
                return self._send(200, {"media": app.list_media(owner)})
            if path == "/api/v1/analytics":
                return self._send(200, app.analytics_summary(owner))
            if path == "/api/v1/automations":
                res = app.list_automations(owner)
                res["verify_token"] = os.environ.get("SYNAX_META_WEBHOOK_VERIFY_TOKEN") or hashlib.sha256(app.master_key + b":meta_webhook").hexdigest()[:24]
                return self._send(200, res)
            if path == "/api/v1/biolinks":
                return self._send(200, {"biolinks": app.list_bio_links(owner)})
            return self._send(404, {"error": "Bulunamadı."})

        def do_POST(self):
            path = urlsplit(self.path).path
            try:
                length = int(self.headers.get("Content-Length", "0"))
                max_len = 22 * 1024 * 1024 if path == "/api/v1/media/upload" else 2 * 1024 * 1024
                if length < 1 or length > max_len:
                    return self._send(413, {"error": "İstek boyutu geçersiz."})
                raw_body = self.rfile.read(length)
                data = json.loads(raw_body.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("JSON nesnesi gerekli.")
            except Exception:
                return self._send(400, {"error": "Geçerli JSON gerekli."})

            if path == "/api/v1/webhooks/meta":
                _cid, secret, _redir, _extra = app._resolve_platform_credentials(owner.workspace_id, "instagram")
                sig = self.headers.get("X-Hub-Signature-256", "")
                if secret and not verify_meta_webhook_signature(raw_body, sig, secret):
                    return self._send(403, {"error": "Geçersiz Meta webhook imzası."})
                handled = 0
                for entry in data.get("entry") or []:
                    ig_id = str(entry.get("id") or "")
                    accs = [a for a in app.list_accounts(owner) if a["platform"] == "instagram" and (not ig_id or a["external_account_id"] == ig_id)]
                    target_acc = accs[0] if accs else None
                    if not target_acc:
                        continue
                    for ch in entry.get("changes") or []:
                        val = ch.get("value") or {}
                        if ch.get("field") == "comments" and val.get("text"):
                            app.simulate_automation(
                                owner,
                                social_account_id=target_acc["id"],
                                incoming_text=str(val.get("text", "")),
                                sender_handle=str((val.get("from") or {}).get("username") or "instagram_user"),
                                comment_id=str(val.get("id") or ""),
                                live_dispatch=True,
                            )
                            handled += 1
                return self._send(200, {"ok": True, "handled": handled})

            if path == "/api/v1/auth/login":
                cand = str(data.get("key", ""))
                if cand and hmac.compare_digest(cand, access_key):
                    return self._send(
                        200,
                        {"ok": True, "workspace_id": owner.workspace_id},
                        cookie=f"synax_social={access_key}; HttpOnly; SameSite=Lax; Path=/; Max-Age=28800",
                    )
                return self._send(401, {"error": "Erişim anahtarı geçersiz."})

            if path == "/api/v1/auth/logout":
                return self._send(
                    200,
                    {"ok": True},
                    cookie="synax_social=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
                )

            if not self._is_authed():
                return self._send(401, {"error": "Oturum gerekli."})

            try:
                if path.startswith("/api/v1/platforms/") and path.endswith("/config"):
                    segs = path.strip("/").split("/")
                    platform = segs[3] if len(segs) == 5 else ""
                    return self._send(200, app.save_platform_app_config(
                        owner,
                        platform=platform,
                        client_id=str(data.get("client_id", "")),
                        client_secret=str(data.get("client_secret", "")),
                        redirect_uri=str(data.get("redirect_uri", "")),
                        config_id=str(data["config_id"]) if "config_id" in data else None,
                    ))

                if path.startswith("/api/v1/oauth/") and path.endswith("/start"):
                    segs = path.strip("/").split("/")
                    platform = segs[3] if len(segs) == 5 else ""
                    return self._send(200, app.start_oauth_flow(
                        owner,
                        platform=platform,
                        handle_hint=str(data.get("handle_hint", "")),
                    ))

                if path == "/api/v1/accounts/connect":
                    return self._send(200, app.connect_platform_account(
                        owner,
                        platform=str(data.get("platform", "")),
                        handle=str(data.get("handle", "")),
                        display_name=str(data.get("display_name", "")),
                        external_account_id=str(data.get("external_account_id", "")),
                        access_token=str(data.get("access_token", "")),
                        refresh_token=str(data.get("refresh_token", "")),
                        login_flow=str(data.get("login_flow", "")),
                        scopes_granted=str(data.get("scopes_granted", "")),
                        social_account_id=str(data.get("social_account_id", "")),
                    ))

                if path == "/api/v1/accounts/disconnect":
                    return self._send(200, app.disconnect_account(
                        owner,
                        social_account_id=str(data["social_account_id"]),
                    ))

                if path == "/api/v1/media/upload":
                    raw_bytes = base64.b64decode(str(data["content_base64"]), validate=True)
                    return self._send(200, app.upload_media(
                        owner,
                        filename=str(data.get("filename", "upload.jpg")),
                        data=raw_bytes,
                        attribution=str(data.get("attribution", "")),
                    ))

                if path == "/api/v1/drafts":
                    return self._send(200, app.create_draft(
                        owner,
                        social_account_id=str(data["social_account_id"]),
                        kind=str(data.get("kind", "photo")),
                        caption=str(data.get("caption", "")),
                        scheduled_at_iso=str(data["scheduled_at_iso"]),
                        media_asset_ids=list(data.get("media_asset_ids") or []),
                        title=str(data.get("title", "")),
                        platform_metadata={"note": str(data.get("clinical_review_note", ""))} if data.get("clinical_review_note") else None,
                    ))

                if path == "/api/v1/publications/approve":
                    return self._send(200, app.approve_publication(
                        owner,
                        scheduled_publication_id=data["scheduled_publication_id"],
                        expected_content_sha256=data["expected_content_sha256"],
                        scheduled_at_iso=data.get("scheduled_at_iso"),
                        note=str(data.get("note", "")),
                    ))

                if path == "/api/v1/publications/cancel":
                    return self._send(200, app.cancel_publication(
                        owner,
                        scheduled_publication_id=data["scheduled_publication_id"],
                    ))

                if path == "/api/v1/publications/approve-all":
                    return self._send(200, app.approve_all_drafts(
                        owner,
                        social_account_id=str(data.get("social_account_id", "")),
                    ))

                if path == "/api/v1/autopilot/generate":
                    return self._send(200, app.generate_autopilot_pack(
                        owner,
                        social_account_id=str(data["social_account_id"]),
                        days=int(data.get("days", 7)),
                        custom_topic=str(data.get("custom_topic", "")),
                    ))

                if path == "/api/v1/automations/create":
                    return self._send(200, app.create_automation_rule(
                        owner,
                        social_account_id=str(data["social_account_id"]),
                        name=str(data.get("name", "")),
                        keywords=list(data.get("keywords") or []),
                        dm_message_text=str(data.get("dm_message_text", "")),
                        public_reply_text=str(data.get("public_reply_text", "")),
                        dm_cta_label=str(data.get("dm_cta_label", "")),
                        dm_cta_url=str(data.get("dm_cta_url", "")),
                        trigger_type=str(data.get("trigger_type", "comment_keyword")),
                        match_mode=str(data.get("match_mode", "contains")),
                    ))

                if path == "/api/v1/automations/toggle":
                    return self._send(200, app.toggle_automation_rule(
                        owner,
                        rule_id=str(data["rule_id"]),
                        is_active=bool(data.get("is_active", True)),
                    ))

                if path == "/api/v1/automations/delete":
                    return self._send(200, app.delete_automation_rule(
                        owner,
                        rule_id=str(data["rule_id"]),
                    ))

                if path == "/api/v1/automations/simulate":
                    return self._send(200, app.simulate_automation(
                        owner,
                        social_account_id=str(data["social_account_id"]),
                        incoming_text=str(data.get("incoming_text", "")),
                        sender_handle=str(data.get("sender_handle", "ornek_takipci")),
                    ))
            except (ValueError, KeyError, PermissionError) as exc:
                return self._send(400, {"error": str(exc)})
            return self._send(404, {"error": "Bulunamadı."})

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="SYNAX Social Studio API Server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "social_v1"))
    ap.add_argument("--public-base-url", default=os.environ.get("SYNAX_SOCIAL_PUBLIC_URL", "https://social.synaxcode.com"))
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    db = Database(data_dir / "social_studio.sqlite3")
    storage = LocalDiskStorage(data_dir / "media")
    master_key = load_or_create_master_key(data_dir / "master.key")
    access_key = load_or_create_access_key(data_dir / "access.key")
    app = SocialStudioApp(db=db, storage=storage, master_key=master_key, public_base_url=args.public_base_url)
    owner = app.bootstrap_owner()
    app.ensure_flagship_brands(owner)

    srv = ThreadingHTTPServer((args.host, args.port), make_handler(app, owner, access_key))
    print(f"SYNAX Social Studio Pro listening on http://{args.host}:{args.port} (public: {args.public_base_url})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
