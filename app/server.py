#!/usr/bin/env python3
"""SYNAX Social Studio — Phase 1 Production HTTP Server (social.synaxcode.com)."""

from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from app.crypto import load_or_create_master_key
from app.db import Database
from app.services import ActorContext, SocialStudioApp
from app.storage import LocalDiskStorage

ROOT = Path(__file__).resolve().parent.parent

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SYNAX Social Studio — Bağımsız Yayın &amp; Takvim Merkezi</title>
  <style>
    :root{--bg:#081016;--card:#0f1b24;--border:rgba(142,226,219,.18);--mint:#8ee2db;--teal:#0ea5a4;--text:#e6f2f5;--muted:#93aab5;--ok:#10b981;--warn:#f59e0b;--err:#f43f5e}
    *{box-sizing:border-box}
    body{margin:0;background:radial-gradient(circle at top right,#102a38 0%,var(--bg) 60%);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;font-size:13.5px;line-height:1.55}
    .suite{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;padding:8px 18px;background:rgba(8,16,22,.94);border-bottom:1px solid var(--border);font-size:12px}
    .suite a{color:#cfe4ec;text-decoration:none;padding:4px 9px;border-radius:999px;font-weight:600}
    .suite a.active,.suite a:hover{color:var(--mint);background:rgba(14,165,164,.16)}
    .wrap{max-width:1100px;margin:0 auto;padding:24px 18px 60px}
    .hero{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:20px 22px;margin-bottom:16px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px}
    .hero h1{margin:0 0 4px;font-size:21px}
    .muted{color:var(--muted);font-size:12.5px}
    .pill{display:inline-block;padding:3px 10px;border-radius:999px;font-size:11px;font-weight:700;background:rgba(16,185,129,.16);color:#6ee7b7;border:1px solid rgba(16,185,129,.35)}
    .grid{display:grid;grid-template-columns:300px 1fr;gap:16px}
    @media(max-width:820px){.grid{grid-template-columns:1fr}}
    .card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:16px}
    h2{margin:0 0 10px;font-size:14.5px;color:var(--mint)}
    .row{padding:10px;border:1px solid rgba(255,255,255,.07);border-radius:10px;margin-bottom:8px;background:rgba(0,0,0,.22)}
    .st{font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;background:rgba(142,226,219,.14);color:var(--mint)}
    .st.published{background:rgba(16,185,129,.2);color:#6ee7b7}
    .st.external_active{background:rgba(245,158,11,.18);color:#fcd34d}
    .st.failed,.st.uncertain,.st.needs_user_action{background:rgba(244,63,94,.2);color:#fda4af}
    input,button{font-family:inherit;font-size:13px;border-radius:8px}
    input{background:#091118;color:var(--text);border:1px solid var(--border);padding:7px 10px}
    button{background:linear-gradient(135deg,#087f83,#0ea5a4);color:#fff;border:none;padding:7px 14px;font-weight:700;cursor:pointer}
    button.sec{background:rgba(255,255,255,.08);border:1px solid var(--border)}
  </style>
</head>
<body>
  <nav class="suite">
    <a href="https://synaxcode.com" style="color:#8ee2db;font-weight:800;">⚡ SYNAXCODE Suite</a>
    <div>
      <a href="https://synaxcode.com">Ana Portal</a>
      <a href="https://chat.synaxcode.com">Chat 2.0</a>
      <a href="https://code.synaxcode.com">Web IDE</a>
      <a href="https://social.synaxcode.com" class="active">Social Studio</a>
      <a href="https://synaxcode.com/benchmarks.html">Benchmarks</a>
      <a href="https://synaxcode.com/legal.html">Lisans &amp; KVKK</a>
    </div>
  </nav>
  <div class="wrap">
    <section class="hero">
      <div>
        <h1>SYNAX Social Studio <span style="font-size:12px;color:var(--mint);">Aşama 1 · Bağımsız Yayın Motoru</span></h1>
        <div class="muted">Buffer/Metricool bağımsız · Resmi Meta Instagram Graph API · AEAD Şifreli OAuth · İmzalı HTTPS Medya · Fencing-Token Worker</div>
      </div>
      <span class="pill">✓ HTTPS Aktif · Otonom Kuyruk Hazır</span>
    </section>

    <section class="card" id="authBox" style="margin-bottom:16px;">
      <h2>🔐 Yönetici Oturumu</h2>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
        <input id="keyInput" type="password" placeholder="SYNAX Social Studio erişim anahtarı" style="min-width:260px;" />
        <button onclick="login()">Giriş Yap</button>
        <span id="authMsg" class="muted"></span>
      </div>
    </section>

    <div class="grid" id="mainGrid" style="display:none;">
      <section class="card">
        <h2>📱 Bağlı Sosyal Hesaplar</h2>
        <div id="accList" class="muted">Yükleniyor…</div>
      </section>
      <section class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <h2 style="margin:0;">📅 Yayın Takvimi &amp; Onay Kuyruğu</h2>
          <button class="sec" onclick="loadState()">🔄 Yenile</button>
        </div>
        <div id="pubList" class="muted">Yükleniyor…</div>
      </section>
    </div>
  </div>
<script>
async function login(){
  const key=document.getElementById('keyInput').value.trim();
  const r=await fetch('/api/v1/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key})});
  const d=await r.json();
  if(r.ok){document.getElementById('authMsg').textContent='✓ Oturum açıldı';loadState();}
  else{document.getElementById('authMsg').textContent='⚠ '+(d.error||'Anahtar geçersiz');}
}
async function loadState(){
  const r=await fetch('/api/v1/calendar');
  if(!r.ok)return;
  const d=await r.json();
  document.getElementById('authBox').style.display='none';
  document.getElementById('mainGrid').style.display='grid';
  document.getElementById('accList').innerHTML=(d.accounts||[]).map(a=>
    `<div class="row"><strong>@${a.handle}</strong> <span class="st">${a.platform}</span><div class="muted">${a.active_provider} · ${a.status}${a.login_flow?' ('+a.login_flow+')':''}</div></div>`
  ).join('')||'Hesap yok';
  document.getElementById('pubList').innerHTML=(d.publications||[]).map(p=>
    `<div class="row"><div style="display:flex;justify-content:space-between;gap:8px;"><strong>@${p.handle} · ${p.kind}</strong><span class="st ${p.state}">${p.state}</span></div><div style="margin:6px 0;">${(p.caption||'').slice(0,180)}</div><div class="muted">${new Date(p.scheduled_at_utc*1000).toLocaleString('tr-TR')} (${p.scheduled_timezone})</div></div>`
  ).join('')||'Henüz planlanmış gönderi yok.';
}
loadState();
</script>
</body>
</html>
"""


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
        server_version = "SYNAXSocialStudio/1.0"

        def log_message(self, fmt, *args):
            return

        def _send(self, code: int, body: bytes | dict, content_type: str = "application/json; charset=utf-8", cookie: str | None = None):
            raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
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

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/health":
                return self._send(200, {"status": "ok", "service": "synax-social-studio", "phase": 1})
            if path == "/":
                return self._send(200, DASHBOARD_HTML.encode("utf-8"), "text/html; charset=utf-8")
            if path.startswith("/m/"):
                token = path[3:].strip("/")
                try:
                    file_path, mime = app.resolve_signed_media(token)
                    return self._send(200, file_path.read_bytes(), mime)
                except Exception as exc:
                    return self._send(403, {"error": str(exc)})
            if not self._is_authed():
                return self._send(401, {"error": "Oturum gerekli."})
            if path == "/api/v1/calendar":
                return self._send(200, app.calendar_overview(owner))
            if path == "/api/v1/accounts":
                return self._send(200, {"accounts": app.list_accounts(owner)})
            return self._send(404, {"error": "Bulunamadı."})

        def do_POST(self):
            path = urlsplit(self.path).path
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > 2 * 1024 * 1024:
                    return self._send(413, {"error": "İstek boyutu geçersiz."})
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("JSON nesnesi gerekli.")
            except Exception:
                return self._send(400, {"error": "Geçerli JSON gerekli."})

            if path == "/api/v1/auth/login":
                cand = str(data.get("key", ""))
                if cand and hmac.compare_digest(cand, access_key):
                    return self._send(
                        200,
                        {"ok": True, "workspace_id": owner.workspace_id},
                        cookie=f"synax_social={access_key}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800",
                    )
                return self._send(401, {"error": "Erişim anahtarı geçersiz."})

            if not self._is_authed():
                return self._send(401, {"error": "Oturum gerekli."})

            try:
                if path == "/api/v1/publications/approve":
                    return self._send(200, app.approve_publication(
                        owner,
                        scheduled_publication_id=data["scheduled_publication_id"],
                        expected_content_sha256=data["expected_content_sha256"],
                        scheduled_at_iso=data.get("scheduled_at_iso"),
                        note=str(data.get("note", "")),
                    ))
                if path == "/api/v1/publications/cancel":
                    return self._send(200, app.cancel_publication(owner, scheduled_publication_id=data["scheduled_publication_id"]))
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

    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(app, owner, access_key))
    print(f"SYNAX Social Studio listening on http://{args.host}:{args.port} (public: {args.public_base_url})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
