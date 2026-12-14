"""Modular domain services for SYNAX Social Studio (Phase 1).

Enforces:
- Strict workspace_id authorization (never trusts client workspace_id without membership)
- Content SHA-256 hash binding on Approvals & automatic approval revocation on edits
- Lease + heartbeat + fencing_token atomic worker claim
- Zero blind mutation retries (uncertain + ProviderCheckpoint reconciliation)
- Stale schedule (>60m) guard & cancel-vs-worker race auditing
- Idempotent Metricool import preserving PUBLISHED records
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from app.autopilot import build_weekly_schedule_slots, get_brand_preset, render_instagram_card_jpeg
from app.crypto import decrypt_secret, encrypt_secret, sign_media_token, verify_media_token
from app.db import Database
from app.manychat import compose_dm_payload, match_keyword, send_instagram_private_reply, verify_meta_webhook_signature
from app.instagram_oauth import verify_unified_account
from app.oauth_catalog import (
    PLATFORMS,
    build_authorize_url,
    catalog_public_dict,
    discover_meta_accounts,
    exchange_meta_long_lived_token,
    exchange_oauth_code,
    generate_pkce_pair,
)
from app.providers.meta_instagram import (
    MetaInstagramAdapter,
    ProviderAuthRevoked,
    ProviderQuotaExceeded,
    ProviderRejected,
    ProviderUncertain,
)
from app.storage import LocalDiskStorage, MAX_IMAGE_BYTES, detect_magic_type, read_image_dimensions


@dataclass(frozen=True)
class ActorContext:
    user_id: str
    workspace_id: str
    role: str
    actor_type: str = "user"  # user | worker | mcp_client | system
    permission_scopes: frozenset[str] = frozenset()
    client_id: str = ""


def parse_tz_iso(value: str) -> tuple[float, str]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Saat dilimi içeren ISO-8601 tarih gerekli (ör. 2026-12-20T18:00:00+03:00).")
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Tarih saat dilimi içermelidir.")
    tz_name = str(dt.tzinfo)
    return dt.astimezone(timezone.utc).timestamp(), tz_name


def compute_content_sha256(kind: str, caption: str, metadata: dict, media_hashes: list[str]) -> str:
    canonical = json.dumps(
        {"kind": kind, "caption": caption, "metadata": metadata, "media": media_hashes},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SocialStudioApp:
    """Modular monolith facade coordinating identity, accounts, content, scheduling, delivery & ops."""

    def __init__(
        self,
        *,
        db: Database,
        storage: LocalDiskStorage,
        master_key: bytes,
        public_base_url: str = "https://social.synaxcode.com",
    ) -> None:
        self.db = db
        self.storage = storage
        self.master_key = master_key
        self.public_base_url = public_base_url.rstrip("/")

    # ── identity & bootstrap ────────────────────────────────────────────────
    def bootstrap_owner(
        self,
        *,
        workspace_slug: str = "acilyandal",
        workspace_name: str = "AcilYandal Social Studio",
        owner_email: str = "dev@synaxcode.com",
        owner_name: str = "Dr. Ömer Faruk Aydın",
    ) -> ActorContext:
        now = time.time()
        with self.db.connect() as conn:
            ws = conn.execute("SELECT id FROM workspaces WHERE slug=?", (workspace_slug,)).fetchone()
            ws_id = ws["id"] if ws else str(uuid.uuid4())
            if not ws:
                conn.execute(
                    "INSERT INTO workspaces(id,slug,name,plan_tier,default_timezone,created_at) VALUES(?,?,?,?,?,?)",
                    (ws_id, workspace_slug, workspace_name, "personal", "Europe/Istanbul", now),
                )
            u = conn.execute("SELECT id FROM users WHERE email=?", (owner_email,)).fetchone()
            u_id = u["id"] if u else str(uuid.uuid4())
            if not u:
                conn.execute(
                    "INSERT INTO users(id,email,display_name,is_active,created_at) VALUES(?,?,?,?,?)",
                    (u_id, owner_email, owner_name, 1, now),
                )
            conn.execute(
                "INSERT OR IGNORE INTO memberships(id,workspace_id,user_id,role,scopes_json,created_at) VALUES(?,?,?,?,?,?)",
                (str(uuid.uuid4()), ws_id, u_id, "owner", '["*"]', now),
            )
            # Default @acilyandal Instagram account slot (disconnected until OAuth)
            acc = conn.execute(
                "SELECT id FROM social_accounts WHERE workspace_id=? AND platform='instagram' AND handle='acilyandal'",
                (ws_id,),
            ).fetchone()
            if not acc:
                conn.execute(
                    """INSERT INTO social_accounts
                       (id,workspace_id,platform,external_account_id,handle,display_name,account_type,active_provider,status,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), ws_id, "instagram", "", "acilyandal", "@acilyandal",
                     "professional", "meta_instagram", "disconnected", now, now),
                )
        return ActorContext(user_id=u_id, workspace_id=ws_id, role="owner", actor_type="user")

    def authorize_actor(self, user_id: str, workspace_id: str, required_roles: tuple[str, ...] = ("owner", "editor", "approver", "viewer")) -> ActorContext:
        with self.db.connect() as conn:
            row = conn.execute(
                """SELECT m.role FROM memberships m
                   JOIN users u ON u.id = m.user_id
                   WHERE m.user_id=? AND m.workspace_id=? AND u.is_active=1""",
                (user_id, workspace_id),
            ).fetchone()
            if not row or row["role"] not in required_roles:
                raise PermissionError("Bu çalışma alanında işlem yetkiniz yok.")
            return ActorContext(user_id=user_id, workspace_id=workspace_id, role=row["role"])

    @staticmethod
    def _audit(conn, workspace_id: str, actor_type: str, actor_id: str, entity_type: str, entity_id: str, action: str, detail: dict | None = None) -> None:
        conn.execute(
            """INSERT INTO audit_events(workspace_id,actor_type,actor_id,entity_type,entity_id,action,detail_json,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (workspace_id, actor_type, actor_id, entity_type, entity_id, action, json.dumps(detail or {}, ensure_ascii=False), time.time()),
        )

    @staticmethod
    def _outbox(conn, workspace_id: str, topic: str, payload: dict) -> None:
        now = time.time()
        conn.execute(
            "INSERT INTO outbox_events(workspace_id,topic,payload_json,available_at,created_at) VALUES(?,?,?,?,?)",
            (workspace_id, topic, json.dumps(payload, ensure_ascii=False), now, now),
        )

    # ── accounts & encrypted OAuth ──────────────────────────────────────────
    def list_accounts(self, actor: ActorContext) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT sa.id, sa.workspace_id, sa.platform, sa.external_account_id, sa.handle,
                          sa.display_name, sa.account_type, sa.active_provider, sa.status,
                          oc.login_flow, oc.graph_host, oc.health_status, oc.expires_at
                   FROM social_accounts sa
                   LEFT JOIN oauth_connections oc ON oc.social_account_id = sa.id AND oc.revoked_at IS NULL
                   WHERE sa.workspace_id=? ORDER BY sa.platform, sa.handle""",
                (actor.workspace_id,),
            ).fetchall()
            # NEVER return access_token_enc or refresh_token_enc
            return [dict(r) for r in rows]

    def connect_instagram_oauth(
        self,
        actor: ActorContext,
        *,
        social_account_id: str,
        external_account_id: str,
        access_token: str,
        login_flow: str = "instagram_login",
        scopes_granted: str = "instagram_business_basic,instagram_business_content_publish",
        expires_in_sec: int = 5184000,
    ) -> dict:
        if actor.role not in ("owner", "approver"):
            raise PermissionError("Hesap bağlantısı yalnızca sahip/onaylayıcı yetkisindedir.")
        if login_flow not in ("instagram_login", "facebook_login", "unified_login"):
            raise ValueError("Geçersiz Instagram giriş akışı.")
        graph_host = "graph.instagram.com" if login_flow == "instagram_login" else "graph.facebook.com"
        now = time.time()
        with self.db.connect() as conn:
            acc = conn.execute(
                "SELECT id, platform FROM social_accounts WHERE id=? AND workspace_id=?",
                (social_account_id, actor.workspace_id),
            ).fetchone()
            if not acc or acc["platform"] != "instagram":
                raise ValueError("Instagram hesabı bu çalışma alanında bulunamadı.")
            aad = f"{actor.workspace_id}:{social_account_id}"
            enc = encrypt_secret(access_token, self.master_key, aad=aad, key_version="v1")
            conn.execute("UPDATE oauth_connections SET revoked_at=? WHERE social_account_id=? AND revoked_at IS NULL", (now, social_account_id))
            conn_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO oauth_connections
                   (id,workspace_id,social_account_id,login_flow,graph_host,scopes_granted,access_token_enc,key_version,expires_at,health_status,last_checked_at,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (conn_id, actor.workspace_id, social_account_id, login_flow, graph_host, scopes_granted,
                 enc, "v1", now + expires_in_sec, "healthy", now, now, now),
            )
            conn.execute(
                "UPDATE social_accounts SET external_account_id=?, active_provider='meta_instagram', status='connected', updated_at=? WHERE id=?",
                (str(external_account_id).strip(), now, social_account_id),
            )
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "social_account", social_account_id,
                        "oauth_connected", {"login_flow": login_flow, "graph_host": graph_host})
        return {"connection_id": conn_id, "login_flow": login_flow, "graph_host": graph_host, "health_status": "healthy"}

    # ── media assets & signed HTTPS URLs ────────────────────────────────────
    def upload_media(self, actor: ActorContext, *, filename: str, data: bytes, attribution: str = "") -> dict:
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Dosya boyutu 15 MB sınırını aşıyor.")
        magic, mime = detect_magic_type(data)
        w, h = read_image_dimensions(data, magic)
        sha = self.storage.sha256_bytes(data)
        now = time.time()
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM media_assets WHERE workspace_id=? AND sha256=?",
                (actor.workspace_id, sha),
            ).fetchone()
            if existing:
                return dict(existing)
            asset_id = str(uuid.uuid4())
            key = self.storage.put_bytes(actor.workspace_id, asset_id, filename, data)
            derived: dict[str, str] = {}
            if magic in ("png", "webp", "jpeg"):
                jpg_key, _ = self.storage.ensure_instagram_jpeg(actor.workspace_id, asset_id, key)
                derived["instagram_jpeg"] = jpg_key
            conn.execute(
                """INSERT INTO media_assets
                   (id,workspace_id,storage_key,original_filename,mime_type,detected_magic_type,byte_size,width,height,sha256,derived_variants_json,attribution_license,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (asset_id, actor.workspace_id, key, Path(filename).name, mime, magic, len(data), w, h, sha,
                 json.dumps(derived), attribution, now),
            )
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "media_asset", asset_id,
                        "media_uploaded", {"magic": magic, "bytes": len(data)})
            return dict(conn.execute("SELECT * FROM media_assets WHERE id=?", (asset_id,)).fetchone())

    def resolve_signed_media(self, token: str) -> tuple[Path, str]:
        payload = verify_media_token(token, self.master_key)
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT storage_key, derived_variants_json, mime_type FROM media_assets WHERE id=? AND workspace_id=?",
                (payload["aid"], payload["ws"]),
            ).fetchone()
            if not row:
                raise FileNotFoundError("Medya bulunamadı.")
            derived = json.loads(row["derived_variants_json"] or "{}")
            var = payload.get("var", "instagram_jpeg")
            if var in derived:
                return self.storage.get_path(derived[var]), "image/jpeg"
            return self.storage.get_path(row["storage_key"]), row["mime_type"]

    # ── content, variants, approval & scheduling ────────────────────────────
    def create_draft(
        self,
        actor: ActorContext,
        *,
        social_account_id: str,
        caption: str,
        kind: str = "photo",
        media_asset_ids: list[str],
        scheduled_at_iso: str,
        platform_metadata: dict | None = None,
        title: str = "",
    ) -> dict:
        if len(caption) > 2200:
            raise ValueError("Açıklama en fazla 2200 karakter olabilir.")
        if kind not in ("photo", "carousel", "reel", "story", "short", "video"):
            raise ValueError("Desteklenmeyen gönderi türü.")
        if not media_asset_ids:
            raise ValueError("En az bir medya varlığı gerekli.")
        sched_utc, sched_tz = parse_tz_iso(scheduled_at_iso)
        now = time.time()
        meta = platform_metadata or {}

        with self.db.connect() as conn:
            acc = conn.execute(
                "SELECT id, platform FROM social_accounts WHERE id=? AND workspace_id=?",
                (social_account_id, actor.workspace_id),
            ).fetchone()
            if not acc:
                raise PermissionError("Hedef sosyal hesap bu çalışma alanında bulunamadı.")
            media_hashes: list[str] = []
            for aid in media_asset_ids:
                m = conn.execute("SELECT sha256 FROM media_assets WHERE id=? AND workspace_id=?", (aid, actor.workspace_id)).fetchone()
                if not m:
                    raise PermissionError(f"Medya bu çalışma alanına ait değil: {aid}")
                media_hashes.append(m["sha256"])

            c_hash = compute_content_sha256(kind, caption, meta, media_hashes)
            ci_id = str(uuid.uuid4())
            pv_id = str(uuid.uuid4())
            sp_id = str(uuid.uuid4())
            idem = hashlib.sha256(f"{actor.workspace_id}:{social_account_id}:{pv_id}:1:{int(sched_utc)}".encode()).hexdigest()

            conn.execute(
                """INSERT INTO content_items(id,workspace_id,title,source_system,source_ownership_status,created_by_user_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (ci_id, actor.workspace_id, title or caption[:60], "mcp" if actor.actor_type == "mcp_client" else "manual",
                 "native", actor.user_id, now, now),
            )
            conn.execute(
                """INSERT INTO post_variants(id,workspace_id,content_item_id,platform,kind,caption,platform_metadata_json,media_order_json,version,content_sha256,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pv_id, actor.workspace_id, ci_id, acc["platform"], kind, caption, json.dumps(meta, ensure_ascii=False),
                 json.dumps(media_asset_ids), 1, c_hash, now, now),
            )
            conn.execute(
                """INSERT INTO scheduled_publications
                   (id,workspace_id,post_variant_id,social_account_id,scheduled_at_utc,scheduled_timezone,state,idempotency_key,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (sp_id, actor.workspace_id, pv_id, social_account_id, sched_utc, sched_tz, "draft", idem, now, now),
            )
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "scheduled_publication", sp_id, "draft_created", {"kind": kind})
        return {
            "content_item_id": ci_id,
            "post_variant_id": pv_id,
            "scheduled_publication_id": sp_id,
            "content_sha256": c_hash,
            "state": "draft",
        }

    def update_variant_caption(self, actor: ActorContext, *, post_variant_id: str, new_caption: str) -> dict:
        """Editing an approved/scheduled variant automatically revokes approval and moves publication back to draft."""
        now = time.time()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            pv = conn.execute("SELECT * FROM post_variants WHERE id=? AND workspace_id=?", (post_variant_id, actor.workspace_id)).fetchone()
            if not pv:
                raise PermissionError("Varyant bu çalışma alanında bulunamadı.")
            media_ids = json.loads(pv["media_order_json"])
            media_hashes = [
                conn.execute("SELECT sha256 FROM media_assets WHERE id=?", (aid,)).fetchone()["sha256"]
                for aid in media_ids
            ]
            new_ver = int(pv["version"]) + 1
            new_hash = compute_content_sha256(pv["kind"], new_caption, json.loads(pv["platform_metadata_json"]), media_hashes)
            conn.execute(
                "UPDATE post_variants SET caption=?, version=?, content_sha256=?, updated_at=? WHERE id=?",
                (new_caption, new_ver, new_hash, now, post_variant_id),
            )
            # Invalidate any active approval / scheduled publication
            conn.execute(
                "UPDATE approvals SET decision='revoked' WHERE post_variant_id=? AND workspace_id=? AND decision='approved'",
                (post_variant_id, actor.workspace_id),
            )
            conn.execute(
                """UPDATE scheduled_publications
                   SET state='draft', approval_id=NULL, approved_content_sha256='', updated_at=?
                   WHERE post_variant_id=? AND workspace_id=? AND state IN ('awaiting_approval', 'scheduled')""",
                (now, post_variant_id, actor.workspace_id),
            )
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "post_variant", post_variant_id,
                        "variant_edited_approval_invalidated", {"new_version": new_ver})
        return {"post_variant_id": post_variant_id, "version": new_ver, "content_sha256": new_hash, "state": "draft"}

    def approve_publication(
        self,
        actor: ActorContext,
        *,
        scheduled_publication_id: str,
        expected_content_sha256: str,
        scheduled_at_iso: str | None = None,
        note: str = "",
        now_override: float | None = None,
    ) -> dict:
        ai_publish_allowed = (
            actor.actor_type == "mcp_client" and bool(actor.client_id)
            and "social:publish" in actor.permission_scopes
        )
        if (actor.actor_type == "mcp_client" and not ai_publish_allowed) or actor.role not in ("owner", "approver"):
            raise PermissionError("Yayın onayı yalnızca yetkili insan kullanıcı tarafından web arayüzünde verilebilir.")
        now = time.time() if now_override is None else now_override
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            sp = conn.execute(
                "SELECT * FROM scheduled_publications WHERE id=? AND workspace_id=?",
                (scheduled_publication_id, actor.workspace_id),
            ).fetchone()
            if not sp:
                raise PermissionError("Yayın kaydı bu çalışma alanında bulunamadı.")
            if sp["state"] not in ("draft", "awaiting_approval", "failed"):
                raise ValueError(f"Bu durumda onay verilemez: {sp['state']}")
            pv = conn.execute("SELECT * FROM post_variants WHERE id=?", (sp["post_variant_id"],)).fetchone()
            ci = conn.execute("SELECT * FROM content_items WHERE id=?", (pv["content_item_id"],)).fetchone()
            if ci["source_ownership_status"] == "external_active":
                raise ValueError("Kaynak sistemde (Metricool) aktif görünen içerik onaylanamaz; önce dış temizlik doğrulayın.")
            if pv["content_sha256"] != expected_content_sha256:
                raise ValueError("İçerik onay öncesinde değişmiş (content_sha256 uyuşmuyor); sayfayı yenileyip tekrar inceleyin.")

            sched_utc = sp["scheduled_at_utc"]
            sched_tz = sp["scheduled_timezone"]
            if scheduled_at_iso:
                sched_utc, sched_tz = parse_tz_iso(scheduled_at_iso)
            if sched_utc <= now:
                raise ValueError("Geçmiş tarih onaylanamaz; ileri bir yayın saati seçin.")

            oc = conn.execute(
                "SELECT id FROM oauth_connections WHERE social_account_id=? AND revoked_at IS NULL AND health_status='healthy'",
                (sp["social_account_id"],),
            ).fetchone()
            if not oc:
                raise ValueError("Hedef sosyal hesap için sağlıklı OAuth bağlantısı bulunamadı.")

            apr_id = str(uuid.uuid4())
            idem = hashlib.sha256(
                f"{actor.workspace_id}:{sp['social_account_id']}:{pv['id']}:{pv['version']}:{int(sched_utc)}".encode()
            ).hexdigest()
            conn.execute(
                """INSERT INTO approvals
                   (id,workspace_id,post_variant_id,approved_version,approved_content_sha256,approved_social_account_id,approved_scheduled_at_utc,approved_by_user_id,decision,note,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (apr_id, actor.workspace_id, pv["id"], pv["version"], pv["content_sha256"],
                 sp["social_account_id"], sched_utc, actor.user_id, "approved", note, now),
            )
            conn.execute(
                """UPDATE scheduled_publications
                   SET state='scheduled', approval_id=?, approved_content_sha256=?, scheduled_at_utc=?,
                       scheduled_timezone=?, idempotency_key=?, cancel_requested_at=NULL, last_error_code=NULL, last_error_message=NULL, updated_at=?
                   WHERE id=?""",
                (apr_id, pv["content_sha256"], sched_utc, sched_tz, idem, now, scheduled_publication_id),
            )
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "scheduled_publication", scheduled_publication_id,
                        "approved_and_scheduled", {"approval_id": apr_id, "scheduled_at_utc": sched_utc})
        return {"scheduled_publication_id": scheduled_publication_id, "approval_id": apr_id, "state": "scheduled"}

    def cancel_publication(self, actor: ActorContext, *, scheduled_publication_id: str) -> dict:
        now = time.time()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            sp = conn.execute(
                "SELECT * FROM scheduled_publications WHERE id=? AND workspace_id=?",
                (scheduled_publication_id, actor.workspace_id),
            ).fetchone()
            if not sp:
                raise PermissionError("Yayın kaydı bu çalışma alanında bulunamadı.")
            if sp["state"] in ("draft", "awaiting_approval", "scheduled"):
                conn.execute(
                    "UPDATE scheduled_publications SET state='cancelled', cancel_requested_at=?, updated_at=? WHERE id=?",
                    (now, now, scheduled_publication_id),
                )
                self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "scheduled_publication",
                            scheduled_publication_id, "cancelled_before_claim", {})
                return {"state": "cancelled", "race": "cancelled_before_claim"}
            if sp["state"] in ("preparing", "publishing"):
                conn.execute(
                    "UPDATE scheduled_publications SET cancel_requested_at=?, updated_at=? WHERE id=?",
                    (now, now, scheduled_publication_id),
                )
                self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "scheduled_publication",
                            scheduled_publication_id, "cancel_requested_during_delivery", {"state": sp["state"]})
                return {"state": sp["state"], "race": "cancel_requested_in_flight"}
            raise ValueError(f"Bu durumda iptal edilemez: {sp['state']}")

    # ── idempotent Metricool import ─────────────────────────────────────────
    def import_metricool_snapshot(self, actor: ActorContext, *, document: dict, brand_id: str, social_account_id: str) -> dict:
        inserted = 0
        skipped = 0
        now = time.time()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            acc = conn.execute(
                "SELECT id, platform FROM social_accounts WHERE id=? AND workspace_id=?",
                (social_account_id, actor.workspace_id),
            ).fetchone()
            if not acc:
                raise PermissionError("Hedef sosyal hesap bu çalışma alanında bulunamadı.")
            for item in document.get("data", []):
                ig_provs = [p for p in item.get("providers", []) if p.get("network") == "instagram"]
                if not ig_provs:
                    continue
                src_key = f"metricool:{brand_id}:{item.get('uuid') or item['id']}:instagram"
                if conn.execute(
                    "SELECT 1 FROM content_items WHERE workspace_id=? AND source_external_key=?",
                    (actor.workspace_id, src_key),
                ).fetchone():
                    skipped += 1
                    continue
                is_pub = ig_provs[0].get("status") == "PUBLISHED"
                ownership = "external_published" if is_pub else "external_active"
                state = "published" if is_pub else "external_active"
                pdate = item["publicationDate"]
                dt = datetime.fromisoformat(pdate["dateTime"])
                tz_name = pdate.get("timezone", "Europe/Istanbul")
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=ZoneInfo(tz_name))
                sched_utc = dt.astimezone(timezone.utc).timestamp()
                caption = str(item.get("text", ""))
                media_list = item.get("media", [])
                kind = "carousel" if len(media_list) > 1 else "photo"
                c_hash = compute_content_sha256(kind, caption, {"imported_media_urls": media_list}, [])
                ci_id, pv_id, sp_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
                idem = hashlib.sha256(f"{actor.workspace_id}:{src_key}".encode()).hexdigest()

                conn.execute(
                    """INSERT INTO content_items(id,workspace_id,title,source_system,source_external_key,source_ownership_status,created_by_user_id,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (ci_id, actor.workspace_id, caption[:60], "metricool", src_key, ownership, actor.user_id, now, now),
                )
                conn.execute(
                    """INSERT INTO post_variants(id,workspace_id,content_item_id,platform,kind,caption,platform_metadata_json,media_order_json,version,content_sha256,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (pv_id, actor.workspace_id, ci_id, "instagram", kind, caption,
                     json.dumps({"imported_media_urls": media_list}, ensure_ascii=False), "[]", 1, c_hash, now, now),
                )
                conn.execute(
                    """INSERT INTO scheduled_publications
                       (id,workspace_id,post_variant_id,social_account_id,scheduled_at_utc,scheduled_timezone,state,idempotency_key,remote_permalink,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (sp_id, actor.workspace_id, pv_id, social_account_id, sched_utc, tz_name, state, idem,
                     ig_provs[0].get("publicUrl"), now, now),
                )
                self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "content_item", ci_id,
                            "metricool_imported", {"source_key": src_key, "state": state})
                inserted += 1
        return {"inserted": inserted, "skipped": skipped}

    # ── worker claim, lease, fencing_token & delivery ───────────────────────
    def claim_next_due(self, worker_id: str, *, now_override: float | None = None, lease_sec: int = 120) -> dict | None:
        now = time.time() if now_override is None else now_override
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT * FROM scheduled_publications
                   WHERE state='scheduled' AND scheduled_at_utc <= ?
                     AND (lease_expires_at IS NULL OR lease_expires_at < ?)
                   ORDER BY scheduled_at_utc ASC LIMIT 1""",
                (now, now),
            ).fetchone()
            if not row:
                return None
            new_fence = int(row["fencing_token"]) + 1
            conn.execute(
                """UPDATE scheduled_publications
                   SET state='preparing', lease_owner=?, lease_expires_at=?, fencing_token=?, updated_at=?
                   WHERE id=? AND state='scheduled'""",
                (worker_id, now + lease_sec, new_fence, now, row["id"]),
            )
            attempt_no = conn.execute(
                "SELECT COALESCE(MAX(attempt_no), 0) + 1 AS n FROM delivery_attempts WHERE scheduled_publication_id=?",
                (row["id"],),
            ).fetchone()["n"]
            att_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO delivery_attempts(id,workspace_id,scheduled_publication_id,attempt_no,worker_id,fencing_token,started_at,outcome)
                   VALUES(?,?,?,?,?,?,?,'running')""",
                (att_id, row["workspace_id"], row["id"], attempt_no, worker_id, new_fence, now),
            )
            self._audit(conn, row["workspace_id"], "worker", worker_id, "scheduled_publication", row["id"],
                        "claimed_for_delivery", {"attempt_no": attempt_no, "fencing_token": new_fence})
            claimed = dict(conn.execute("SELECT * FROM scheduled_publications WHERE id=?", (row["id"],)).fetchone())
            claimed["_attempt_id"] = att_id
            return claimed

    def recover_expired_leases(self, *, now_override: float | None = None) -> int:
        """Crash recovery: NEVER blindly re-publish an expired publishing/checkpointed job -> move to uncertain."""
        now = time.time() if now_override is None else now_override
        recovered = 0
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """SELECT * FROM scheduled_publications
                   WHERE state IN ('preparing', 'publishing') AND lease_expires_at IS NOT NULL AND lease_expires_at < ?""",
                (now,),
            ).fetchall()
            for r in rows:
                has_cp = conn.execute(
                    "SELECT 1 FROM provider_checkpoints WHERE scheduled_publication_id=? LIMIT 1", (r["id"],)
                ).fetchone()
                new_state = "uncertain" if (r["state"] == "publishing" or has_cp) else "failed"
                err_code = "worker_crash_uncertain" if new_state == "uncertain" else "worker_crash_before_mutation"
                conn.execute(
                    """UPDATE scheduled_publications
                       SET state=?, lease_owner=NULL, lease_expires_at=NULL, last_error_code=?, last_error_message=?, updated_at=?
                       WHERE id=?""",
                    (new_state, err_code, "Worker süreci kilit süresi dolmadan kapandı; sonuç kontrol edilmeli.", now, r["id"]),
                )
                if new_state == "uncertain":
                    self._outbox(conn, r["workspace_id"], "reconcile_uncertain", {"scheduled_publication_id": r["id"]})
                self._audit(conn, r["workspace_id"], "system", "watchdog", "scheduled_publication", r["id"],
                            "lease_expired_recovered", {"new_state": new_state})
                recovered += 1
        return recovered

    def deliver_claimed(
        self,
        claimed: dict,
        *,
        worker_id: str,
        adapter_factory: Callable[..., MetaInstagramAdapter] | None = None,
        now_override: float | None = None,
    ) -> dict:
        now = time.time() if now_override is None else now_override
        sp_id = claimed["id"]
        ws_id = claimed["workspace_id"]
        att_id = claimed["_attempt_id"]
        fence = int(claimed["fencing_token"])

        def _finish(state: str, outcome: str, *, err_code: str | None = None, err_msg: str | None = None,
                    remote_id: str | None = None, permalink: str | None = None, http_status: int | None = None) -> dict:
            t_end = time.time()
            with self.db.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """UPDATE scheduled_publications
                       SET state=?, lease_owner=NULL, lease_expires_at=NULL, remote_post_id=COALESCE(?,remote_post_id),
                           remote_permalink=COALESCE(?,remote_permalink), last_error_code=?, last_error_message=?, updated_at=?
                       WHERE id=? AND fencing_token=?""",
                    (state, remote_id, permalink, err_code, err_msg, t_end, sp_id, fence),
                )
                conn.execute(
                    "UPDATE delivery_attempts SET finished_at=?, outcome=?, http_status=?, error_class=?, error_summary=? WHERE id=?",
                    (t_end, outcome, http_status, err_code, err_msg, att_id),
                )
                if state in ("uncertain", "needs_user_action"):
                    self._outbox(conn, ws_id, "notify_user", {"scheduled_publication_id": sp_id, "state": state, "code": err_code})
                self._audit(conn, ws_id, "worker", worker_id, "scheduled_publication", sp_id, f"delivery_{state}",
                            {"code": err_code, "remote_post_id": remote_id})
            return {"scheduled_publication_id": sp_id, "state": state, "remote_post_id": remote_id, "error_code": err_code}

        # 1. Stale schedule guard (> 60 min)
        if now - float(claimed["scheduled_at_utc"]) > 3600:
            return _finish("failed", "rejected", err_code="stale_schedule",
                           err_msg="Gönderi 60 dakikadan fazla gecikti; yeni saatle tekrar onaylayın.")

        # 2. Verify approval + content hash + cancel flag + credentials
        with self.db.connect() as conn:
            sp = conn.execute("SELECT * FROM scheduled_publications WHERE id=?", (sp_id,)).fetchone()
            if int(sp["fencing_token"]) != fence:
                return {"scheduled_publication_id": sp_id, "state": "aborted_fencing"}
            if sp["cancel_requested_at"]:
                return _finish("cancelled", "aborted", err_code="cancelled_before_publish", err_msg="Yayın öncesi iptal edildi.")
            pv = conn.execute("SELECT * FROM post_variants WHERE id=?", (sp["post_variant_id"],)).fetchone()
            if not sp["approval_id"] or pv["content_sha256"] != sp["approved_content_sha256"]:
                return _finish("failed", "rejected", err_code="approval_hash_mismatch",
                               err_msg="Onaylı içerik özeti güncel varyantla eşleşmiyor.")
            acc = conn.execute("SELECT * FROM social_accounts WHERE id=?", (sp["social_account_id"],)).fetchone()
            oc = conn.execute(
                "SELECT * FROM oauth_connections WHERE social_account_id=? AND revoked_at IS NULL ORDER BY created_at DESC LIMIT 1",
                (acc["id"],),
            ).fetchone()
            if not oc or oc["health_status"] == "revoked":
                return _finish("needs_user_action", "needs_user_action", err_code="oauth_revoked",
                               err_msg="Hesap OAuth bağlantısı geçersiz; yeniden bağlayın.")
            media_ids = json.loads(pv["media_order_json"])
            if not media_ids:
                return _finish("failed", "rejected", err_code="missing_media", err_msg="Yayınlanacak medya yok.")

        token_plain = decrypt_secret(oc["access_token_enc"], self.master_key, aad=f"{ws_id}:{acc['id']}")
        signed_tok = sign_media_token(ws_id, media_ids[0], "instagram_jpeg", self.master_key, ttl_sec=2700)
        image_https_url = f"{self.public_base_url}/m/{signed_tok}"

        adapter = (adapter_factory or MetaInstagramAdapter)(
            external_account_id=acc["external_account_id"],
            expected_handle=acc["handle"],
            access_token=token_plain,
            login_flow=oc["login_flow"],
            graph_host=oc["graph_host"],
        )

        # 3. Preflight (before state -> publishing)
        try:
            adapter.preflight()
        except ProviderAuthRevoked as e:
            with self.db.connect() as conn:
                conn.execute("UPDATE oauth_connections SET health_status='revoked', updated_at=? WHERE id=?", (time.time(), oc["id"]))
            return _finish("needs_user_action", "needs_user_action", err_code="oauth_revoked", err_msg=str(e), http_status=e.http_status)
        except ProviderQuotaExceeded as e:
            return _finish("failed", "rejected", err_code="quota_exceeded", err_msg=str(e), http_status=e.http_status)
        except ProviderRejected as e:
            return _finish("failed", "rejected", err_code=e.code, err_msg=str(e), http_status=e.http_status)
        except Exception as e:
            return _finish("failed", "rejected", err_code="preflight_error", err_msg=str(e))

        # 4. Transition preparing -> publishing with fencing_token & cancel check
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute("SELECT fencing_token, cancel_requested_at FROM scheduled_publications WHERE id=?", (sp_id,)).fetchone()
            if int(cur["fencing_token"]) != fence:
                return {"scheduled_publication_id": sp_id, "state": "aborted_fencing"}
            if cur["cancel_requested_at"]:
                return _finish("cancelled", "aborted", err_code="cancelled_before_publish", err_msg="Yayın öncesi iptal edildi.")
            conn.execute("UPDATE scheduled_publications SET state='publishing', updated_at=? WHERE id=? AND fencing_token=?",
                         (time.time(), sp_id, fence))

        def _checkpoint(cp_type: str, ext_ref: str, payload: dict) -> None:
            with self.db.connect() as conn:
                conn.execute(
                    """INSERT INTO provider_checkpoints(id,workspace_id,delivery_attempt_id,scheduled_publication_id,checkpoint_type,external_ref,payload_json,created_at)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), ws_id, att_id, sp_id, cp_type, ext_ref, json.dumps(payload), time.time()),
                )

        def _before_publish_guard() -> None:
            with self.db.connect() as conn:
                cur = conn.execute("SELECT fencing_token, cancel_requested_at FROM scheduled_publications WHERE id=?", (sp_id,)).fetchone()
                if int(cur["fencing_token"]) != fence:
                    raise RuntimeError("FENCING_LOST")
                if cur["cancel_requested_at"]:
                    raise RuntimeError("CANCELLED_BEFORE_PUBLISH")

        try:
            res = adapter.publish_photo(
                image_https_url=image_https_url,
                caption=pv["caption"],
                checkpoint_cb=_checkpoint,
                before_publish_cb=_before_publish_guard,
            )
            return _finish("published", "succeeded", remote_id=res["remote_post_id"], permalink=res["remote_permalink"], http_status=200)
        except RuntimeError as e:
            if str(e) == "CANCELLED_BEFORE_PUBLISH":
                return _finish("cancelled", "aborted", err_code="cancelled_before_publish", err_msg="Yayın mutasyonu öncesi iptal edildi.")
            if str(e) == "FENCING_LOST":
                return {"scheduled_publication_id": sp_id, "state": "aborted_fencing"}
            return _finish("uncertain", "uncertain", err_code="uncertain_runtime", err_msg=str(e))
        except ProviderAuthRevoked as e:
            with self.db.connect() as conn:
                conn.execute("UPDATE oauth_connections SET health_status='revoked', updated_at=? WHERE id=?", (time.time(), oc["id"]))
            return _finish("needs_user_action", "needs_user_action", err_code="oauth_revoked", err_msg=str(e), http_status=e.http_status)
        except ProviderQuotaExceeded as e:
            return _finish("failed", "rejected", err_code="quota_exceeded", err_msg=str(e), http_status=e.http_status)
        except ProviderRejected as e:
            return _finish("failed", "rejected", err_code=e.code, err_msg=str(e), http_status=e.http_status)
        except ProviderUncertain as e:
            return _finish("uncertain", "uncertain", err_code="post_mutation_uncertain", err_msg=str(e), http_status=e.http_status)
        except Exception as e:
            return _finish("uncertain", "uncertain", err_code="unexpected_uncertain", err_msg=str(e))

    # ── overview / read queries ─────────────────────────────────────────────
    def calendar_overview(self, actor: ActorContext) -> dict:
        with self.db.connect() as conn:
            pubs = conn.execute(
                """SELECT sp.id, sp.state, sp.scheduled_at_utc, sp.scheduled_timezone,
                          sp.remote_post_id, sp.remote_permalink, sp.last_error_code, sp.last_error_message,
                          pv.id AS post_variant_id, pv.platform, pv.kind, pv.caption, pv.version, pv.content_sha256,
                          sa.handle, ci.source_ownership_status
                   FROM scheduled_publications sp
                   JOIN post_variants pv ON pv.id = sp.post_variant_id
                   JOIN content_items ci ON ci.id = pv.content_item_id
                   JOIN social_accounts sa ON sa.id = sp.social_account_id
                   WHERE sp.workspace_id=?
                   ORDER BY sp.scheduled_at_utc ASC""",
                (actor.workspace_id,),
            ).fetchall()
            audits = conn.execute(
                "SELECT id, actor_type, entity_type, entity_id, action, created_at FROM audit_events WHERE workspace_id=? ORDER BY id DESC LIMIT 50",
                (actor.workspace_id,),
            ).fetchall()
        return {
            "workspace_id": actor.workspace_id,
            "accounts": self.list_accounts(actor),
            "publications": [dict(r) for r in pubs],
            "audit_events": [dict(r) for r in audits],
        }

    # ── multi-platform OAuth hub, media vault & analytics ───────────────────
    def _resolve_platform_credentials(self, workspace_id: str, platform: str) -> tuple[str, str, str, dict]:
        spec = PLATFORMS.get(platform)
        if not spec:
            raise ValueError(f"Desteklenmeyen platform: {platform}")
        default_redirect = f"{self.public_base_url}/api/v1/oauth/{platform}/callback"
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT client_id, client_secret_enc, redirect_uri, extra_json FROM platform_app_configs WHERE workspace_id=? AND platform=?",
                (workspace_id, platform),
            ).fetchone()
        if row and row["client_id"]:
            secret = ""
            if row["client_secret_enc"]:
                secret = decrypt_secret(row["client_secret_enc"], self.master_key, aad=f"{workspace_id}:platform_app:{platform}")
            extra = json.loads(row["extra_json"] or "{}")
            return row["client_id"], secret, (row["redirect_uri"] or default_redirect), extra
        env_id = os.environ.get(spec.env_id_key, "").strip()
        env_secret = os.environ.get(spec.env_secret_key, "").strip()
        return env_id, env_secret, default_redirect, {}

    def list_platforms_with_status(self, actor: ActorContext) -> list[dict]:
        accounts = self.list_accounts(actor)
        with self.db.connect() as conn:
            cfg_rows = conn.execute(
                "SELECT platform, client_id, redirect_uri, extra_json, updated_at FROM platform_app_configs WHERE workspace_id=?",
                (actor.workspace_id,),
            ).fetchall()
        cfg_map = {r["platform"]: dict(r) for r in cfg_rows}
        out = []
        for item in catalog_public_dict():
            pid = item["id"]
            spec = PLATFORMS[pid]
            cfg = cfg_map.get(pid)
            client_id = (cfg["client_id"] if cfg else "") or os.environ.get(spec.env_id_key, "").strip()
            masked = (client_id[:4] + "…" + client_id[-3:]) if len(client_id) > 8 else ("••••" if client_id else "")
            p_accs = [a for a in accounts if a["platform"] == pid]
            connected_count = sum(1 for a in p_accs if a.get("status") == "connected" and a.get("health_status") == "healthy")
            out.append({
                **item,
                "oauth_configured": bool(client_id),
                "client_id_masked": masked,
                "config_id": str(json.loads(cfg["extra_json"] or "{}").get("config_id", "")) if cfg else "",
                "redirect_uri": (cfg["redirect_uri"] if cfg and cfg.get("redirect_uri") else f"{self.public_base_url}/api/v1/oauth/{pid}/callback"),
                "connected_count": connected_count,
                "accounts": p_accs,
            })
        return out

    def save_platform_app_config(
        self,
        actor: ActorContext,
        *,
        platform: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str = "",
        config_id: str | None = None,
    ) -> dict:
        if actor.role not in ("owner", "approver"):
            raise PermissionError("Platform OAuth ayarları yalnızca sahip yetkisindedir.")
        if platform not in PLATFORMS:
            raise ValueError(f"Desteklenmeyen platform: {platform}")
        cid = client_id.strip()
        csec = client_secret.strip()
        if not cid:
            raise ValueError("Client ID / App ID boş olamaz.")
        if config_id is not None and (platform != "instagram" or (config_id and not config_id.isdigit())):
            raise ValueError("Instagram Unified Login Configuration ID sayısal olmalıdır.")
        now = time.time()
        redir = redirect_uri.strip() or f"{self.public_base_url}/api/v1/oauth/{platform}/callback"
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT id, client_secret_enc FROM platform_app_configs WHERE workspace_id=? AND platform=?",
                (actor.workspace_id, platform),
            ).fetchone()
            if csec:
                sec_enc = encrypt_secret(csec, self.master_key, aad=f"{actor.workspace_id}:platform_app:{platform}", key_version="v1")
            elif existing:
                sec_enc = existing["client_secret_enc"]
            else:
                sec_enc = ""
            if existing:
                conn.execute(
                    "UPDATE platform_app_configs SET client_id=?, client_secret_enc=?, redirect_uri=?, updated_at=? WHERE id=?",
                    (cid, sec_enc, redir, now, existing["id"]),
                )
            else:
                conn.execute(
                    """INSERT INTO platform_app_configs
                       (id,workspace_id,platform,client_id,client_secret_enc,key_version,redirect_uri,updated_at)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), actor.workspace_id, platform, cid, sec_enc, "v1", redir, now),
                )
            if config_id is not None:
                row = conn.execute("SELECT extra_json FROM platform_app_configs WHERE workspace_id=? AND platform=?",
                                   (actor.workspace_id, platform)).fetchone()
                extra = json.loads(row["extra_json"] or "{}")
                if config_id:
                    extra["config_id"] = config_id
                else:
                    extra.pop("config_id", None)
                conn.execute("UPDATE platform_app_configs SET extra_json=? WHERE workspace_id=? AND platform=?",
                             (json.dumps(extra), actor.workspace_id, platform))
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "platform_app_config", platform,
                        "oauth_app_configured", {"platform": platform, "redirect_uri": redir})
        return {"platform": platform, "oauth_configured": True, "redirect_uri": redir}

    def connect_platform_account(
        self,
        actor: ActorContext,
        *,
        platform: str,
        handle: str,
        access_token: str,
        external_account_id: str = "",
        display_name: str = "",
        refresh_token: str = "",
        login_flow: str = "",
        scopes_granted: str = "",
        expires_in_sec: int | None = 5184000,
        social_account_id: str = "",
        connection_metadata: dict | None = None,
    ) -> dict:
        if actor.role not in ("owner", "approver"):
            raise PermissionError("Hesap bağlantısı yalnızca sahip/onaylayıcı yetkisindedir.")
        spec = PLATFORMS.get(platform)
        if not spec:
            raise ValueError(f"Desteklenmeyen platform: {platform}")
        clean_handle = handle.strip().lstrip("@")
        if not clean_handle:
            raise ValueError("Hesap kullanıcı adı (@handle) gereklidir.")
        token_clean = access_token.strip()
        if len(token_clean) < 8:
            raise ValueError("Geçerli bir OAuth erişim anahtarı (access token) gereklidir.")
        flow = login_flow.strip() or spec.default_login_flow
        graph_host = "graph.facebook.com" if platform == "instagram" and flow in ("unified_login", "facebook_login") else spec.graph_host
        scopes = scopes_granted.strip() or ",".join(spec.default_scopes)
        now = time.time()
        with self.db.connect() as conn:
            acc = None
            if social_account_id:
                acc = conn.execute(
                    "SELECT id FROM social_accounts WHERE id=? AND workspace_id=? AND platform=?",
                    (social_account_id, actor.workspace_id, platform),
                ).fetchone()
            if not acc:
                acc = conn.execute(
                    "SELECT id FROM social_accounts WHERE workspace_id=? AND platform=? AND lower(handle)=lower(?)",
                    (actor.workspace_id, platform, clean_handle),
                ).fetchone()
            if acc:
                acc_id = acc["id"]
                conn.execute(
                    """UPDATE social_accounts
                       SET external_account_id=?, display_name=?, active_provider=?, status='connected', updated_at=?
                       WHERE id=?""",
                    (external_account_id.strip() or clean_handle, display_name.strip() or clean_handle,
                     spec.default_provider, now, acc_id),
                )
            else:
                acc_id = str(uuid.uuid4())
                conn.execute(
                    """INSERT INTO social_accounts
                       (id,workspace_id,platform,external_account_id,handle,display_name,account_type,active_provider,capabilities_json,status,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (acc_id, actor.workspace_id, platform, external_account_id.strip() or clean_handle,
                     clean_handle, display_name.strip() or clean_handle, "professional", spec.default_provider,
                     json.dumps({"supported_kinds": list(spec.supported_kinds)}), "connected", now, now),
                )
            aad = f"{actor.workspace_id}:{acc_id}"
            enc = encrypt_secret(token_clean, self.master_key, aad=aad, key_version="v1")
            ref_enc = encrypt_secret(refresh_token.strip(), self.master_key, aad=aad, key_version="v1") if refresh_token.strip() else ""
            conn.execute("UPDATE oauth_connections SET revoked_at=? WHERE social_account_id=? AND revoked_at IS NULL", (now, acc_id))
            conn_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO oauth_connections
                   (id,workspace_id,social_account_id,login_flow,graph_host,scopes_granted,access_token_enc,refresh_token_enc,key_version,expires_at,health_status,last_checked_at,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (conn_id, actor.workspace_id, acc_id, flow, graph_host, scopes,
                 enc, ref_enc, "v1", None if expires_in_sec is None else now + max(300, int(expires_in_sec)), "healthy", now, now, now),
            )
            if connection_metadata:
                conn.execute("INSERT INTO oauth_connection_metadata(connection_id,client_business_id,config_id,verified_at) VALUES(?,?,?,?)",
                             (conn_id, connection_metadata["client_business_id"], connection_metadata["config_id"], now))
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "social_account", acc_id,
                        "platform_account_connected", {"platform": platform, "handle": clean_handle, "login_flow": flow})
        return {
            "social_account_id": acc_id,
            "connection_id": conn_id,
            "platform": platform,
            "handle": clean_handle,
            "status": "connected",
            "health_status": "healthy",
        }

    def disconnect_account(self, actor: ActorContext, *, social_account_id: str) -> dict:
        if actor.role not in ("owner", "approver"):
            raise PermissionError("Hesap bağlantısını kesme yetkiniz yok.")
        now = time.time()
        with self.db.connect() as conn:
            acc = conn.execute(
                "SELECT id, platform, handle FROM social_accounts WHERE id=? AND workspace_id=?",
                (social_account_id, actor.workspace_id),
            ).fetchone()
            if not acc:
                raise PermissionError("Hesap bu çalışma alanında bulunamadı.")
            conn.execute(
                "UPDATE oauth_connections SET revoked_at=?, health_status='revoked', updated_at=? WHERE social_account_id=? AND revoked_at IS NULL",
                (now, now, social_account_id),
            )
            conn.execute(
                "UPDATE social_accounts SET status='disconnected', updated_at=? WHERE id=?",
                (now, social_account_id),
            )
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "social_account", social_account_id,
                        "platform_account_disconnected", {"platform": acc["platform"], "handle": acc["handle"]})
        return {"social_account_id": social_account_id, "status": "disconnected"}

    def start_oauth_flow(self, actor: ActorContext, *, platform: str, handle_hint: str = "") -> dict:
        if actor.role not in ("owner", "approver"):
            raise PermissionError("OAuth başlatma yetkiniz yok.")
        spec = PLATFORMS.get(platform)
        if not spec:
            raise ValueError(f"Desteklenmeyen platform: {platform}")
        client_id, _secret, redirect_uri, extra = self._resolve_platform_credentials(actor.workspace_id, platform)
        if not client_id:
            raise ValueError(
                f"{spec.name} için OAuth Uygulama ID'si (Client ID) henüz girilmedi. "
                f"Önce 'OAuth Ayarları'ndan {spec.name} App ID/Secret bilgisini kaydedin veya 'Hızlı Token ile Aktive Et' seçeneğini kullanın."
            )
        state = secrets.token_urlsafe(24)
        verifier, challenge = generate_pkce_pair() if spec.uses_pkce else ("", "")
        flow_name = "unified_login" if (platform == "instagram" and extra.get("config_id")) else spec.default_login_flow
        if flow_name == "unified_login" and not handle_hint.strip().lstrip("@"):
            raise ValueError("Hedef Instagram kullanıcı adını belirtin veya hesap satırındaki Bağla düğmesini kullanın.")
        now = time.time()
        with self.db.connect() as conn:
            conn.execute("DELETE FROM oauth_states WHERE expires_at < ?", (now,))
            conn.execute(
                """INSERT INTO oauth_states
                   (state,workspace_id,platform,login_flow,handle_hint,pkce_verifier,expires_at,created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (state, actor.workspace_id, platform, flow_name, handle_hint.strip().lstrip("@"), verifier, now + 600, now),
            )
        url = build_authorize_url(spec, client_id=client_id, redirect_uri=redirect_uri, state=state, pkce_challenge=challenge, extra=extra)
        return {"platform": platform, "authorize_url": url, "redirect_uri": redirect_uri}

    def complete_oauth_callback(self, actor: ActorContext, *, platform: str, code: str, state: str) -> dict:
        spec = PLATFORMS.get(platform)
        if not spec:
            raise ValueError(f"Desteklenmeyen platform: {platform}")
        now = time.time()
        with self.db.connect() as conn:
            st = conn.execute(
                "SELECT * FROM oauth_states WHERE state=? AND platform=? AND workspace_id=?",
                (state, platform, actor.workspace_id),
            ).fetchone()
            if not st or st["expires_at"] < now:
                raise ValueError("OAuth oturum durumu (state) geçersiz veya süresi dolmuş. Lütfen tekrar bağlanın.")
            conn.execute("DELETE FROM oauth_states WHERE state=?", (state,))
        client_id, client_secret, redirect_uri, extra = self._resolve_platform_credentials(actor.workspace_id, platform)
        token_data = exchange_oauth_code(
            spec,
            client_id=client_id,
            client_secret=client_secret,
            code=code,
            redirect_uri=redirect_uri,
            pkce_verifier=st["pkce_verifier"],
            extra=extra,
        )
        access_token = str(token_data.get("access_token") or token_data.get("data", {}).get("access_token") or "")
        refresh_token = str(token_data.get("refresh_token") or token_data.get("data", {}).get("refresh_token") or "")
        expires_in = int(token_data.get("expires_in") or token_data.get("data", {}).get("expires_in") or 5184000)
        ext_id = str(token_data.get("user_id") or token_data.get("open_id") or token_data.get("data", {}).get("open_id") or "")
        if not access_token:
            raise RuntimeError("Sağlayıcıdan erişim anahtarı (access_token) alınamadı.")
        handle = st["handle_hint"] or (ext_id if ext_id else f"{platform}_hesabi")
        verified_scopes = ""
        connection_metadata = None
        if platform == "instagram" and st["login_flow"] == "unified_login":
            profile = verify_unified_account(token=access_token, client_id=client_id,
                                             client_secret=client_secret, expected_handle=st["handle_hint"])
            ext_id, handle = profile["id"], profile["username"]
            verified_scopes = ",".join(profile["scopes"])
            expires_in = None if profile["expires_at"] is None else int(profile["expires_at"] - now)
            if expires_in is not None and expires_in <= 0:
                raise ValueError("Meta erişim anahtarının süresi dolmuş.")
            connection_metadata = {"client_business_id": profile["client_business_id"], "config_id": str(extra["config_id"])}
        elif platform in ("instagram", "facebook"):
            access_token, expires_in = exchange_meta_long_lived_token(client_id, client_secret, access_token)
            discovered = discover_meta_accounts(access_token)
            connected_list = []
            for ig in discovered.get("instagram") or []:
                connected_list.append(self.connect_platform_account(
                    actor,
                    platform="instagram",
                    handle=ig["handle"],
                    display_name=ig["display_name"],
                    external_account_id=ig["id"],
                    access_token=ig["token"],
                    login_flow="facebook_login",
                    expires_in_sec=expires_in,
                ))
            for fb in discovered.get("facebook") or []:
                connected_list.append(self.connect_platform_account(
                    actor,
                    platform="facebook",
                    handle=fb["handle"],
                    display_name=fb["display_name"],
                    external_account_id=fb["id"],
                    access_token=fb["token"],
                    login_flow="facebook_login",
                    expires_in_sec=expires_in,
                ))
            if connected_list:
                return {"connected_count": len(connected_list), "accounts": connected_list}
        return self.connect_platform_account(
            actor,
            platform=platform,
            handle=handle,
            access_token=access_token,
            refresh_token=refresh_token,
            external_account_id=ext_id or handle,
            login_flow=st["login_flow"],
            expires_in_sec=expires_in,
            scopes_granted=verified_scopes,
            connection_metadata=connection_metadata,
        )

    def list_media(self, actor: ActorContext) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT id, original_filename, mime_type, detected_magic_type, byte_size,
                          width, height, sha256, attribution_license, created_at
                   FROM media_assets WHERE workspace_id=? ORDER BY created_at DESC LIMIT 100""",
                (actor.workspace_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            tok = sign_media_token(actor.workspace_id, d["id"], "original", self.master_key, ttl_sec=1800)
            d["preview_url"] = f"/m/{tok}"
            out.append(d)
        return out

    def analytics_summary(self, actor: ActorContext) -> dict:
        with self.db.connect() as conn:
            acc_counts = conn.execute(
                "SELECT platform, status, COUNT(*) AS cnt FROM social_accounts WHERE workspace_id=? GROUP BY platform, status",
                (actor.workspace_id,),
            ).fetchall()
            pub_counts = conn.execute(
                "SELECT state, COUNT(*) AS cnt FROM scheduled_publications WHERE workspace_id=? GROUP BY state",
                (actor.workspace_id,),
            ).fetchall()
            media_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(byte_size), 0) AS total_bytes FROM media_assets WHERE workspace_id=?",
                (actor.workspace_id,),
            ).fetchone()
            attempts = conn.execute(
                "SELECT outcome, COUNT(*) AS cnt FROM delivery_attempts WHERE workspace_id=? GROUP BY outcome",
                (actor.workspace_id,),
            ).fetchall()
        state_map = {r["state"]: r["cnt"] for r in pub_counts}
        return {
            "accounts_by_platform": [dict(r) for r in acc_counts],
            "publications_by_state": state_map,
            "total_publications": sum(state_map.values()),
            "media_count": media_cnt["cnt"] if media_cnt else 0,
            "media_total_bytes": media_cnt["total_bytes"] if media_cnt else 0,
            "delivery_outcomes": {r["outcome"]: r["cnt"] for r in attempts},
        }

    # ── Metricool Auto-Pilot + ManyChat Comment-to-DM + SmartLinks ──────────
    def ensure_flagship_brands(self, actor: ActorContext) -> dict:
        """Ensure @acilyandal and @acilsariseron accounts, starter ManyChat rules & SmartLinks exist."""
        now = time.time()
        brands = [
            ("acilyandal", "AcilYanDal | Acil Tıp"),
            ("acilsariseron", "Acil Sarı Seron"),
        ]
        account_ids: dict[str, str] = {}
        with self.db.connect() as conn:
            for handle, dname in brands:
                row = conn.execute(
                    "SELECT id FROM social_accounts WHERE workspace_id=? AND platform='instagram' AND lower(handle)=?",
                    (actor.workspace_id, handle),
                ).fetchone()
                if row:
                    account_ids[handle] = row["id"]
                else:
                    aid = str(uuid.uuid4())
                    conn.execute(
                        """INSERT INTO social_accounts
                           (id,workspace_id,platform,external_account_id,handle,display_name,account_type,active_provider,capabilities_json,status,created_at,updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (aid, actor.workspace_id, "instagram", "", handle, dname, "professional", "meta_instagram",
                         json.dumps({"supported_kinds": ["photo", "carousel", "reel", "story"]}), "disconnected", now, now),
                    )
                    account_ids[handle] = aid

            # Seed starter ManyChat Comment-to-DM rules if workspace has none
            existing_rules = conn.execute(
                "SELECT COUNT(*) AS cnt FROM automation_rules WHERE workspace_id=?",
                (actor.workspace_id,),
            ).fetchone()["cnt"]
            if existing_rules == 0:
                starter_rules = [
                    (
                        account_ids["acilyandal"],
                        "AcilYanDal — EKG & Kılavuz DM Akışı",
                        ["EKG", "KILAVUZ", "SGARBOSSA"],
                        "DM kutunuza gönderdik! 📩 Başarılar dileriz.",
                        "Merhaba! ⚡ İstediğiniz AcilYanDal EKG & Klinik Kılavuz özetleri hazır. Güncel dersler ve tüm kartlar için bağlantıya tıklayabilirsiniz:",
                        "AcilYanDal Ders & Kılavuzlar",
                        "https://acilyandal.com",
                    ),
                    (
                        account_ids["acilyandal"],
                        "AcilYanDal — YDUS Tekrar & Soru Seti",
                        ["YDUS", "PDF", "SORU"],
                        "YDUS kaynak linkini DM'den ilettik! 🎯",
                        "Merhaba! 🎯 AcilYanDal YDUS & Board hızlı tekrar setine ve tüm sosyal kanallarımıza buradan ulaşabilirsiniz:",
                        "AcilYanDal YDUS Merkezi",
                        "https://acilyandal.com/sosyal.php",
                    ),
                    (
                        account_ids["acilsariseron"],
                        "Acil Sarı Seron — Sarı Serum Gerçekleri DM",
                        ["SERUM", "SARI", "GERCEK"],
                        "Sarı serum bilimsel özetini DM kutunuza bıraktık! 🟡📩",
                        "Selam! 🟡 Acil serviste en çok sorulan 'Sarı Serum Gerçekleri' ve güvenli sağlık okuryazarlığı kartlarımız burada:",
                        "Acil Sarı Seron Rehberi",
                        "https://social.synaxcode.com/u/acilsariseron",
                    ),
                    (
                        account_ids["acilsariseron"],
                        "Acil Sarı Seron — Nöbet & İlk Yardım Linki",
                        ["NOBET", "NÖBET", "LINK", "LİNK"],
                        "Bağlantıyı DM'den gönderdik! 🚑💛",
                        "Nöbetçi ekibe selam! 🚑 İlk yardım kırmızı bayrak kartları ve tüm bağlantılarımız burada:",
                        "Tüm Bağlantılar",
                        "https://social.synaxcode.com/u/acilsariseron",
                    ),
                ]
                for aid, name, kws, pub_rep, dm_txt, cta_lbl, cta_url in starter_rules:
                    conn.execute(
                        """INSERT INTO automation_rules
                           (id,workspace_id,social_account_id,name,trigger_type,keywords_json,match_mode,public_reply_text,dm_message_text,dm_cta_label,dm_cta_url,is_active,created_at,updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (str(uuid.uuid4()), actor.workspace_id, aid, name, "comment_keyword",
                         json.dumps(kws, ensure_ascii=False), "contains", pub_rep, dm_txt, cta_lbl, cta_url, 1, now, now),
                    )

            # Seed SmartLinks bio pages
            bio_seeds = [
                (
                    "acilyandal",
                    "AcilYanDal | Acil Tıp · YDUS · Board",
                    "Vaka, EKG, kan gazı ve toksikoloji. Öğren. Çöz. Tekrar et.",
                    "#0ea5a4",
                    [
                        {"label": "📸 Instagram — @acilyandal", "url": "https://www.instagram.com/acilyandal/"},
                        {"label": "🌐 AcilYanDal Eğitim Platformu", "url": "https://acilyandal.com"},
                        {"label": "📺 YouTube — AcilYanDal Shorts & Dersler", "url": "https://www.youtube.com/@AcilYandal"},
                        {"label": "🎵 TikTok — @acil.yandal.com", "url": "https://www.tiktok.com/@acil.yandal.com"},
                        {"label": "⚡ SYNAX AI Ekosistemi", "url": "https://synaxcode.com"},
                    ],
                ),
                (
                    "acilsariseron",
                    "Acil Sarı Seron",
                    "Acil servis kültürü, nöbet mizahı ve kanıta dayalı sağlık okuryazarlığı.",
                    "#f59e0b",
                    [
                        {"label": "📸 Instagram — @acilsariseron", "url": "https://www.instagram.com/acilsariseron/"},
                        {"label": "🩺 AcilYanDal Akademi", "url": "https://acilyandal.com"},
                        {"label": "⚡ SYNAX AI ile Güçlendirildi", "url": "https://synaxcode.com"},
                    ],
                ),
            ]
            for handle, title, sub, color, links in bio_seeds:
                conn.execute(
                    """INSERT OR IGNORE INTO bio_links
                       (id,workspace_id,handle,title,subtitle,theme_color,links_json,updated_at)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (str(uuid.uuid4()), actor.workspace_id, handle, title, sub, color, json.dumps(links, ensure_ascii=False), now),
                )
        return {"account_ids": account_ids}

    def generate_autopilot_pack(
        self,
        actor: ActorContext,
        *,
        social_account_id: str,
        days: int = 7,
        custom_topic: str = "",
    ) -> dict:
        if actor.role not in ("owner", "editor", "approver"):
            raise PermissionError("Otonom içerik üretimi için yetkiniz yok.")
        count = max(1, min(int(days), 7))
        with self.db.connect() as conn:
            acc = conn.execute(
                "SELECT id, platform, handle FROM social_accounts WHERE id=? AND workspace_id=?",
                (social_account_id, actor.workspace_id),
            ).fetchone()
            if not acc:
                raise PermissionError("Hedef sosyal hesap bu çalışma alanında bulunamadı.")
        preset = get_brand_preset(acc["handle"])
        slots = build_weekly_schedule_slots(days=count, slots=preset.get("default_slots"))
        series = list(preset["series"])
        created = []
        for idx in range(count):
            item = dict(series[idx % len(series)])
            if custom_topic.strip() and idx == 0:
                item["headline"] = custom_topic.strip()
                item["kicker"] = f"{preset['brand_name'].upper()} · ÖZEL KONU"
            jpg_bytes = render_instagram_card_jpeg(
                brand_preset=preset,
                kicker=item["kicker"],
                headline=item["headline"],
                bullets=item["bullets"],
                cta_keyword=item.get("cta_keyword", ""),
            )
            media = self.upload_media(
                actor,
                filename=f"{acc['handle']}_gun_{idx + 1}_{int(time.time())}.jpg",
                data=jpg_bytes,
                attribution=f"SYNAX Social Studio Auto-Pilot ({preset['brand_name']})",
            )
            draft = self.create_draft(
                actor,
                social_account_id=social_account_id,
                kind="photo",
                caption=item["caption"],
                scheduled_at_iso=slots[idx],
                media_asset_ids=[media["id"]],
                title=f"[Oto-Plan Gün {idx + 1}] {item['headline'][:70]}",
                platform_metadata={"note": f"Auto-Pilot ({preset['brand_name']}) · ManyChat Tetikleyici: {item.get('cta_keyword', '-')}"},
            )
            created.append({
                "day": idx + 1,
                "headline": item["headline"],
                "scheduled_at_iso": slots[idx],
                "media_id": media["id"],
                "scheduled_publication_id": draft["scheduled_publication_id"],
                "content_sha256": draft["content_sha256"],
            })
        return {"brand": preset["brand_name"], "handle": acc["handle"], "created_count": len(created), "items": created}

    def approve_all_drafts(self, actor: ActorContext, *, social_account_id: str = "") -> dict:
        if actor.role not in ("owner", "approver"):
            raise PermissionError("Toplu onay yalnızca sahip/onaylayıcı yetkisindedir.")
        with self.db.connect() as conn:
            if social_account_id:
                rows = conn.execute(
                    """SELECT sp.id, pv.content_sha256
                       FROM scheduled_publications sp
                       JOIN post_variants pv ON pv.id = sp.post_variant_id
                       WHERE sp.workspace_id=? AND sp.social_account_id=? AND sp.state IN ('draft','awaiting_approval')""",
                    (actor.workspace_id, social_account_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT sp.id, pv.content_sha256
                       FROM scheduled_publications sp
                       JOIN post_variants pv ON pv.id = sp.post_variant_id
                       WHERE sp.workspace_id=? AND sp.state IN ('draft','awaiting_approval')""",
                    (actor.workspace_id,),
                ).fetchall()
        approved, failed = 0, []
        for r in rows:
            try:
                self.approve_publication(
                    actor,
                    scheduled_publication_id=r["id"],
                    expected_content_sha256=r["content_sha256"],
                    note="Auto-Pilot toplu onay",
                )
                approved += 1
            except Exception as exc:
                failed.append({"id": r["id"], "error": str(exc)})
        return {"approved_count": approved, "failed": failed}

    # ── ManyChat Automation Rules & Simulator ───────────────────────────────
    def list_automations(self, actor: ActorContext) -> dict:
        with self.db.connect() as conn:
            rules = conn.execute(
                """SELECT ar.*, sa.handle, sa.platform
                   FROM automation_rules ar
                   JOIN social_accounts sa ON sa.id = ar.social_account_id
                   WHERE ar.workspace_id=? ORDER BY ar.created_at DESC""",
                (actor.workspace_id,),
            ).fetchall()
            logs = conn.execute(
                """SELECT al.*, sa.handle
                   FROM automation_logs al
                   LEFT JOIN social_accounts sa ON sa.id = al.social_account_id
                   WHERE al.workspace_id=? ORDER BY al.id DESC LIMIT 30""",
                (actor.workspace_id,),
            ).fetchall()
        parsed_rules = []
        for r in rules:
            d = dict(r)
            d["keywords"] = json.loads(d.pop("keywords_json", "[]") or "[]")
            parsed_rules.append(d)
        return {
            "rules": parsed_rules,
            "logs": [dict(l) for l in logs],
            "webhook_url": f"{self.public_base_url}/api/v1/webhooks/meta",
        }

    def create_automation_rule(
        self,
        actor: ActorContext,
        *,
        social_account_id: str,
        name: str,
        keywords: list[str],
        dm_message_text: str,
        public_reply_text: str = "",
        dm_cta_label: str = "",
        dm_cta_url: str = "",
        trigger_type: str = "comment_keyword",
        match_mode: str = "contains",
    ) -> dict:
        if actor.role not in ("owner", "approver", "editor"):
            raise PermissionError("Otomasyon kuralı oluşturma yetkiniz yok.")
        clean_kws = [str(k).strip() for k in keywords if str(k).strip()]
        if match_mode != "any" and not clean_kws:
            raise ValueError("En az bir tetikleyici anahtar kelime girin (örn: EKG, YDUS, SERUM).")
        if not dm_message_text.strip():
            raise ValueError("Otomatik DM metni boş olamaz.")
        now = time.time()
        rid = str(uuid.uuid4())
        with self.db.connect() as conn:
            acc = conn.execute(
                "SELECT id FROM social_accounts WHERE id=? AND workspace_id=?",
                (social_account_id, actor.workspace_id),
            ).fetchone()
            if not acc:
                raise PermissionError("Hesap bu çalışma alanında bulunamadı.")
            conn.execute(
                """INSERT INTO automation_rules
                   (id,workspace_id,social_account_id,name,trigger_type,keywords_json,match_mode,public_reply_text,dm_message_text,dm_cta_label,dm_cta_url,is_active,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (rid, actor.workspace_id, social_account_id, name.strip() or "Yeni Yorum→DM Akışı",
                 trigger_type, json.dumps(clean_kws, ensure_ascii=False), match_mode,
                 public_reply_text.strip(), dm_message_text.strip(), dm_cta_label.strip(), dm_cta_url.strip(), 1, now, now),
            )
            self._audit(conn, actor.workspace_id, actor.actor_type, actor.user_id, "automation_rule", rid,
                        "automation_rule_created", {"keywords": clean_kws, "trigger_type": trigger_type})
        return {"id": rid, "is_active": True, "keywords": clean_kws}

    def toggle_automation_rule(self, actor: ActorContext, *, rule_id: str, is_active: bool) -> dict:
        now = time.time()
        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE automation_rules SET is_active=?, updated_at=? WHERE id=? AND workspace_id=?",
                (1 if is_active else 0, now, rule_id, actor.workspace_id),
            )
            if cur.rowcount == 0:
                raise ValueError("Otomasyon kuralı bulunamadı.")
        return {"id": rule_id, "is_active": bool(is_active)}

    def delete_automation_rule(self, actor: ActorContext, *, rule_id: str) -> dict:
        with self.db.connect() as conn:
            cur = conn.execute("DELETE FROM automation_rules WHERE id=? AND workspace_id=?", (rule_id, actor.workspace_id))
            if cur.rowcount == 0:
                raise ValueError("Otomasyon kuralı bulunamadı.")
        return {"deleted": True, "id": rule_id}

    def simulate_automation(
        self,
        actor: ActorContext,
        *,
        social_account_id: str,
        incoming_text: str,
        sender_handle: str = "ornek_takipci",
        comment_id: str = "",
        live_dispatch: bool = False,
    ) -> dict:
        now = time.time()
        with self.db.connect() as conn:
            rules = conn.execute(
                "SELECT * FROM automation_rules WHERE workspace_id=? AND social_account_id=? AND is_active=1 ORDER BY created_at ASC",
                (actor.workspace_id, social_account_id),
            ).fetchall()
            matched_rule = None
            matched_kw = None
            for r in rules:
                kws = json.loads(r["keywords_json"] or "[]")
                m = match_keyword(incoming_text, kws, r["match_mode"])
                if m is not None:
                    matched_rule = dict(r)
                    matched_kw = m
                    break
            if not matched_rule:
                return {"matched": False, "message": "Bu metinle eşleşen aktif kural bulunamadı."}

            dm_full = compose_dm_payload(matched_rule["dm_message_text"], matched_rule["dm_cta_label"], matched_rule["dm_cta_url"])
            status = "simulated"
            dispatch_res: dict[str, Any] = {}
            if live_dispatch and comment_id:
                oc = conn.execute(
                    "SELECT graph_host, access_token_enc FROM oauth_connections WHERE social_account_id=? AND revoked_at IS NULL AND health_status='healthy' ORDER BY created_at DESC LIMIT 1",
                    (social_account_id,),
                ).fetchone()
                if oc:
                    tok = decrypt_secret(oc["access_token_enc"], self.master_key, aad=f"{actor.workspace_id}:{social_account_id}")
                    dispatch_res = send_instagram_private_reply(
                        graph_host=oc["graph_host"],
                        access_token=tok,
                        comment_id=comment_id,
                        dm_text=dm_full,
                        public_reply=matched_rule["public_reply_text"],
                    )
                    status = "sent_live" if "dm" in dispatch_res else "live_error"

            conn.execute(
                "UPDATE automation_rules SET trigger_count = trigger_count + 1, last_triggered_at=? WHERE id=?",
                (now, matched_rule["id"]),
            )
            conn.execute(
                """INSERT INTO automation_logs
                   (workspace_id,rule_id,social_account_id,trigger_type,sender_handle,incoming_text,matched_keyword,action_status,detail_json,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (actor.workspace_id, matched_rule["id"], social_account_id, matched_rule["trigger_type"],
                 sender_handle, incoming_text[:280], matched_kw, status, json.dumps(dispatch_res, ensure_ascii=False), now),
            )
        return {
            "matched": True,
            "rule_name": matched_rule["name"],
            "matched_keyword": matched_kw,
            "public_reply": matched_rule["public_reply_text"],
            "dm_message": dm_full,
            "status": status,
            "dispatch": dispatch_res,
        }

    def get_public_bio_page(self, handle: str) -> dict | None:
        clean = handle.strip().lstrip("@").lower()
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM bio_links WHERE lower(handle)=? LIMIT 1", (clean,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["links"] = json.loads(d.pop("links_json", "[]") or "[]")
        return d

    def list_bio_links(self, actor: ActorContext) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM bio_links WHERE workspace_id=? ORDER BY handle", (actor.workspace_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["links"] = json.loads(d.pop("links_json", "[]") or "[]")
            d["public_url"] = f"{self.public_base_url}/u/{d['handle']}"
            out.append(d)
        return out
