# 07 — Sunucu, Maliyet ve İşletim Tasarımı

---

## 1. Alan Adı ve Dağıtım Stratejisi

- **Yeni Domain Gerekmez:** Mevcut `synaxcode.com` alan adının alt alanı olarak **`social.synaxcode.com`** (ve Aşama 4'te deneme ortamı için `staging-social.synaxcode.com`) kullanılması önerilir.
- **Ters Vekil & HTTPS:** Caddy (otomatik Let's Encrypt TLS) veya Nginx + Certbot. Tüm trafik zorunlu HTTPS (`HSTS`, sıkı CSP, rate limiting).
- **Süreç Yönetimi (`systemd`):**
  1. `synax-social-api.service` — FastAPI/Uvicorn (`127.0.0.1:8790` → Caddy HTTPS).
  2. `synax-social-worker.service` — Yayın işçisi (`delivery`, tek veya kontrollü çoklu worker).
  3. `synax-social-poller.service` — Uzlaştırma, OAuth token yenileme (süre dolmadan 7 gün önce), analitik anlık görüntü çekimi.

---

## 2. Şeffaf Maliyet Ayrımı

> **Temel Gerçek:** Buffer, Metricool veya Zernio gibi aylık yazılım aboneliklerinin kalkması **toplam maliyetin sıfırlanması anlamına gelmez**. Barındırma, yedekleme, medya trafiği ve isteğe bağlı AI kullanımı ayrı bütçe kalemleridir. Kullanıcı sayısı ve mevcut sunucu kapasite payı bu turda kesin ölçülmediği için aşağıdaki rakamlar `[VARSAYIM]` ve piyasa aralığı olarak verilmiştir.

| Maliyet Kalemi | Seçenek A: Mevcut Sunucuya Kurulum *(Aşama 1–3)* | Seçenek B: Ayrı VPS *(Aşama 4+ / Önerilen)* | Açıklama |
|---|---|---|---|
| **Sunucu (Compute)** | **\$0 ek/ay** *(Mevcut VPS kaynak payı uygunsa)* | **\$6 – \$18 / ay** *(2 vCPU, 4 GB RAM, 40–80 GB NVMe — Hetzner/DigitalOcean/Hostinger)* | `[VARSAYIM]` Mevcut VPS üzerinde AI modeli (Ollama) çalışıyorsa RAM baskısı oluşabilir; Aşama 4'ten itibaren PostgreSQL + FFmpeg için ayrı 4 GB VPS önerilir. |
| **Domain & TLS** | **\$0 ek/ay** (`social.synaxcode.com` + Let's Encrypt) | **\$0 ek/ay** | Mevcut alan adının alt alanı kullanılır. |
| **Medya & Yedek Depolama** | **\$0 – \$2 / ay** (Yerel disk + şifreli offsite yedek) | **\$1 – \$5 / ay** (Cloudflare R2 / Hetzner Object Storage, 10–100 GB) | 130 görsellik mevcut arşiv ~17.6 MB'tır; video/Reels arttıkça nesne deposuna geçiş maliyeti çok düşüktür. |
| **Platform API Ücretleri** | **\$0 / ay** (Meta IG, YouTube Data API, TikTok API ücretsiz kota dahilinde) | **\$0 / ay** (kota dahilinde) | Resmi platform API'leri erişim ücreti almaz; ancak ticari ölçekte inceleme/denetim uyumu gerekir. |
| **İsteğe Bağlı AI (LLM) Maliyeti** | **\$0 / ay** (Codex/Claude/Gemini CLI kullanıcının kendi aboneliği; takvim/worker LLM çağırmaz) | **\$0 – \$30+ / ay** *(yalnızca sunucu içi otomatik caption/görsel üretimi açılırsa)* | Çekirdek takvim ve yayın kuyruğu LLM'den tamamen bağımsızdır. |
| **Tahmini Aylık Toplam** | **\$0 – \$2 / ay** *(mevcut sunucu paylaşımlı)* | **\$7 – \$23 / ay** *(AI hariç, bağımsız üretim)* | Buffer/Metricool çoklu hesap aboneliklerine kıyasla tam kontrol + öngörülebilir altyapı maliyeti. |

---

## 3. Medya İşleme ve Güvenlik Kaynak Sınırları

- **Görsel Dönüşümü (Pillow):** Maksimum dosya boyutu `15 MB` giriş → `≤8 MB` JPEG çıktı; `Image.MAX_IMAGE_PIXELS` sınırı (decompression bomb koruması); işlem başına `10 sn` zaman aşımı.
- **Video Doğrulama/İşleme (FFmpeg):** Maksimum dosya boyutu platform limitine göre (IG Reels/YouTube); `ffprobe` ile codec/süre/çözünürlük kontrolü; ayrı alt süreçte `CPU/RAM/timeout` sınırı (`systemd` veya `resource.setrlimit`).
- **Dış URL İndirme (SSRF Koruması):** Yalnızca `https://`, DNS çözümlemesi sonrası özel/loopback/link-local IP blokları reddedilir, HTTP yönlendirmeleri kapalı (`NoRedirect`), maksimum indirme boyutu katı sınırlıdır.

---

## 4. İşletim, İzleme ve Yedekleme / Geri Yükleme

1. **Veritabanı Yedeği:**
   - SQLite aşamasında: günlük `sqlite3 ... "VACUUM INTO ..."` + şifreli offsite kopya.
   - PostgreSQL aşamasında: günlük `pg_dump --format=custom` + WAL arşivleme (point-in-time recovery).
2. **Medya & Ham Arşiv Yedeği:** `migration/` ve `data/metricool-media/` salt-okunur arşiv olarak korunur; yeni yüklenen medya günlük artımlı (`restic`/`rclone`) yedeklenir.
3. **Geri Yükleme Tatbikatı:** Çeyrek dönemlik izole test ortamında DB + medya geri yükleme denemesi yapılır; geri yüklenen test ortamında **worker asla canlı tokenlarla başlatılmaz** (`DRY_RUN=1`).
4. **Proaktif Uyarılar (`operations`):**
   - OAuth token bitimine 7 gün ve 48 saat kala uyarı.
   - Herhangi bir kayıt `uncertain` veya `needs_user_action` durumuna geçtiğinde anında bildirim (e-posta/Telegram).
   - Worker heartbeat 2 dakikadan uzun süre kesilirse sağlık alarmı.
