# SYNAX Instagram Automation Studio (`synax-instagram-automation`)

Resmi **Meta Instagram Graph API** tabanlı, sıfır harici bağımlılıklı, **SYNAX 2.0 AI** destekli Instagram içerik yayınlama, zamanlama, yorum yanıtlayıcı ve analitik otomasyon motoru.

## Özellikler
- **Resmi Meta Instagram Graph API (`ig_client.py`):**
  - Tekli Gönderi (**Photo Post**), Çoklu Kaydırmalı (**Carousel**) ve **Reels** yayınlama (container → durum kontrolü → publish).
  - Hesap ve gönderi istatistikleri (**Insights**: erişim, etkileşim, gösterim).
  - Güvenli anahtar kelime tabanlı yorum yanıtlayıcı (**Comment Auto-Reply**).
- **SYNAX 2.0 AI Caption & Hashtag Üretici (`ai_caption.py`):** Konuya özel Türkçe/İngilizce vurucu Instagram açıklaması ve hashtag seti üretir.
- **Zamanlanmış İçerik Kuyruğu (`scheduler.py`):** `content_queue.json` içindeki zamanı gelen gönderileri cron/CI üzerinden otomatik yayınlar (`--dry-run` destekli).
- **Sıfır Bağımlılık:** Yalnızca Python 3.10+ standart kütüphanesi.

## Hızlı Kurulum

```bash
git clone https://github.com/ofaemd-creator/synax-instagram-automation.git
cd synax-instagram-automation

cp .env.example .env
# .env içine Meta Instagram Graph API token ve IG Business Account ID bilgilerini gir

# 1. AI ile açıklama üret
python3 ai_caption.py "SYNAX AI 2.0 lansmanı"

# 2. Kuyruğu test et (yayınlamadan dry-run)
python3 scheduler.py --queue content_queue.example.json --dry-run

# 3. Zamanı gelen gönderileri yayınla
python3 scheduler.py --queue content_queue.json
```

## Testleri Çalıştırma
```bash
python3 -m unittest discover -s tests -v
```

## Güvenlik & Politika Uyumu
- Yalnızca resmi **Meta Instagram Graph API** kullanır; şifre saklamaz, yetkisiz scraping veya spam yapmaz.
- Tüm tokenlar `.env` üzerinden okunur, repoya kesinlikle gömülmez.

## Lisans
Apache-2.0 — Dr. Ömer Faruk Aydın ([synaxcode.com](https://synaxcode.com))
