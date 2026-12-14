# 02 — Veri Modeli ve Çok Müşterili Sınır

---

## 1. Varlık-İlişki Diyagramı (ER Model)

```mermaid
erDiagram
    Workspace ||--o{ Membership : has
    User ||--o{ Membership : belongs_to
    Workspace ||--o{ SocialAccount : owns
    SocialAccount ||--o{ OAuthConnection : authenticated_by
    Workspace ||--o{ ContentItem : owns
    ContentItem ||--o{ PostVariant : has_variants
    Workspace ||--o{ MediaAsset : owns
    PostVariant }o--o{ MediaAsset : ordered_media
    PostVariant ||--o{ Approval : approved_by
    PostVariant ||--o{ ScheduledPublication : scheduled_as
    Approval ||--o| ScheduledPublication : authorizes
    SocialAccount ||--o{ ScheduledPublication : target_of
    ScheduledPublication ||--o{ DeliveryAttempt : executes
    DeliveryAttempt ||--o{ ProviderCheckpoint : records
    SocialAccount ||--o{ AnalyticsSnapshot : measured_by
    Workspace ||--o{ AuditEvent : logs
    Workspace ||--o{ OutboxEvent : emits
```

---

## 2. Çekirdek Varlıklar ve Alan Tanımları

Her iş tablosu zorunlu olarak `workspace_id` taşır ve tüm sorgular `WHERE workspace_id = :auth_workspace_id` koşulunu kimlik doğrulama bağlamından alır.

| Varlık | Temel Alanlar | Kısıtlar & Amaç |
|---|---|---|
| `Workspace` | `id`, `slug`, `name`, `plan_tier`, `default_timezone` (ör. `Europe/Istanbul`), `created_at` | Veri izolasyon sınırı (tenant). Aşama 1'de tek varsayılan çalışma alanı (`owner-default`). |
| `User` | `id`, `email`, `display_name`, `password_hash` / `oidc_sub`, `is_active`, `created_at` | Gerçek insan aktörü. |
| `Membership` | `id`, `workspace_id`, `user_id`, `role` (`owner`, `editor`, `approver`, `viewer`), `scopes_json`, `created_at` | `UNIQUE(workspace_id, user_id)`. Aşama 1'de tek `owner` kaydı; Aşama 6'da tam RBAC. |
| `SocialAccount` | `id`, `workspace_id`, `platform` (`instagram`, `youtube`, `tiktok`), `external_account_id`, `handle`, `display_name`, `account_type`, `active_provider` (`meta_instagram`, `youtube_v3`, `tiktok_api`, `legacy_buffer`), `capabilities_json`, `status`, `created_at` | `UNIQUE(workspace_id, platform, external_account_id)`. |
| `OAuthConnection` | `id`, `workspace_id`, `social_account_id`, `login_flow` (`instagram_login`, `facebook_login`, `unified_login`, `google_oauth`, `tiktok_oauth`), `graph_host`, `scopes_granted`, `access_token_enc`, `refresh_token_enc`, `key_version`, `expires_at`, `health_status`, `last_checked_at`, `revoked_at` | Tokenlar veritabanında **yalnızca şifreli (`AEAD`)** tutulur; asla düz metin loglanmaz. Farklı Meta giriş akışları `login_flow` ile kesin ayrılır. |
| `ContentItem` | `id`, `workspace_id`, `title`, `topic_tags`, `clinical_review_note`, `source_system` (`manual`, `metricool`, `mcp`), `source_external_key`, `source_ownership_status` (`native`, `external_active`, `external_cleared`, `external_published`), `created_by_user_id`, `created_at` | `UNIQUE(workspace_id, source_external_key)` — yinelenmeyen aktarım garantisi. Metricool mülkiyet/aktarım durumu burada korunur. |
| `PostVariant` | `id`, `workspace_id`, `content_item_id`, `platform`, `kind` (`photo`, `carousel`, `reel`, `story`, `short`, `video`), `caption`, `platform_metadata_json` (YouTube `title`, `madeForKids`, `categoryId`, `privacy`; TikTok `privacy_level`, `disclosures`), `media_order_json`, `version`, `content_sha256`, `updated_at` | `content_sha256` = kanonik `(kind, caption, platform_metadata_json, ordered media_asset.sha256[])` özeti. |
| `MediaAsset` | `id`, `workspace_id`, `storage_key`, `original_filename`, `mime_type`, `detected_magic_type`, `byte_size`, `width`, `height`, `duration_ms`, `sha256`, `derived_variants_json` (ör. JPEG 1080px), `attribution_license`, `source_url_hash`, `created_at` | Gerçek dosya türü magic bytes ile doğrulanır; `sha256` ile tekilleştirme ve bütünlük sağlanır. |
| `Approval` | `id`, `workspace_id`, `post_variant_id`, `approved_version`, `approved_content_sha256`, `approved_social_account_id`, `approved_scheduled_at_utc`, `approved_by_user_id`, `decision` (`approved`, `revoked`), `note`, `created_at` | Onay anındaki içerik özeti, hedef hesap ve zamanı kriptografik olarak kilitler. |
| `ScheduledPublication` | `id`, `workspace_id`, `post_variant_id`, `social_account_id`, `approval_id`, `approved_content_sha256`, `scheduled_at_utc`, `scheduled_timezone`, `state`, `idempotency_key`, `lease_owner`, `lease_expires_at`, `fencing_token`, `remote_post_id`, `remote_permalink`, `last_error_code`, `last_error_message`, `updated_at` | `UNIQUE(workspace_id, idempotency_key)`. Onay kaydı ve içerik özeti aynı ACID işleminde bağlanır. |
| `DeliveryAttempt` | `id`, `workspace_id`, `scheduled_publication_id`, `attempt_no`, `worker_id`, `fencing_token`, `started_at`, `finished_at`, `outcome` (`succeeded`, `rejected`, `uncertain`, `aborted`), `http_status`, `error_class`, `error_summary` | Her deneme ayrı satırdır; `attempt_no` artar, kör retry yapılmaz. |
| `ProviderCheckpoint` | `id`, `workspace_id`, `delivery_attempt_id`, `scheduled_publication_id`, `checkpoint_type` (`meta_child_container`, `meta_parent_container`, `yt_resumable_session`, `tiktok_publish_id`), `external_ref`, `payload_json`, `created_at` | Yayın sırasında ağ koparsa uzlaştırma bu tablodan başlar. |
| `AnalyticsSnapshot` | `id`, `workspace_id`, `social_account_id`, `scheduled_publication_id` (nullable), `metric_scope` (`account`, `post`), `window_start`, `window_end`, `metrics_json`, `metric_definition_version`, `captured_at` | Tarihli anlık görüntü; platform metrik tanımı değişse bile eski veriler bozulmaz. |
| `AuditEvent` | `id`, `workspace_id`, `actor_type` (`user`, `worker`, `mcp_client`, `system`), `actor_id`, `entity_type`, `entity_id`, `action`, `detail_json`, `created_at` | Değiştirilemez (append-only) denetim izi; token/şifre içermez. |
| `OutboxEvent` | `id`, `workspace_id`, `topic` (`notify_user`, `reconcile_uncertain`, `refresh_token`), `payload_json`, `available_at`, `processed_at`, `attempts` | İşlem içi (transactional) outbox; harici kuyruk servisi olmadan güvenilir yan etki tetikleme. |

