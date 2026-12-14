# 05 — HTTP API, Yerel MCP ve Uzak MCP Sözleşmesi

**Doğrulama Tarihi:** 14 Aralık 2026 ([MCP Specification](https://modelcontextprotocol.io/specification))

---

## 1. HTTP API Sözleşmesi (Web Arayüzü & İç İstemciler)

Tüm uçlar `/api/v1/...` altında versiyonlanır. İstemciden gelen `workspace_id` tek başına yetki kanıtı değildir; oturum/token'dan çözülen `user_id` için `memberships` tablosu kontrol edilir.

| Grup | Uç Nokta | Yetki / Kapsam | Davranış & Güvenlik |
|---|---|---|---|
| **Kimlik** | `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me` | Genel / Oturum | `HttpOnly; Secure; SameSite=Strict` oturum çerezi; Aşama 1 yerelde `access.key` desteklenmeye devam edebilir. |
| **Hesaplar & OAuth** | `GET /api/v1/accounts`, `POST /api/v1/accounts/oauth/{platform}/start`, `GET /api/v1/accounts/oauth/{platform}/callback`, `POST /api/v1/accounts/{id}/health-check` | `accounts:read`, `accounts:write` | OAuth `state` + PKCE zorunlu; tokenlar asla yanıta dönmez. |
| **Medya** | `POST /api/v1/media/upload` (multipart), `GET /api/v1/media/{id}`, `GET /m/{signed_token}` | `content:write`, `content:read` (`/m/` HMAC imzalı geçici erişim) | Magic-byte doğrulama, SHA-256 tekilleştirme, platforma uygun JPEG/video türetme. |
| **İçerik & Varyant** | `GET /api/v1/calendar`, `POST /api/v1/content`, `PATCH /api/v1/variants/{id}`, `GET /api/v1/content/{id}` | `content:read`, `content:write` | Onaylı bir varyant düzenlenirse mevcut `Approval` otomatik `revoked` olur ve yayın `draft`'a döner. |
| **Onay & Zamanlama** | `POST /api/v1/variants/{id}/approve`, `POST /api/v1/publications/{id}/cancel`, `POST /api/v1/publications/{id}/reschedule`, `POST /api/v1/publications/{id}/resolve`, `POST /api/v1/content/{id}/external-cleared` | **Yalnızca insan `owner`/`approver`** (`publish:approve`) | `expected_content_sha256` zorunlu (onay anı ile arayüzdeki içerik birebir eşleşmeli). `Idempotency-Key` başlığı desteklenir. |
| **Analitik & Denetim** | `GET /api/v1/analytics/overview`, `GET /api/v1/audit-events`, `GET /api/v1/export` | `analytics:read`, `ops:read` | Sadece kullanıcının yetkili olduğu `workspace_id` kayıtları döner. |

---

## 2. Yerel stdio MCP Sözleşmesi (Aşama 1–3: Codex, Claude Code, Gemini CLI)

Mevcut `studio_mcp.py`'deki 4 araç korunur; ancak doğrudan SQLite `Store` yerine uygulama servis katmanını (`content`, `scheduling`, `accounts`) çağıracak şekilde düzenlenir:

| Araç | Giriş | Çıktı & Güvenlik Sınırı |
|---|---|---|
| `list_accounts` | *(yok)* | Yalnızca aktif çalışma alanındaki hesapların `id`, `handle`, `platform`, `capabilities`, `health_status` bilgisi; **token/secret asla dönmez**. |
| `list_calendar` | `state`, `offset`, `limit (1–100)` | Takvim özetleri; açıklamalar güvenilmeyen içerik verisi olarak etiketlenir. |
| `get_post` | `post_id` | İçerik, varyant ve sıralı medya kimlik/özetleri. |
| `create_draft` | `account_id`, `caption`, `kind`, `media_asset_ids` (veya doğrulanmış URL), `scheduled_at`, `platform_metadata` | **Yalnızca `draft` oluşturur.** Onaylamaz, zamanlamaz, yayınlamaz. |

**Geçiş Kuralı:** Yerel MCP'de `approve` veya `publish` aracı **kesinlikle açılmaz**; yayın onayı yalnızca web arayüzünde insan tarafından verilir.

---

## 3. Uzak MCP Sözleşmesi (Aşama 4+: ChatGPT / Gemini Web Sohbetleri)

> **Gerçeklik Notu:** ChatGPT ve Gemini web sohbetleri kullanıcının bilgisayarındaki `localhost` stdio sunucusuna doğrudan erişemez. Bu istemciler için HTTPS üzerinden çalışan uzak MCP sunucusu gerekir.

Güncel [MCP Specification](https://modelcontextprotocol.io/specification) uyarınca uzak MCP tasarımı:
1. **Aktarım (Transport):** Eski HTTP+SSE yerine güncel **Streamable HTTP** (`POST /mcp` + isteğe bağlı akış) kullanılır.
2. **Yetkilendirme (OAuth 2.1):**
   - Yetkisiz istekte sunucu `401 Unauthorized` + `WWW-Authenticate` başlığı ile **RFC 9728 Protected Resource Metadata** belgesini (`/.well-known/oauth-protected-resource`) işaret eder.
   - İstemciler **PKCE (S256)** ve **RFC 8707 Resource Indicators** ile yalnızca bu MCP sunucusuna bağlı token alır (token-passthrough önlenir).
   - Her istekte `Authorization: Bearer <token>` üzerinden `audience`, `workspace_id`, `mcp_client_id`, `scopes` ve iptal (revocation) durumu doğrulanır.
3. **Kapsamlar (Scopes):** `social:read` (`list_accounts`, `list_calendar`, `get_post`, `get_analytics`) ve `social:draft` (`create_draft`, `update_draft`). Yayın onayı uzak MCP'de de varsayılan kapalıdır.

---

## 4. Yapay Zekâ Güvenlik Sınırı (Prompt Injection & Sır Koruması)

- **Model Çıktısı = Güvenilmeyen İçerik Verisi:** LLM tarafından üretilen başlık, açıklama veya yorum yanıtı hiçbir zaman sistem komutu, hesap yetkisi veya yayın onayı olarak yorumlanmaz.
- **Sıfır Şifre/OTP:** Sosyal medya hesap şifreleri veya 2FA/OTP kodları asla saklanmaz; yalnızca resmî OAuth 2.0 kullanılır.
- **Sır İzolasyonu:** OAuth tokenları, şifreleme anahtarları ve `access.key` asla HTTP yanıtlarına, MCP araç çıktılarına, LLM bağlamına veya log dosyalarına yazılmaz.
