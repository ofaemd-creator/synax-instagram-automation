# 03 — Yayın Durum Makinesi ve Teslim Güvenilirliği

---

## 1. Yaşam Döngüsü Diyagramı

```mermaid
stateDiagram-v2
    [*] --> external_active : Metricool aktarımı (PENDING)
    [*] --> draft : Yeni taslak (Web / MCP)
    external_active --> draft : external-cleared (kullanıcı kanıtlı not)
    draft --> awaiting_approval : İncelemeye gönder
    draft --> scheduled : Tek-adım onay (sahip/owner)
    awaiting_approval --> scheduled : Onay (Approval + content_sha256)
    awaiting_approval --> draft : Red / Düzenleme
    scheduled --> draft : Duraklat / İçerik veya Medya Değişti (onay geçersiz!)
    scheduled --> cancelled : İptal (lease öncesi)
    scheduled --> preparing : Worker lease + fencing_token aldı
    preparing --> publishing : Preflight + medya hazır
    preparing --> failed : Kesin red (4xx / medya bozuk / >60dk gecikme)
    preparing --> needs_user_action : Token iptali / TikTok kullanıcı tamamlama
    preparing --> cancelled : İptal bayrağı görüldü (mutasyon öncesi)
    publishing --> published : Sağlayıcı onayladı + remote_id doğrulandı
    publishing --> failed : Kesin 4xx reddi
    publishing --> uncertain : Timeout / 5xx / worker çökmesi (KÖR RETRY YOK)
    publishing --> needs_user_action : TikTok inbox/taslak aktarıldı
    uncertain --> published : Uzlaştırma / Kullanıcı doğrulaması (remote_id ile)
    uncertain --> failed : Uzlaştırma / Kullanıcı doğrulaması (yayımlanmadığı kanıtlı)
    failed --> draft : Düzelt & yeni onay
    needs_user_action --> published : Kullanıcı platformda tamamladı & doğrulandı
    needs_user_action --> cancelled : Kullanıcı vazgeçti
```

---

## 2. Geçiş Tablosu (Koşul, Aktör ve Kalıcı Kanıt)

| Geçiş | İzinli Aktör | Ön Koşul | Kalıcı Kanıt |
|---|---|---|---|
| `external_active -> draft` | `owner`/`approver` | Kaynak sistemde (Metricool) kaldırıldığına dair >=10 karakter açıklama | `content_items.source_ownership_status='external_cleared'` + `audit_events` |
| `draft/awaiting_approval -> scheduled` | `owner`/`approver` (MCP yasak!) | `scheduled_at_utc > now()`, `oauth_connections` sağlıklı, `source_ownership_status != external_active`, YouTube için `madeForKids` açık boolean | Aynı ACID işleminde `approvals` satırı (`approved_content_sha256`) + `scheduled_publications` satırı |
| `scheduled -> draft` (Onay İptali) | `user` veya `system` | İçerik (`caption`, `kind`, `media_order_json`, `platform_metadata_json`), hedef `social_account_id` veya `scheduled_at_utc` değiştiğinde | Eski `Approval.decision='revoked'`, `scheduled_publications.approval_id=NULL`, `audit_events(approval_invalidated)` |
| `scheduled -> preparing` | `delivery` worker | `scheduled_at_utc <= now()`, `content_sha256 == approved_content_sha256`, aktif `lease_expires_at` yok veya süresi dolmuş | `lease_owner`, `lease_expires_at = now+120s`, `fencing_token = fencing_token + 1`, `delivery_attempts` satırı |
| `preparing -> publishing` | Aynı `fencing_token`'lı worker | Gecikme `<= 3600s` (1 saat), preflight OK, medya doğrulandı, iptal bayrağı yok | `delivery_attempts` güncellemesi + `audit_events(publishing_started)` |
| `publishing -> published` | Worker veya Uzlaştırıcı | Platform API'si yayın kimliği döndürdü VE okuma çağrısıyla doğrulandı (yalnızca "kabul edildi" değil!) | `remote_post_id`, `remote_permalink`, `provider_checkpoints`, `audit_events` |
| `publishing -> uncertain` | Worker veya Watchdog | Mutasyon çağrısı sonrası ağ kopması, HTTP `408`/`429`/`5xx` veya worker çökmesi | `last_error_code`, `provider_checkpoints`, `outbox_events(reconcile_uncertain)` |
| `publishing/preparing -> needs_user_action` | Worker | OAuth token iptal edilmiş, hesap izin kaybı veya TikTok kullanıcı tamamlama akışı | `last_error_code`, `notifications` kaydı, `provider_checkpoints` |

---

## 3. Onayın Geçersiz Kalma Kuralları

