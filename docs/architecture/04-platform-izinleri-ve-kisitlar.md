# 04 — Doğrudan Platform Bağlantıları, İzinler ve Kısıtlar

**Doğrulama Tarihi:** 14 Aralık 2026  
**Kural:** Yalnızca resmî platform geliştirici belgeleri kanıt kabul edilir; üçüncü taraf blogları izin kanıtı sayılmaz.

---

## 1. Instagram (Meta Instagram Platform)

### Giriş Akışları Karşılaştırması
| Akış | Graph Host | Temel Yayın İzni | Facebook Sayfası Şartı | `@acilyandal` İçin Uygunluk |
|---|---|---|---|---|
| **Instagram Login (Business Login for Instagram)** | `graph.instagram.com` | `instagram_business_basic`, `instagram_business_content_publish` | **Gerekmez** (yalnızca Profesyonel — Business/Creator IG hesabı) | **Aşama 1 birincil öneri** (Facebook Sayfası bağımlılığı olmadan en temiz yol) |
| **Facebook Login for Business** | `graph.facebook.com` | `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement` | **Zorunlu** (IG profesyonel hesabı bir FB Sayfasına bağlı olmalı) | Alternatif (mevcut hesap zaten FB Sayfasına bağlıysa) |
| **Unified Login** | Yapılandırmaya göre | Standart `instagram_*` izin seti | İstemci akışına göre her iki girişi tek akışta sunar | **Aşama 6 (ticari ürün)** için önerilen müşteri bağlama deneyimi |

> **Kritik Kural:** Instagram Login (`graph.instagram.com`) ile alınan token ve hesap kimliği, Facebook Login (`graph.facebook.com`) ile alınan token/kimlik yerine **kesinlikle kullanılamaz**. `OAuthConnection.login_flow` ve `graph_host` alanları bu ayrımı veritabanı seviyesinde kilitler.

- **Kişisel Kullanım vs. Ticari Açılım:** Uygulama sahibi/geliştirici/test kullanıcısı rollerindeki kendi hesapları için Meta App Review öncesi geliştirme/test erişimiyle doğrulama yapılabilir; dış müşterilere açıldığında **Meta App Review** (ekran kaydı, gizlilik politikası, veri silme ucu, işletme doğrulaması) zorunludur.
- **Yayın Kısıtları:** Doğrudan görsel gönderileri **JPEG** ve Meta sunucularının erişebileceği herkese açık **HTTPS URL** gerektirir. İki adımlı akış (`POST /{ig-id}/media` → `status_code=FINISHED` → `POST /{ig-id}/media_publish`) zorunludur.

---

## 2. TikTok (Content Posting API)

- **Kişisel Araç Kısıtı (Kritik):** TikTok **Content Sharing Guidelines**, yalnızca kendi veya ekibinin hesaplarına içerik yükleyen özel araçları Direct Post (`video.publish`) için **kabul edilmeyen kullanım** kapsamına alır. Kişisel aracımızın halka açık otomatik yayın (`PUBLIC_TO_EVERYONE`) onayı alacağı **varsayılmamalıdır**.
- **Denetim Öncesi (Unaudited) Durum:** Denetimden geçmemiş istemciler yalnızca `SELF_ONLY` (gizli) görünürlükte, özel (private) test hesaplarına ve 24 saatte en fazla 5 tekil kullanıcıya gönderim yapabilir (`403 unaudited_client_can_only_post_to_private_accounts`).
- **Aşama 3 Güvenli Yol (`needs_user_action`):** TikTok uygunluğu doğrulanana kadar:
  1. **`video.upload` (Inbox Draft):** Videoyu kullanıcının TikTok Gelen Kutusu'na taslak olarak aktarır; nihai gizlilik/etiket/yayın onayı kullanıcının resmi TikTok uygulamasında tamamlamasıyla gerçekleşir (`state = needs_user_action`).
  2. API izinleri alınmadan veya politika uygunluğu kesinleşmeden otomatik yayın vaat edilmez; ürünün amacı incelemeyi aşmak için farklı gösterilmez.
- **Ticari Ürün Aşaması (Aşama 6):** Gerçek dış kullanıcı kitlesi, `/creator_info/query/` gösterimi, ön-seçimsiz gizlilik kontrolü, AI/ticari içerik beyan kutuları ve sıfır zorunlu filigran uyumuyla resmi **TikTok API Client Audit** sürecine yeniden başvurulur.

---

## 3. YouTube (YouTube Data API v3)

