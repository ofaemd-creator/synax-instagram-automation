# 06 — Aşamalı Uygulama Planı ve Zorunlu Test Matrisi

> **Tahmin Notu:** Efor aralıkları tek kıdemli geliştirici varsayımıyla yalnızca yazılım geliştirme emeğini gösterir. **Meta App Review, Google OAuth/YouTube Audit ve TikTok Client Audit inceleme süreleri** platformlara bağlıdır (günler–haftalar) ve geliştirme eforundan ayrı tutulmuştur.

---

## 1. Aşamalı Yol Haritası

| Aşama | Hedef | Değişecek Dosya / Modüller | Bağımlılıklar | Çalıştırılabilir Testler | Canlı Kanıt Gereksinimi | Geri Dönüş (Rollback) | Tamamlanma Ölçütü | Tahmini Efor |
|---|---|---|---|---|---|---|---|---|
| **0** | Mevcut durum, resmî API uygunluğu ve mimari kararlar | `docs/architecture/**` | Yok | Doküman ve şema tutarlılık incelemesi | Yok (kod değişikliği yok) | Gerekmez | 11 mimari belge tamamlandı | Tamamlandı |
| **1** | **Instagram Tek Hesap Dikey Dilim (`@acilyandal`)**: modüler çekirdek, yeni şema (`workspace_id`, `approvals`, `leases`, `checkpoints`), medya JPEG dönüşümü + imzalı HTTPS, şifreli token, tek onaylı görsel yayını + uzak doğrulama | `app/` (`identity`, `accounts`, `content`, `scheduling`, `delivery`, `providers/meta_instagram.py`, `providers/legacy_buffer.py`, `ai_gateway`, `operations`), `migrations/0001_init.sql`, `web/` | Meta Developer App + profesyonel `@acilyandal` IG hesabı + HTTPS medya sunumu (mevcut VPS alt alanı) | 10 zorunlu senaryonun tamamı (unit + mock + SQLite eşzamanlılık + MCP smoke) | `@acilyandal` hesabına 1 onaylı JPEG gönderinin zamanında yayını ve `GET /{remote_id}?fields=permalink` doğrulaması | Eski `data/studio.sqlite3` yedeği ve `studio.py` korunur; worker durdurulup eski sürüme dönülebilir | Tek onaylı IG görsel gönderisi Buffer olmadan zamanında yayımlanıp uzaktan doğrulandı | **5–8 iş günü** *(Varsayım: Meta App erişimi hazır)* |
| **2** | Çoklu Instagram hesabı, Carousel (2–10) & Reels, OAuth bağlantı sağlığı/yenileme, temel Insights anlık görüntüleri | `accounts/`, `content/media_pipeline.py`, `providers/meta_instagram.py`, `analytics/`, `web/` | Aşama 1 canlı kanıtı + FFmpeg (Reels doğrulama) | Carousel sıra testi, Reels container polling testi, token yenileme/iptal testi, insights snapshot testi | Canlı 1 Carousel + 1 Reels yayını + canlı Insights kaydı | Özellik bayrağıyla (`ENABLE_REELS`, `ENABLE_CAROUSEL`) kapatılabilir | Çoklu IG hesabı ve Carousel/Reels + temel analitik çalışıyor | **5–7 iş günü** |
| **3** | **YouTube Data API v3** doğrudan adaptörü (resumable upload, `madeForKids`) + **TikTok** `video.upload` (`needs_user_action` kullanıcı tamamlama yolu) + Legacy Buffer emekliye ayrılması | `providers/youtube_v3.py`, `providers/tiktok_api.py`, `content/`, `delivery/`, `web/` | Google Cloud OAuth projesi (`youtube.upload`), TikTok Developer uygulaması (`video.upload`) | Resumable upload kesinti testi, `madeForKids` zorunluluk testi, TikTok `needs_user_action` akış testi | 1 canlı YouTube `unlisted` video yüklemesi + işlenme doğrulaması; TikTok sandbox/taslak doğrulaması | `legacy_buffer` adaptörü silinmeden pasife alınır | YouTube doğrudan çalışıyor; TikTok güvenli kullanıcı tamamlama yolunda; Buffer bağımlılığı sıfır | **6–10 iş günü** *(Platform inceleme süresi hariç)* |
| **4** | Sunucuda sürekli çalışma (`systemd`), **SQLite → PostgreSQL** göçü, HTTPS (`social.synaxcode.com`), özel staging ortamı, **Uzak Streamable HTTP MCP (OAuth 2.1)** | `migrations/pg/`, `scripts/migrate_sqlite_to_pg.py`, `deploy/systemd/`, `deploy/caddy/`, `ai_gateway/remote_mcp.py` | Mevcut VPS veya yeni VPS + DNS kaydı (`social.synaxcode.com`) | PG `SKIP LOCKED` eşzamanlı worker testi, göç checksum testi, OAuth 2.1 + RFC 9728/8707 MCP testi | `https://social.synaxcode.com/health` + uzak MCP istemcisi ile canlı taslak oluşturma | Worker durdurulur, soğuk SQLite yedeğine geri dönülür | Sunucuda 7/24 çalışan worker + güvenli uzak MCP aktif | **6–9 iş günü** |
| **5** | Analitik raporlar, izinlerin elverdiği yorum/DM kutusu, yayın saati önerileri (istatistiksel, LLM zorunlu değil) | `analytics/`, `providers/` (webhooks/comments), `web/` | Meta yorum/DM izinleri (App Review) + 30+ günlük `analytics_snapshots` verisi | Snapshot pencere hesapları, webhook imza doğrulama, 24 saat DM pencere kuralı testi | Canlı insights raporu + test yorumu okuma/yanıtlama | Modül bayrakları (`ENABLE_INBOX`) ile bağımsız kapatılabilir | Raporlar, öneriler ve izinli etkileşim kutusu çalışıyor | **7–10 iş günü** *(App Review hariç)* |
| **6** | **Ticari Çok Müşterili Ürün:** tam RBAC, PostgreSQL RLS, S3/R2 medya, faturalama/limitler, Meta/Google/TikTok ticari incelemeleri | `identity/`, `storage/s3_backend.py`, `billing/`, `web/` | Meta Business Verification + App Review, Google OAuth Verification + YouTube Audit, TikTok Client Audit | Çapraz-tenant izolasyon penetrasyon testleri, yük/kota testleri, yedek geri yükleme tatbikatı | En az 2 ayrı çalışma alanıyla uçtan uca izole canlı yayın testi | Yeni müşteri kaydı kapatılıp kişisel tenant korunur | Müşteriye açılmaya hazır, tam izole SaaS | **10–15 iş günü** *(Resmî platform incelemeleri hariç)* |

