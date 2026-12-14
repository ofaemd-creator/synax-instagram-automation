# 01 — Hedef Mimari: SYNAX Social Studio

**Mimari Tarz:** Modüler Tek Uygulama (Modular Monolith) + Ayrı Süreçte Çalışan Yayın İşçisi (Worker)  
**Dil & Çalışma Zamanı:** Python 3.12+ (mevcut çekirdek mantık korunur)

---

## 1. Üst Düzey Bileşen Diyagramı

```mermaid
flowchart TB
    subgraph Clients["İstemciler & Yapay Zekâ Arayüzleri"]
        WEB["Web Arayüzü (HTML/JS)"]
        LMCP["Yerel stdio MCP (Codex / Claude / Gemini CLI)"]
        RMCP["Uzak Streamable HTTP MCP (OAuth 2.1 — Aşama 4+)"]
    end

    subgraph App["SYNAX Social Studio (Modüler Tek Uygulama)"]
        GW["HTTP API & AI Gateway (ai_gateway)"]
        ID["identity (Kullanıcı, Workspace, Rol, Kapsam)"]
        ACC["accounts (OAuth, Token Yaşam Döngüsü, Sağlık)"]
        CNT["content (İçerik, Varyant, Medya, Onay Özeti)"]
        SCH["scheduling (Takvim, Saat Dilimi, Gecikme, İptal)"]
        ANA["analytics (Anlık Görüntüler, Raporlar)"]
        OPS["operations (Audit, Hata, Bildirim, Yedek)"]
    end

    subgraph Data["Kalıcı Veri & Medya"]
        DB[("SQLite WAL (Aşama 1-3) -> PostgreSQL (Aşama 4+)")]
        MED["Medya Deposu (Yerel Disk+HTTPS -> S3/R2 Nesne Deposu)"]
        KMS["Şifreleme Anahtarı (Ayrı Ortam / Dosya / KMS)"]
    end

    subgraph Worker["Ayrı Süreç: Yayın İşçisi (delivery + providers)"]
        DEL["delivery (Lease, Heartbeat, Checkpoint, Uzlaştırma)"]
        IG["Meta Instagram Adaptörü"]
        YT["YouTube Data API v3 Adaptörü"]
        TT["TikTok Adaptörü (Uygunluk / User-Action)"]
        BUF["Legacy Buffer Adaptörü (Opsiyonel / Kaldırılacak)"]
    end

    WEB & LMCP & RMCP --> GW
    GW --> ID
    GW --> ACC & CNT & SCH & ANA & OPS
    CNT --> MED
    ACC --> KMS
    ID & ACC & CNT & SCH & ANA & OPS --> DB
    DEL --> DB
    DEL --> MED
    DEL --> ACC
    DEL --> IG & YT & TT & BUF
```

---

## 2. Modül Sınırları, Veri Sahipliği ve Bağımlılık Matrisi

Her modül yalnızca kendi tablolarına doğrudan yazar; diğer modüllerin verisine yalnızca o modülün uygulama servisi (service interface) üzerinden erişir.

| Modül | Sahip Olduğu Veriler (Tablolar) | Çağırabildiği Modüller | Dış Servis Sınırı |
|---|---|---|---|
| `identity` | `users`, `workspaces`, `memberships`, `api_sessions`, `mcp_clients` | `operations` | Yok (Aşama 4+: opsiyonel OIDC/OAuth IdP) |
| `accounts` | `social_accounts`, `oauth_connections` | `identity`, `providers` (yalnızca OAuth/preflight), `operations` | Meta / Google / TikTok OAuth uçları |
| `content` | `content_items`, `post_variants`, `media_assets`, `approvals` | `identity`, `accounts` (read-only), `operations` | Medya depolama arayüzü (`StorageBackend`) |
| `scheduling` | `scheduled_publications` | `identity`, `content`, `accounts` (read-only), `operations` | Yok |
| `delivery` | `delivery_attempts`, `provider_checkpoints`, `outbox_events` | `scheduling`, `content` (read-only), `accounts` (token çözümleme), `providers`, `operations` | Yalnızca `providers` üzerinden |
| `providers` | Kalıcı tablo sahibi değildir (stateless adaptörler) | Yok (saf port/adaptör katmanı) | Meta Graph API, YouTube Data API v3, TikTok Content Posting API |
| `analytics` | `analytics_snapshots` | `identity`, `accounts`, `providers` (read-only insights), `operations` | Platform Insights / Analytics API'leri |
| `ai_gateway` | Kalıcı tablo sahibi değildir | `identity`, `accounts`, `content`, `scheduling`, `analytics` | MCP stdio / Streamable HTTP istemcileri (LLM çağrısı yapmaz) |
| `operations` | `audit_events`, `notifications` | Yok (tüm modüller tarafından çağrılır) | E-posta / Telegram / Webhook bildirimleri (Aşama 4+) |

