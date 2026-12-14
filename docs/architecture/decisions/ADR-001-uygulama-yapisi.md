# ADR-001: Modüler Tek Uygulama ve Ayrı Yayın İşçisi Mimarisi

**Durum:** Kabul Edildi (14 Aralık 2026)  
**Karar Verici:** SYNAX Social Studio Mimarisi

## Bağlam
Sistem başlangıçta Dr. Ömer Faruk Aydın'ın kendi sosyal hesaplarını (`@acilyandal` öncelikli) yönetecek, ileride ise müşterilere açılan çok kiracılı bir SaaS ürününe evrilecektir. Mevcut prototip (`studio.py`, `studio_store.py`, `studio_providers.py`, `studio_mcp.py`) Python ile yazılmıştır ve çekirdek iş kuralları zaten sade ve okunaklıdır.

## Karar
1. **Modüler Tek Uygulama (Modular Monolith):** Tek Python kod tabanı içinde 9 açık sınırlı modül (`identity`, `accounts`, `content`, `scheduling`, `delivery`, `providers`, `analytics`, `ai_gateway`, `operations`) kurulur.
2. **Süreç Ayrımı:** Web/HTTP API (`api`), yayın işçisi (`worker`) ve periyodik uzlaştırma/analitik/token yenileme (`poller`) aynı kod tabanından ayrı OS süreçleri olarak çalıştırılır.
3. **Web Katmanı Geçişi:** Aşama 1–3'te mevcut standart kütüphane HTTP sunucusu veya hafif FastAPI kullanılabilir; Aşama 4'te (uzak HTTPS, OAuth 2.1, Streamable HTTP MCP, multipart yükleme) **FastAPI + Uvicorn** standart hale gelir.
4. **Kapsam Dışı (İlk Sürüm):** Mikroservisler, Kubernetes, ayrı servisler arası gRPC/Kafka ve zorunlu dış aracı servisler (Buffer/Metricool/Zernio) mimariye dahil edilmez.

## Sonuçlar
- **Artılar:** Tek repo, düşük operasyon yükü, tek ACID veritabanı işleminde onay+yayın bütünlüğü, sıfır ağ atlaması, hızlı geliştirme.
- **Eksiler:** Çok yüksek ölçekte (>10.000 eşzamanlı müşteri) `delivery` veya `analytics` modüllerinin ayrı servise bölünmesi gerekebilir; ancak modül sınırları baştan temiz tutulduğu için bu bölünme ileride düşük maliyetle yapılabilir.