Onay (`Approval`) bir **anlık sözleşmedir**. Aşağıdaki 4 alandan herhangi biri değiştirilirse sistem onay kaydını otomatik `revoked` yapar ve yayını `draft` durumuna çeker:
1. `PostVariant.caption`, `kind`, `platform_metadata_json` veya `media_order_json` değişimi (`content_sha256` değişir).
2. Hedef `SocialAccount` değişimi.
3. `scheduled_at_utc` değişimi (kullanıcının onayladığı tarih dışına kayma).
4. İlgili `MediaAsset` dosyasının değiştirilmesi (immutability ilkesiyle medya dosyası zaten değiştirilemez, yeni asset eklenir).

---

## 4. Eşzamanlılık, Kilit/Lease, Heartbeat ve Eski Worker Riski

- **Tek İş Alma (Claim):** SQLite'ta `BEGIN IMMEDIATE` içinde, PostgreSQL'de `SELECT ... FOR UPDATE SKIP LOCKED` ile yalnızca 1 worker bir `ScheduledPublication` satırını `preparing` yapabilir.
- **Lease + Heartbeat:** Worker işi aldığında `lease_expires_at = now + 120s` yazar ve her 30 saniyede `WHERE id=? AND lease_owner=? AND fencing_token=?` koşuluyla lease yeniler.
- **Eski Worker (Split-Brain / Zombie Worker) Riski:** Bir worker GC/ağ duraksaması yüzünden lease'ini kaybederse ve başka bir worker işi devralırsa, her kritik yazım öncesi (`preparing -> publishing`, `media_publish` öncesi) DB'de `fencing_token` kontrolü yapılır. `fencing_token` uyuşmazsa eski worker **yayın isteğini göndermeden kendini durdurur**.
- **Çökme Sonrası Kurtarma:** Süresi dolmuş lease'li bir kayıt `preparing` aşamasındaysa (dış mutasyon öncesi) ve `provider_checkpoints` boşsa güvenli biçimde `failed` veya kullanıcıya uyarı verilir; `publishing` aşamasındaysa veya `provider_checkpoints` doluysa **asla otomatik tekrar yayınlanmaz**, doğrudan `uncertain` durumuna alınır ve uzlaştırma akışı çalışır.

---

## 5. Idempotency, Retry Politikası ve Uç Durumlar

- **Yerel Idempotency Anahtarı:** `sha256(workspace_id + social_account_id + post_variant_id + approved_version + scheduled_at_utc)` (`UNIQUE(workspace_id, idempotency_key)`).
- **Exactly-Once Gerçeği:** Meta Instagram ve YouTube `media_publish` / `videos.insert` için uçtan uca evrensel idempotency anahtarı sunmaz. Bu nedenle **uçtan uca exactly-once vaat edilmez**; tasarım **at-most-once-by-default + checkpoint uzlaştırma** ilkesiyle çift yayını önler.
- **Ayrıştırılmış Retry Politikası:**
  - **Güvenli Okumalar (`GET` preflight, container `status_code`, insights, uzlaştırma):** Üstel bekleme + jitter ile en fazla 3 deneme (`429`/`5xx`/timeout).
  - **Yan Etkili Mutasyonlar (`POST /media_publish`, `videos.insert` finalizasyon):** **Sıfır kör retry!** Timeout/5xx durumunda `uncertain` yapılır, `provider_checkpoints` üzerinden okuma ile uzlaştırılır; sonuç hâlâ belirsizse kullanıcı doğrulaması istenir.
- **Özel Uç Durumlar:**
  - **Kota Dolması (`429` / YouTube upload bucket):** İş `failed` (`error_class=quota_exceeded`) veya kullanıcı tercihiyle ertesi güne yeniden onay kuyruğuna alınır; bildirim üretilir.
  - **Token İptali (`401` / Meta OAuth error 190):** `oauth_connections.health_status='revoked'`, bekleyen iş `needs_user_action`, kullanıcıya acil yeniden bağlanma bildirimi.
  - **Gecikmiş Yayın (>60 dk):** Toplu sel yayını (thundering herd) yasaktır; 60 dakikadan fazla gecikmiş kayıtlar yayınlanmaz, `failed(stale_schedule)` olur ve yeni saatle onay ister.
  - **İptal–Yayın Yarışı:** Kullanıcı `scheduled` veya `preparing` aşamasında iptal isterse `cancel_requested_at` yazılır. Worker `media_publish` öncesi son milisaniyede `cancel_requested_at` kontrolü yapar; mutasyon başlamışsa yarış sonucu `audit_events`'te açıkça (`cancelled_before_publish` veya `published_before_cancel_applied`) kaydedilir.
  - **Saat Dilimi & DST:** Her kayıt hem `scheduled_at_utc` hem `scheduled_timezone` (IANA, ör. `Europe/Istanbul`) saklar; `due` karşılaştırması daima UTC üzerinden yapılır.