### Temel Mimari Kurallar
1. **MCP İçinde İkinci İş Mantığı Yok:** `ai_gateway` (yerel stdio ve gelecekte uzak Streamable HTTP MCP), HTTP API ile **birebir aynı uygulama servislerini** çağırır; ayrı kuyruk veya ayrı doğrulama kuralı barındırmaz.
2. **LLM'den Bağımsız Çalışan Çekirdek:** Takvim, onay, zamanlama, yayın işçisi ve analitik çekimi hiçbir ücretli LLM API çağrısına bağımlı değildir.
3. **Süreç Ayrımı, Tek Kod Tabanı:** `api` (web + HTTP/MCP), `worker` (yayın işçisi) ve `poller` (analitik + token yenileme + uzlaştırma) aynı Python paketinden ayrı systemd/supervisor süreçleri olarak çalışır. Mikroservis, Kubernetes ve harici broker (Redis/RabbitMQ) Aşama 1–4 için eklenmez.

---

## 3. Kritik Yayın Sıra Diyagramı (Instagram Tek Görsel — Aşama 1)

```mermaid
sequenceDiagram
    actor User as Kullanıcı (Web UI)
    participant API as Web / HTTP API
    participant DB as Veritabanı (ACID)
    participant W as Delivery Worker
    participant MED as Medya Deposu (HTTPS)
    participant META as Meta Graph API

    User->>API: POST /approvals (post_variant_id, expected_content_hash, scheduled_at)
    API->>DB: TX: content_hash doğrula + Approval yaz + ScheduledPublication(scheduled) + AuditEvent
    DB-->>API: Onaylandı (scheduled)

    loop Her 15-30 sn
        W->>DB: TX: due<=now & lease_expired olan 1 işi lease+fencing_token ile al (preparing)
    end
    W->>MED: Görsel JPEG & boyut/en-boy kontrolü + imzalı geçici HTTPS URL üret
    W->>META: GET /{ig-id}?fields=id,username (preflight)
    W->>DB: State=publishing + DeliveryAttempt(started)
    W->>META: POST /{ig-id}/media (image_url, caption)
    META-->>W: creation_id
    W->>DB: ProviderCheckpoint(meta_container_id=creation_id)
    loop Container hazır olana dek (max 5 dk, non-blocking veya backoff)
        W->>META: GET /{creation_id}?fields=status_code
    end
    W->>META: POST /{ig-id}/media_publish (creation_id)
    alt 200 OK (remote_post_id döndü)
        W->>META: GET /{remote_post_id}?fields=id,permalink,timestamp (uzak doğrulama)
        W->>DB: TX: State=published, remote_id, permalink, AuditEvent
    else Timeout / 5xx (Ağ Koptu)
        W->>DB: TX: State=uncertain (KÖR RETRY YOK!) + OutboxEvent(reconcile)
        W->>META: GET /{creation_id}?fields=status_code + son gönderiler uzlaştırma
    end
```

---

## 4. Çerçeve ve Veritabanı Değişiklik Gerekçesi

| Katman | Aşama 1–3 (Kişisel / Tek Sunucu) | Aşama 4–6 (Sürekli Sunucu / Çok Müşterili) | Somut Gerekçe |
|---|---|---|---|
| Web API | Mevcut stdlib veya **FastAPI + Uvicorn** | **FastAPI + Uvicorn** (Caddy/Nginx arkası) | Aşama 1'de `studio.py`'deki stdlib sunucu korunabilir; Aşama 4'te OAuth 2.1, OpenAPI şeması, multipart medya yükleme ve uzak Streamable HTTP MCP için FastAPI'ye geçiş maliyeti düşüktür (~1–2 gün). |
| Veritabanı | **SQLite (`WAL` + `BEGIN IMMEDIATE`)** | **PostgreSQL 16+** (`SELECT ... FOR UPDATE SKIP LOCKED` + RLS) | Tek makinede SQLite sıfır bakım ve ACID sağlar. Çoklu worker, eşzamanlı analitik yazımı ve müşteri veri izolasyonu (Row-Level Security) başladığında PostgreSQL zorunlu olur. |
| Arayüz | Mevcut sade **HTML + Vanilla JS (`web/`)** | Aşama 5–6'ya kadar Vanilla JS / HTMX; SPA yalnızca karmaşık analitik/inbox gerektirirse | Mevcut arayüz hızlı, bağımlılıksız ve bakım maliyeti sıfırdır; erken React/Next.js geçişi gereksiz karmaşıklık yaratır. |
