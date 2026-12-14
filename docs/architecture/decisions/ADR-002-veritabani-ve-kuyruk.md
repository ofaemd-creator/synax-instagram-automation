# ADR-002: Veritabanı, İş Kuyruğu ve SQLite → PostgreSQL Geçişi

**Durum:** Kabul Edildi (14 Aralık 2026)  
**Karar Verici:** SYNAX Social Studio Mimarisi

## Bağlam
Mevcut prototip SQLite (`WAL`, `BEGIN IMMEDIATE`) ve `fcntl.flock` dosya kilidi kullanmaktadır. Yerel tek makinede yeterli olmakla birlikte, sunucuda çoklu worker, eşzamanlı analitik yazımı ve çok müşterili veri izolasyonu hedeflendiğinde dosya kilidi ve tek-yazarlı SQLite yetersiz kalacaktır. Ancak Aşama 1'de harici kuyruk servisi (Redis/RabbitMQ/Celery) eklemek gereksiz operasyon karmaşıklığı ve ek hata yüzeyi yaratır.

## Karar
1. **Harici Kuyruk Yok (DB-Backed Queue + Transactional Outbox):** Zamanlanmış yayınlar `scheduled_publications` tablosunda, yan etki görevleri (uzlaştırma, bildirim, token yenileme) `outbox_events` tablosunda tutulur. Onay, durum geçişi ve outbox kaydı aynı ACID işleminde yazılır.
2. **Eşzamanlılık Koruması:** `fcntl.flock` yerine veritabanı tabanlı **`lease_owner` + `lease_expires_at` + artan `fencing_token`** kullanılır. Her kritik dış mutasyon öncesinde `fencing_token` doğrulanır.
3. **Aşamalı Veritabanı Seçimi:**
   - **Aşama 1–3 (Kişisel / Tek Sunucu):** SQLite (`WAL` + `BEGIN IMMEDIATE` + `busy_timeout=15000`).
   - **Aşama 4–6 (Sürekli Sunucu / Çok Müşterili):** PostgreSQL 16+ (`SELECT ... FOR UPDATE SKIP LOCKED`, `TIMESTAMPTZ`, Row-Level Security).
4. **Sürüm Numaralı Migrasyon & Checksum Göçü:** Tüm şemalar SQLite ve PostgreSQL uyumlu sürüm numaralı SQL migrasyonlarıyla yönetilir; geçişte worker durdurulur, `VACUUM INTO` yedeği alınır ve satır+SHA-256 doğrulamalı aktarım yapılır.

## Sonuçlar
- **Artılar:** Sıfır ek kuyruk bileşeni, çift yayın riskine karşı ACID garanti, tek sunucuda minimum RAM tüketimi.
- **Eksiler:** Saniyede binlerce iş üreten ultra yüksek hacimli kuyruklarda ileride özel broker gerekebilir; sosyal medya yayın temposu (dakikada/saatte onlarca-yüzlerce iş) için PostgreSQL `SKIP LOCKED` fazlasıyla yeterlidir.
