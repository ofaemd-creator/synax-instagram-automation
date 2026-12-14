# ADR-003: Medya Depolama, Geçici HTTPS Erişimi ve Token Şifreleme

**Durum:** Kabul Edildi (14 Aralık 2026)  
**Karar Verici:** SYNAX Social Studio Mimarisi

## Bağlam
1. Meta Instagram doğrudan yayın API'si (`POST /{ig-id}/media`), görsellerin **JPEG** formatında ve Meta sunucularının kullanıcı oturumu olmadan erişebileceği **herkese açık HTTPS URL** üzerinden sunulmasını zorunlu kılar (`data/metricool-media/` arşivi ise 130 adet PNG dosyasından oluşmaktadır).
2. Özel arşivi toptan herkese açmak gizlilik/telif riski doğurur.
3. OAuth access/refresh tokenları düz metin dosyada veya veritabanında tutulamaz; model bağlamına, loglara veya istemciye asla sızmamalıdır.

## Karar
1. **Taşınabilir Medya Depolama Arayüzü (`StorageBackend`):**
   - **Aşama 1–4:** Mevcut sunucunun yerel diski (`/var/lib/synax-social/media/{workspace_id}/{asset_id}/`) + Caddy/Nginx HTTPS üzerinden servis.
   - **Aşama 5–6:** Aynı arayüz arkasında S3 uyumlu nesne deposu (Cloudflare R2 / Hetzner Object Storage / Backblaze B2).
2. **Kısa Ömürlü İmzalı Yayın URL'si:** Özel arşiv doğrudan dizin listelemesine kapalıdır. Worker yayına başlarken yalnızca o `MediaAsset` ve türetilmiş platform varyantı (ör. `ig_1080.jpg`) için **HMAC-SHA256 imzalı, 30–60 dakika geçerli** tekil HTTPS URL (`/m/{token}`) üretir; Meta container `FINISHED` olduktan sonra URL geçerliliğini yitirir.
3. **Medya Doğrulama & SSRF Koruması:**
   - Yüklemede gerçek dosya türü magic bytes ile doğrulanır, boyut sınırları (görsel ≤8 MB, video platform limitine göre) ve Pillow/FFmpeg kaynak limitleri (piksel üst sınırı, süreç zaman aşımı, bellek sınırı) uygulanır.
   - Dış URL indirmelerinde özel IP blokları (`127.0.0.0/8`, `10.0.0.0/8`, `169.254.169.254`, `::1`, RFC1918) DNS çözümlemesi sonrası engellenir ve HTTP yönlendirmeleri kapalı tutulur.
4. **Token Şifreleme (Envelope / AEAD):**
   - Tüm `access_token` ve `refresh_token` değerleri veritabanına **AES-256-GCM** (veya `cryptography.Fernet` + `key_version`) ile şifrelenerek yazılır; `workspace_id + social_account_id` AAD (Associated Authenticated Data) olarak bağlanır.
   - Ana şifreleme anahtarı (`SYNAX_TOKEN_MASTER_KEY`) veritabanından ve repodan ayrı olarak yalnızca sunucu kök izinli ortam dosyasında (`0600`) veya KMS'te saklanır; `key_version` ile sıfır kesintili anahtar rotasyonu desteklenir.
   - Tokenlar asla HTTP yanıtına, MCP çıktısına, loglara veya audit olaylarına yazılmaz.

## Sonuçlar
- **Artılar:** Sıfır ek depolama faturasıyla Aşama 1'de hemen canlı Instagram yayını mümkün olur; özel arşiv korunur; ileride S3/R2'ye geçiş tek adaptör değişikliğidir.
- **Eksiler:** Yerel disk kullanıldığı sürece sunucu disk yedeklemesi (restic/borg) zorunludur.
