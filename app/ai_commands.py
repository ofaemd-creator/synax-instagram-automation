"""AI commands use the production domain services, with scoped approval and receipts."""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone

from app.services import ActorContext


class AICommands:
    def __init__(self, app):
        self.app = app
        with app.db.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS ai_command_receipts(
                workspace_id TEXT NOT NULL, request_key TEXT NOT NULL,
                content_hash TEXT NOT NULL, result_json TEXT, created REAL NOT NULL,
                PRIMARY KEY(workspace_id,request_key))""")

    @staticmethod
    def require(actor, scope):
        if actor.actor_type != "mcp_client" or not actor.client_id or scope not in actor.permission_scopes:
            raise PermissionError("Bu istemci için gerekli araç yetkisi verilmemiş: " + scope)

    def create_post(self, actor: ActorContext, *, request_key, handle, caption, media_asset_ids,
                    kind="photo", action="draft", scheduled_at="", title=""):
        self.require(actor,"social:draft")
        if action not in ("draft","schedule","publish_now"):
            raise ValueError("action draft, schedule veya publish_now olmalı.")
        if action != "draft":
            self.require(actor,"social:publish")
        if not isinstance(request_key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,100}",request_key):
            raise ValueError("İstek için 16–100 karakterli benzersiz request_key gerekli; yeniden denemede aynısını kullanın.")
        matches = [a for a in self.app.list_accounts(actor)
                   if a["platform"]=="instagram" and a["handle"].lstrip("@").casefold()==handle.lstrip("@").casefold()]
        if len(matches) != 1:
            raise ValueError("Tek bir Instagram hesabı seçilemedi; list_accounts ile hedefi doğrulayın.")
        account = matches[0]
        if action != "draft" and (account["status"]!="connected" or account.get("health_status")!="healthy"):
            raise ValueError("Hedef Instagram hesabının bağlantısı doğrulanmış değil.")
        if action=="schedule" and not scheduled_at:
            raise ValueError("Zamanlama için saat dilimi içeren scheduled_at gerekli.")
        if action=="publish_now" and scheduled_at:
            raise ValueError("Hemen yayında scheduled_at göndermeyin.")
        payload = {"account":account["id"],"caption":caption,"media":media_asset_ids,
                   "kind":kind,"action":action,"scheduled_at":scheduled_at,"title":title}
        digest = hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        with self.app.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_command_receipts WHERE workspace_id=? AND request_key=?",
                             (actor.workspace_id,request_key)).fetchone()
            if row:
                if row["content_hash"]!=digest:
                    raise ValueError("Aynı request_key farklı içerikle kullanılamaz.")
                if row["result_json"]:
                    return {**json.loads(row["result_json"]),"replayed":True}
                return {"state":"command_in_progress","request_key":request_key,
                        "message":"İlk işlem sürüyor veya yarım kaldı; yeni anahtarla tekrar yayımlamayın."}
            db.execute("INSERT INTO ai_command_receipts VALUES(?,?,?,?,?)",
                       (actor.workspace_id,request_key,digest,None,time.time()))
        effective = scheduled_at or datetime.fromtimestamp(
            time.time()+(20 if action=="publish_now" else 3600),timezone.utc).isoformat()
        draft = None
        try:
            draft = self.app.create_draft(actor,social_account_id=account["id"],caption=caption,
                kind=kind,media_asset_ids=media_asset_ids,scheduled_at_iso=effective,title=title)
            result = dict(draft)
            if action != "draft":
                result.update(self.app.approve_publication(actor,
                    scheduled_publication_id=draft["scheduled_publication_id"],
                    expected_content_sha256=draft["content_sha256"],
                    note="AI istemcisindeki açık yayın talimatı; client_id="+actor.client_id))
                result["message"]="Yayın kuyruğuna alındı. Yayımlandığını söylemeden get_publication_status ile uzaktaki sonucu doğrulayın."
            else:
                result["message"]="Taslak kaydedildi; yayın başlatılmadı."
        except Exception:
            result = {"state":"command_failed","request_key":request_key,
                      "scheduled_publication_id":draft["scheduled_publication_id"] if draft else None,
                      "message":"İşlem tamamlanamadı. Oluşmuş taslağı ve kuyruğu kontrol edin; kör tekrar yapmayın."}
            with self.app.db.connect() as db:
                db.execute("UPDATE ai_command_receipts SET result_json=? WHERE workspace_id=? AND request_key=?",
                           (json.dumps(result),actor.workspace_id,request_key))
            raise
        with self.app.db.connect() as db:
            db.execute("UPDATE ai_command_receipts SET result_json=? WHERE workspace_id=? AND request_key=?",
                       (json.dumps(result),actor.workspace_id,request_key))
        return result

    def get_status(self, actor, publication_id):
        self.require(actor,"social:read")
        posts = self.app.calendar_overview(actor)["publications"]
        found = next((p for p in posts if p["id"]==publication_id),None)
        if not found:
            raise ValueError("Gönderi bu çalışma alanında bulunamadı.")
        return found
