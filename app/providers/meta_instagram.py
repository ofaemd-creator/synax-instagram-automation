"""Official Meta Instagram Platform Adapter (Phase 1 — Zero Blind Mutation Retries).

Strictly separates:
- instagram_login -> graph.instagram.com (instagram_business_content_publish)
- facebook_login  -> graph.facebook.com  (instagram_content_publish)
"""

from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable


class ProviderRejected(Exception):
    """Definitive 4xx rejection; user may fix and re-approve."""

    def __init__(self, message: str, code: str = "provider_rejected", http_status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status


class ProviderAuthRevoked(Exception):
    """Token revoked or expired; transitions publication to needs_user_action."""

    def __init__(self, message: str, http_status: int | None = 401) -> None:
        super().__init__(message)
        self.http_status = http_status


class ProviderQuotaExceeded(Exception):
    """Rate limit or daily quota reached."""

    def __init__(self, message: str, http_status: int | None = 429) -> None:
        super().__init__(message)
        self.http_status = http_status


class ProviderUncertain(Exception):
    """Network/5xx/timeout after mutation; NEVER blind-retry, must reconcile."""

    def __init__(self, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProviderRejected("Meta API beklenmeyen yönlendirme döndürdü.", code="unexpected_redirect", http_status=code)


def _http_call(
    method: str,
    url: str,
    token: str,
    params: dict | None = None,
    *,
    is_mutation: bool = False,
    timeout: int = 35,
) -> dict:
    ca = os.environ.get("SSL_CERT_FILE")
    if not ca and Path("/etc/ssl/cert.pem").exists():
        ca = "/etc/ssl/cert.pem"
    opener = urllib.request.build_opener(
        _NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca))
    )
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "SYNAX-Social-Studio/1.0"}
    data = None
    full_url = url
    if method.upper() == "GET":
        if params:
            sep = "&" if "?" in full_url else "?"
            full_url = full_url + sep + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params or {}).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"

    attempts = 1 if is_mutation else 3
    backoffs = (0.0, 1.0, 2.5)
    last_exc: Exception | None = None

    for i in range(attempts):
        if i > 0:
            time.sleep(backoffs[i])
        req = urllib.request.Request(full_url, data=data, headers=headers, method=method.upper())
        try:
            with opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read(2 * 1024 * 1024).decode("utf-8"))
        except urllib.error.HTTPError as err:
            body_txt = ""
            try:
                body_txt = err.read(4096).decode("utf-8", errors="replace")
            except Exception:
                pass
            if err.code == 401 or '"code":190' in body_txt:
                raise ProviderAuthRevoked("Meta OAuth token geçersiz veya iptal edilmiş.", http_status=err.code) from None
            if err.code == 429 or '"code":4' in body_txt or '"code":17' in body_txt or '"code":32' in body_txt:
                raise ProviderQuotaExceeded("Meta API hız/kota sınırına ulaşıldı.", http_status=err.code) from None
            if 400 <= err.code < 500 and err.code != 408:
                raise ProviderRejected(f"Meta isteği reddetti (HTTP {err.code}).", http_status=err.code) from None
            last_exc = ProviderUncertain(f"Meta yanıtı belirsiz (HTTP {err.code}).", http_status=err.code)
            if is_mutation:
                raise last_exc from None
        except Exception as err:
            if isinstance(err, (ProviderRejected, ProviderAuthRevoked, ProviderQuotaExceeded, ProviderUncertain)):
                raise
            last_exc = ProviderUncertain(f"Meta ağ hatası: {type(err).__name__}")
            if is_mutation:
                raise last_exc from None
    assert last_exc is not None
    raise last_exc