- **Yükleme Akışı:** Google OAuth (`youtube.upload` kapsamı) + **Resumable Upload** (`uploadType=resumable` — büyük videolarda ağ kesintisinde kaldığı yerden devam).
- **Zorunlu Alanlar:** `snippet.title` (1–100 karakter), `snippet.categoryId`, `status.privacyStatus` (`private`/`unlisted`/`public`), **`status.selfDeclaredMadeForKids`** (kullanıcı tarafından açıkça seçilmiş boolean — varsayılan atanmaz!).
- **İşlenme Durumu:** Yükleme tamamlandıktan sonra `videos.list(part=status,processingDetails)` ile işlenme (`processingStatus=succeeded`) ve yayın durumu doğrulanır.
- **Güncel Kota & Denetim (14 Aralık 2026 doğrulaması):** `videos.insert` genel 10.000 birimlik havuzdan ayrı özel yükleme kovasında çalışır (doğrulanmamış projelerde varsayılan **100 `videos.insert`/gün**, çağrı başı 1 birim). Eski belgelerdeki otomatik zorunlu `private` kısıtı Google tarafından güncellenmiş olsa da, yüksek kota ve ticari ölçek için **YouTube API Services Audit and Quota Extension** süreci zorunludur.

---

## 4. Platform & Özellik Yetkinlik Matrisi

| İşlev | Gerekli İzin | Kişisel Kullanım | Ticari Kullanım | Uygulanabilirlik | Kullanıcı İşlemi | Test Kanıtı / Eksikliği | Resmî Kaynak |
|---|---|---|---|---|---|---|---|
| **IG Fotoğraf Yayını** | `instagram_business_content_publish` (veya `instagram_content_publish`) | Dev/Test rolü ile uygun (kendi pro hesabı) | Meta App Review + Business Verification gerekli | **Yüksek (Aşama 1)** | OAuth + Web onay | Mock test var; **canlı Meta testi eksik** | [Meta Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing) |
| **IG Carousel (2–10 görsel)** | Aynı yayın izni | Uygun | App Review gerekli | **Yüksek (Aşama 2)** | OAuth + sıralı JPEG + onay | Mock test var; **canlı test eksik** | [Meta Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing) |
| **IG Reels** | Aynı yayın izni | Uygun | App Review gerekli | **Yüksek (Aşama 2)** | Video kodlama + OAuth + onay | Mock test var; **canlı test eksik** | [Meta Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing) |
| **IG Story** | Aynı yayın izni (hesap uygunluğuna bağlı) | Kısıtlı / hesaba göre değişken | App Review + canlı doğrulama gerekli | **Orta (Aşama 2+)** | Canlı hesap uygunluk testi | **Kapalı; canlı test yok** | [Meta IG Overview](https://developers.facebook.com/documentation/instagram-platform/overview/) |
| **IG Insights (Analitik)** | `instagram_business_basic` + `instagram_manage_insights` | Uygun (pro hesap) | App Review gerekli | **Yüksek (Aşama 2/5)** | OAuth | `ig_client.py` taslağı var; **canlı test eksik** | [Meta IG Overview](https://developers.facebook.com/documentation/instagram-platform/overview/) |
| **IG Yorum & DM Kutusu** | `instagram_business_manage_comments`, `instagram_business_manage_messages` | Sınırlı test | Sıkı App Review + 24 saat mesaj penceresi | **Orta (Aşama 5)** | OAuth + webhook | **Canlı test yok** | [Meta IG Overview](https://developers.facebook.com/documentation/instagram-platform/overview/) |
| **YouTube Video / Shorts Yükleme** | `https://www.googleapis.com/auth/youtube.upload` | Uygun (varsayılan 100/gün kova) | OAuth Doğrulama + Compliance Audit | **Yüksek (Aşama 3)** | OAuth + `madeForKids` + onay | Şema doğrulaması var; **adaptör & canlı test yok** | [YouTube Uploading](https://developers.google.com/youtube/data/guides/uploading_a_video) / [Quota & Audits](https://developers.google.com/youtube/data/guides/quota_and_compliance_audits) |
| **YouTube Analytics** | `yt-analytics.readonly`, `youtube.readonly` | Uygun | OAuth Doğrulama | **Yüksek (Aşama 5)** | OAuth | **Henüz yok** | [YouTube Data API](https://developers.google.com/youtube/data/guides/quota_and_compliance_audits) |
| **TikTok Inbox Taslak Aktarımı** | `video.upload` | Değerlendirilebilir (kullanıcı tamamlamalı) | TikTok App Review | **Orta (Aşama 3 — `needs_user_action`)** | OAuth + TikTok uygulamasında manuel son onay | **Henüz yok; izin başvurusu doğrulanmadı** | [TikTok Get Started](https://developers.tiktok.com/docs/en/content-posting-api-get-started) |
| **TikTok Doğrudan Otomatik Yayın** | `video.publish` | **Kabul edilmiyor** (özel kişisel araç kısıtı) | Gerçek çok kullanıcılı ürün + tam UX Audit gerekli | **Düşük (Aşama 6'ya kadar KAPALI)** | Tam UX uyumu + resmi Audit | **Kapsam dışı (kişisel aşamada vaat edilmez)** | [TikTok Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines) |