---

## 2. Zorunlu Test Senaryoları ve Kanıt Ayrımı

Her aşamanın kapanış raporunda **Mock Test**, **Gerçek API Sandbox Testi** ve **Gerçek Canlı Yayın Kanıtı** birbirinden **kesinlikle ayrı** raporlanır; mock başarısı canlı yayın kanıtı sayılmaz.

| # | Zorunlu Senaryo | Mock / Birim Test | Gerçek API Sandbox | Gerçek Canlı Kanıt |
|---|---|---|---|---|
| 1 | Zamanı gelen tek onaylı içerik doğru hesaba bir kez gönderilir | `test_single_approved_due_publishes_once` | Meta test hesabı | `@acilyandal` 1 canlı gönderi + `permalink` |
| 2 | Onaysız veya onaydan sonra değiştirilmiş içerik gönderilmez | `test_unapproved_or_mutated_content_hash_blocked` | — | — |
| 3 | İki worker aynı işi alamaz; çökme sonrası sonuç araştırılmadan tekrar edilmez | `test_concurrent_claim_and_fencing_token_crash_recovery` | — | 2 paralel worker süreciyle doğrulama |
| 4 | Sağlayıcı isteği kabul ettikten sonraki timeout çift yayına yol açmaz | `test_post_mutation_timeout_moves_to_uncertain_and_reconciles` | Simüle timeout + gerçek `GET` uzlaştırma | — |
| 5 | Token iptali ve kota dolması doğru durum/bildirim üretir | `test_revoked_token_needs_user_action_and_quota_failed` | İptal edilmiş test tokenı | — |
| 6 | Saat dilimi, DST geçişleri ve >60 dk biriken gecikmiş içerikler kontrol edilir | `test_timezone_dst_and_stale_schedule_guard` | — | — |
| 7 | İptal isteği ile worker yarışının sonucu açık ve izlenebilir olur | `test_cancel_vs_worker_race_audited` | — | — |
| 8 | Başka çalışma alanının hesabı/içeriği okunamaz veya yayımlanamaz | `test_cross_workspace_isolation_http_and_mcp` | — | Aşama 6'da 2 canlı tenant |
| 9 | Aktarımın yeniden çalışması kopya üretmez; yayımlanmış kayıt korunur | `test_metricool_reimport_idempotent_preserves_published` | — | 13 kayıt / 130 görsel yedeğiyle doğrulama |
| 10 | MCP araçları onay/yayın yapamaz ve token sızdırmaz | `test_mcp_read_and_draft_only_no_secrets` | `checks/mcp_smoke.py` | Uzak MCP OAuth 2.1 smoke testi (Aşama 4) |