---

## 3. Tek Kişilik Başlangıç vs. Çok Müşterili Ürün Sınırı

- **Güvenlik Kuralı:** İstemcinin gönderdiği `workspace_id` parametresi **asla tek başına yetki kanıtı kabul edilmez**. Oturum veya OAuth/MCP token'ından çözülen `actor.user_id` için `memberships` tablosunda aktif üyelik ve kapsam doğrulanır.
- **Gelecekte Veri Ayrımını Zorlaştıracak Tek Kullanıcılı Varsayımlar (Kaçınılacaklar):**
  1. `channels.token_env` ile ortam değişkeninde tek global token tutmak → Aşama 1 sonunda `oauth_connections` tablosuna (şifreli) geçilir.
  2. Global `data/worker.lock` dosya kilidi → Veritabanı tabanlı `lease_owner` + `fencing_token` modeline geçilir.
  3. Global medya dizini (`data/metricool-media/`) → `media/{workspace_id}/{asset_id}/...` klasör/prefix ayrımına geçilir.
  4. Global `access.key` dosyası → `users` + `memberships` + oturum/JWT/OAuth 2.1 modeline geçilir.

---

## 4. SQLite → PostgreSQL Göç ve Geri Dönüş Planı

1. **Şema Uyumluluğu:** Aşama 1'den itibaren tüm şema değişiklikleri sürüm numaralı SQL migrasyonları (`migrations/0001_init.sql`, ...) ve SQLite+PostgreSQL ortak veri tipleriyle (`TEXT` UUID, ISO-8601 UTC + `REAL`/`TIMESTAMPTZ`, JSON) yazılır.
2. **Geçiş Adımları (Aşama 4):**
   - Worker durdurulur (`sending`/`preparing` kayıt kalmadığı doğrulanır).
   - SQLite `VACUUM INTO` ile soğuk yedek alınır.
   - `scripts/migrate_sqlite_to_pg.py` tüm tabloları foreign-key sırasıyla PostgreSQL'e aktarır ve satır sayısı + SHA-256 checksum doğrulaması yapar.
   - Uygulama `DATABASE_URL=postgresql://...` ile salt-okunur smoke testten geçirilip açılır.
3. **Geri Dönüş (Rollback):** Geçiş penceresinde yeni yayın yapılmamışsa `DATABASE_URL` tekrar yedeklenen SQLite dosyasına döndürülür; yeni yayın yapılmışsa PostgreSQL'den JSON export alınıp uzlaştırılır (çift yayın riskine karşı eski SQLite asla doğrudan worker'la açılmaz).
