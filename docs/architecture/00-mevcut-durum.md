# 00 — Mevcut Durum Analizi (`synax-instagram-automation`)

**İnceleme Tarihi:** 14 Aralık 2026  
**İncelenen Depo:** `/Users/o.farukaydin/Desktop/AI MODELLER/YAZILIM_PROJELERI/synax-instagram-automation` (`main` dalı)

---

## 1. Depo & Git Durumu

Depo iki ayrı dönemin kodunu bir arada barındırmaktadır:
1. **Eski Komut Satırı Araçları (9 Aralık 2026):** `ig_client.py`, `scheduler.py`, `ai_caption.py`, `content_queue.example.json`, `tests/test_instagram.py`.
2. **Yeni Yerel Social Studio Prototipi (14 Aralık 2026 — izlenmeyen/değiştirilmiş çalışma ağacı):** `studio.py`, `studio_store.py`, `studio_providers.py`, `studio_mcp.py`, `mcp_config.py`, `archive_metricool.py`, `web/`, `checks/mcp_smoke.py`, `tests/test_studio.py`, `DESIGN.md`, `STUDIO_KULLANIM.md`.

> **Doğrulama Notu:** Önceki oturumda 18 Python testi ve `checks/mcp_smoke.py` geçtiği `STUDIO_KULLANIM.md` içinde raporlanmıştır. Bu mimari turda uygulama koduna dokunulmamış ve testler yeniden koşturulmamıştır; bu nedenle mevcut çalıştırma durumu tarihsel kanıt kabul edilir.

---

## 2. Bileşen Envanteri ve Teknik Değerlendirme

| Bileşen | Rol | Güçlü Yönler | Eksikler / Riskler |
|---|---|---|---|
| `studio_store.py` (288 satır) | SQLite (`WAL`, `foreign_keys=ON`) veri katmanı, `channels`, `posts`, `events` tabloları | `BEGIN IMMEDIATE` atomik `claim()`, `source_key UNIQUE` ile yinelenmeyen Metricool aktarımı, `external_cleared` zorunluluğu, saat dilimi zorunluluğu (`ZoneInfo`), YouTube `madeForKids` açık boolean kontrolü | Tek kullanıcılı şema (`workspace_id` / `user_id` yok), onaylanan içerik özeti (content hash) yok, onay sonrası düzenleme koruması eksik, worker lease/heartbeat yok, token/OAuth tablosu yok |
| `studio_providers.py` (227 satır) | `BufferPublisher` + `MetaPublisher` + `deliver_one()` | Mutasyonlarda kör retry yapmaması (`Rejected` vs belirsiz `RuntimeError` ayrımı), `NoRedirect` koruması, `preflight()` kontrolü, 1 saatten fazla geciken gönderiyi topluca yayınlamaması | Buffer'a sıkı bağlı (`provider DEFAULT 'buffer'`), Meta PNG→JPEG dönüşümü ve medya barındırma yok, Meta Story kapalı, TikTok/YouTube doğrudan adaptörü yok, `wait_ready()` içinde `6 × 60s` senkron bloklama, canlı yayın doğrulaması yapılmamış |
| `studio.py` (220 satır) | `127.0.0.1:8787` yerel HTTP sunucusu + CLI (`init`, `serve`, `worker`, `recover`, `configure`, `import-metricool`) | `access.key` (`0o600`), `hmac.compare_digest`, `HttpOnly; SameSite=Strict` çerez, sıkı CSP, `Host`/`Origin` yerel doğrulama, `fcntl.flock` tek-worker kilidi | İnternete açılmaya hazır değil (`ThreadingHTTPServer`, HTTPS yok, çok kullanıcılı oturum/RBAC yok, rate limit yok), `fcntl.flock` yalnızca aynı makinedeki süreçleri korur |
| `studio_mcp.py` (59 satır) | Resmi `FastMCP` stdio köprüsü (`list_accounts`, `list_calendar`, `get_post`, `create_draft`) | Sadece okuma + taslak oluşturma; onay ve yayın aracı yok; prompt injection uyarısı docstring'de açık | Doğrudan `Store` çağırıyor (uygulama servisi katmanı yok); uzak HTTPS/OAuth 2.1 desteği yok; `workspace_id` yetki bağlamı yok |
| `ig_client.py` & `scheduler.py` | Önceki CLI araçları | `ig_client.py` içinde `get_account_insights` ve `reply_to_comment` taslakları var | `ig_client.py` token'ı URL query string'de geçiriyor (`GET`), container durum kontrolü (`wait_ready`) yapmadan `media_publish` çağırıyor, `v21.0` sabit, `scheduler.py` JSON dosyası üzerinden kilitsiz çalışıyor. **Üretim mimarisinde kullanılmamalı; referans/arşiv olarak bırakılmalı.** |
| `web/` (`index.html`, `studio.css`, `studio.js`) | Sade takvim & önizleme arayüzü | Harici CDN/font yok, gerçek durum rozetleri (`external`, `draft`, `pending`, `submitted`, `uncertain`, `published`) | Medya yükleme arayüzü, OAuth bağlama akışı, analitik ekranı ve çoklu çalışma alanı seçicisi yok |

---

## 3. Yedek ve Göç Envanteri (Korunan Veriler)

- `migration/metricool-brands-2026-12-14.json`: **4 marka** (`AcilYandal.com`, `Acil Sarı Seron`, `THE APBA`, `theapba`).
- `migration/metricool-posts-2026-12-14.json`: **13 Instagram kaydı** (`POST` türü) — ilk anlık görüntüde **1 `PUBLISHED`, 12 `PENDING`**.
- `data/metricool-media/`: **130 PNG görsel** (17.646.280 bayt) + `manifest.json` (SHA-256 doğrulamalı).
- `data/studio.sqlite3`: Yerel SQLite çalışma veritabanı.

> **Kritik Göç İlkesi:** `migration/` ve `data/metricool-media/` ham yedekleri hiçbir aşamada silinmez. Canlı Metricool/Instagram durumu 14 Aralık 2026 anlık görüntüsünden sonra değişmiş olabileceğinden, aktarım sürecinde `PUBLISHED` veya sonradan platformda yayımlanmış kayıtlar asla otomatik kuyruğa alınmaz.

---

## 4. Buffer Bağımlılığını Kaldırma / İzole Etme Planı

Mevcut prototipte `BufferPublisher` varsayılan sağlayıcıdır (`channels.provider DEFAULT 'buffer'`). Bağımsız hedef mimaride:
1. **Aşama 1:** `meta_instagram` varsayılan doğrudan sağlayıcı olur; `BufferPublisher` `providers/legacy_buffer.py` altında **opsiyonel/eski adaptör** olarak izole edilir (yalnızca açıkça etkinleştirilirse yüklenir).
2. **Aşama 3 (YouTube + TikTok adaptörleri sonrası):** Buffer'a hiçbir zorunlu bağımlılık kalmaz; mevcut `external`/`submitted` kayıtları tarihsel audit için okunabilir kalarak `legacy_buffer` adaptörü devre dışı bırakılır.