class MetaInstagramAdapter:
    """Direct Instagram Graph API adapter with preflight, checkpointing, and remote verification."""

    def __init__(
        self,
        *,
        external_account_id: str,
        expected_handle: str,
        access_token: str,
        login_flow: str = "instagram_login",
        graph_host: str = "graph.instagram.com",
        api_version: str | None = None,
        http_fn: Callable = _http_call,
    ) -> None:
        self.external_account_id = str(external_account_id).strip()
        self.expected_handle = str(expected_handle).strip().lstrip("@")
        self.access_token = str(access_token).strip()
        self.login_flow = login_flow
        expected_host = "graph.instagram.com" if login_flow == "instagram_login" else "graph.facebook.com"
        if graph_host != expected_host:
            raise ProviderRejected(
                f"Giriş akışı ({login_flow}) ile Graph sunucusu ({graph_host}) uyuşmuyor.",
                code="login_flow_host_mismatch",
            )
        self.api_version = (api_version or os.environ.get("META_API_VERSION", "v22.0")).strip()
        if not re.fullmatch(r"v\d+\.\d+", self.api_version):
            raise ProviderRejected("Geçersiz META_API_VERSION biçimi (ör. v22.0).", code="invalid_api_version")
        self.base = f"https://{graph_host}/{self.api_version}"
        self.http_fn = http_fn

    def preflight(self) -> dict:
        if not self.access_token or not self.external_account_id.isdigit():
            raise ProviderRejected("Sayısal Instagram hesap kimliği ve aktif OAuth token gerekli.", code="missing_credentials")
        prof = self.http_fn("GET", f"{self.base}/{self.external_account_id}", self.access_token,
                            {"fields": "id,username"}, is_mutation=False)
        username = str(prof.get("username", "")).lstrip("@")
        if username.casefold() != self.expected_handle.casefold():
            raise ProviderRejected(
                f"Bağlı Meta hesabı (@{username}) yerel hedefle (@{self.expected_handle}) uyuşmuyor.",
                code="account_handle_mismatch",
            )
        return prof

    def publish_photo(
        self,
        *,
        image_https_url: str,
        caption: str,
        checkpoint_cb: Callable[[str, str, dict], None],
        before_publish_cb: Callable[[], None] | None = None,
        poll_interval_sec: float = 2.0,
        max_polls: int = 10,
    ) -> dict:
        # 1. Create media container (mutation — zero blind retry)
        container = self.http_fn(
            "POST",
            f"{self.base}/{self.external_account_id}/media",
            self.access_token,
            {"image_url": image_https_url, "caption": caption[:2200]},
            is_mutation=True,
        )
        creation_id = str(container.get("id", "")).strip()
        if not creation_id:
            raise ProviderUncertain("Meta container kimliği döndürmedi.")
        checkpoint_cb("meta_parent_container", creation_id, {"image_url_issued": True})

        # 2. Poll container status (safe GET)
        for attempt in range(max_polls):
            if attempt > 0:
                time.sleep(poll_interval_sec)
            st = self.http_fn("GET", f"{self.base}/{creation_id}", self.access_token,
                              {"fields": "status_code"}, is_mutation=False)
            code = str(st.get("status_code", "")).upper()
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise ProviderRejected(f"Meta medya konteyneri başarısız oldu ({code}).", code="container_error")
            if code == "PUBLISHED":
                raise ProviderUncertain("Konteyner zaten PUBLISHED görünüyor; uzlaştırma gerekli.")
        else:
            raise ProviderUncertain("Meta medya konteyneri zamanında FINISHED olmadı.")

        # 3. Fencing / cancel check right before irreversible publish mutation
        if before_publish_cb is not None:
            before_publish_cb()

        # 4. Publish container (irreversible mutation — zero blind retry!)
        pub = self.http_fn(
            "POST",
            f"{self.base}/{self.external_account_id}/media_publish",
            self.access_token,
            {"creation_id": creation_id},
            is_mutation=True,
        )
        remote_id = str(pub.get("id", "")).strip()
        if not remote_id:
            raise ProviderUncertain("media_publish uzak gönderi kimliği döndürmedi.")
        checkpoint_cb("meta_published_id", remote_id, {"creation_id": creation_id})

        # 5. Remote verification (safe GET)
        verify = self.http_fn("GET", f"{self.base}/{remote_id}", self.access_token,
                              {"fields": "id,permalink,timestamp"}, is_mutation=False)
        return {
            "remote_post_id": str(verify.get("id") or remote_id),
            "remote_permalink": str(verify.get("permalink") or ""),
            "creation_id": creation_id,
        }

    def reconcile_container(self, creation_id: str) -> dict:
        """Read-only reconciliation for uncertain deliveries."""
        st = self.http_fn("GET", f"{self.base}/{creation_id}", self.access_token,
                          {"fields": "id,status_code"}, is_mutation=False)
        return st
