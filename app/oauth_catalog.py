"""Official OAuth 2.0 platform catalog, PKCE helpers, and token exchange for SYNAX Social Studio."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PlatformSpec:
    id: str
    name: str
    tagline: str
    color: str
    default_login_flow: str
    default_provider: str
    graph_host: str
    authorize_url: str
    token_url: str
    default_scopes: tuple[str, ...]
    supported_kinds: tuple[str, ...]
    capabilities: tuple[str, ...]
    uses_pkce: bool
    dev_portal_url: str
    env_id_key: str
    env_secret_key: str
    compliance_note: str


PLATFORMS: dict[str, PlatformSpec] = {
    "instagram": PlatformSpec(
        id="instagram",
        name="Instagram",
        tagline="Profesyonel (Business / Creator) hesaplar için resmi Meta Graph API",
        color="#E1306C",
        default_login_flow="facebook_login",
        default_provider="meta_instagram",
        graph_host="graph.facebook.com",
        authorize_url="https://www.facebook.com/v23.0/dialog/oauth",
        token_url="https://graph.facebook.com/v23.0/oauth/access_token",
        default_scopes=(
            "instagram_basic",
            "instagram_content_publish",
            "instagram_manage_comments",
            "instagram_manage_messages",
            "pages_show_list",
            "pages_read_engagement",
        ),
        supported_kinds=("photo", "carousel", "reel", "story"),
        capabilities=("Fotoğraf", "Carousel", "Reels", "Hikaye", "Analitik"),
        uses_pkce=False,
        dev_portal_url="https://developers.facebook.com/apps/",
        env_id_key="META_APP_ID",
        env_secret_key="META_APP_SECRET",
        compliance_note="Profesyonel (İşletme/İçerik Üretici) Instagram hesabı ve Meta Geliştirici Uygulaması gerektirir.",
    ),
    "facebook": PlatformSpec(
        id="facebook",
        name="Facebook Sayfa",
        tagline="Facebook Sayfaları & Meta Business Suite resmi Graph API",
        color="#1877F2",
        default_login_flow="facebook_login",
        default_provider="meta_facebook",
        graph_host="graph.facebook.com",
        authorize_url="https://www.facebook.com/v23.0/dialog/oauth",
        token_url="https://graph.facebook.com/v23.0/oauth/access_token",
        default_scopes=(
            "pages_show_list",
            "pages_read_engagement",
            "pages_manage_posts",
            "instagram_basic",
            "instagram_content_publish",
        ),
        supported_kinds=("photo", "carousel", "reel", "video", "text"),
        capabilities=("Sayfa Gönderisi", "Fotoğraf", "Video", "Reels", "IG Köprüsü"),
        uses_pkce=False,
        dev_portal_url="https://developers.facebook.com/apps/",
        env_id_key="META_APP_ID",
        env_secret_key="META_APP_SECRET",
        compliance_note="Yalnızca yönetici olduğunuz Facebook Sayfalarında yayın yapabilir (kişisel profil API'ye kapalıdır).",
    ),
    "tiktok": PlatformSpec(
        id="tiktok",
        name="TikTok",
        tagline="TikTok Content Posting API v2 (Taslak / Kullanıcı Onaylı Yayın)",
        color="#00F2EA",
        default_login_flow="tiktok_oauth",
        default_provider="tiktok_official",
        graph_host="open.tiktokapis.com",
        authorize_url="https://www.tiktok.com/v2/auth/authorize/",
        token_url="https://open.tiktokapis.com/v2/oauth/token/",
        default_scopes=("user.info.basic", "video.upload", "video.publish"),
        supported_kinds=("video", "photo"),
        capabilities=("Taslak / Inbox Yükleme", "Kısa Video", "Fotoğraf Modu"),
        uses_pkce=True,
        dev_portal_url="https://developers.tiktok.com/apps/",
        env_id_key="TIKTOK_CLIENT_KEY",
        env_secret_key="TIKTOK_CLIENT_SECRET",
        compliance_note="TikTok Direct Post denetimi onaylanana kadar videolar TikTok uygulamanıza taslak (needs_user_action) olarak güvenle aktarılır.",
    ),
    "youtube": PlatformSpec(
        id="youtube",
        name="YouTube",
        tagline="YouTube Data API v3 (Shorts & Uzun Video Resumable Upload)",
        color="#FF0000",
        default_login_flow="google_oauth",
        default_provider="youtube_data_v3",
        graph_host="www.googleapis.com",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        default_scopes=(
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.readonly",
        ),
        supported_kinds=("short", "video"),
        capabilities=("YouTube Shorts", "Video Yükleme", "Kanal Analitiği"),
        uses_pkce=True,
        dev_portal_url="https://console.cloud.google.com/apis/credentials",
        env_id_key="GOOGLE_CLIENT_ID",
        env_secret_key="GOOGLE_CLIENT_SECRET",
        compliance_note="Google Cloud projesinde YouTube Data API v3 etkin olmalı; denetim öncesi yüklemeler varsayılan olarak gizli/liste dışı başlar.",
    ),
    "x": PlatformSpec(
        id="x",
        name="X (Twitter)",
        tagline="X API v2 — OAuth 2.0 PKCE ile Gönderi & Flood (Thread) Yayını",
        color="#E7E9EA",
        default_login_flow="x_oauth2",
        default_provider="x_api_v2",
        graph_host="api.x.com",
        authorize_url="https://x.com/i/oauth2/authorize",
        token_url="https://api.x.com/2/oauth2/token",
        default_scopes=("tweet.read", "tweet.write", "users.read", "offline.access"),
        supported_kinds=("text", "photo", "thread", "video"),
        capabilities=("Gönderi", "Flood / Thread", "Görsel", "Offline Token"),
        uses_pkce=True,
        dev_portal_url="https://developer.x.com/en/portal/dashboard",
        env_id_key="X_CLIENT_ID",
        env_secret_key="X_CLIENT_SECRET",
        compliance_note="X Developer Portal'da OAuth 2.0 PKCE ve Read+Write izinleri etkin olmalıdır.",
    ),
    "linkedin": PlatformSpec(
        id="linkedin",
        name="LinkedIn",
        tagline="LinkedIn Posts API (Kişisel Profil & Kurumsal Sayfa)",
        color="#0A66C2",
        default_login_flow="linkedin_oauth2",
        default_provider="linkedin_v2",
        graph_host="api.linkedin.com",
        authorize_url="https://www.linkedin.com/oauth/v2/authorization",
        token_url="https://www.linkedin.com/oauth/v2/accessToken",
        default_scopes=("openid", "profile", "w_member_social"),
        supported_kinds=("text", "photo", "article", "video"),
        capabilities=("Profesyonel Gönderi", "Görsel", "Makale Paylaşımı"),
        uses_pkce=False,
        dev_portal_url="https://www.linkedin.com/developers/apps",
        env_id_key="LINKEDIN_CLIENT_ID",
        env_secret_key="LINKEDIN_CLIENT_SECRET",
        compliance_note="LinkedIn Developer App içinde 'Share on LinkedIn' ve 'Sign In with LinkedIn using OpenID Connect' ürünleri açık olmalıdır.",
    ),
}


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorize_url(
    spec: PlatformSpec,
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    pkce_challenge: str = "",
    extra: dict[str, Any] | None = None,
) -> str:
    extra = extra or {}
    if spec.id == "instagram" and extra.get("config_id"):
        params = {
            "client_id": client_id,
            "config_id": str(extra["config_id"]),
            "display": "popup",
            "override_default_response_type": "true",
            "prompt": "login",
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "state": state,
        }
        return f"https://www.facebook.com/dialog/oauth?{urllib.parse.urlencode(params)}"

    if spec.id == "tiktok":
        params = {
            "client_key": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": ",".join(spec.default_scopes),
            "state": state,
        }
        if pkce_challenge:
            params["code_challenge"] = pkce_challenge
            params["code_challenge_method"] = "S256"
        return f"{spec.authorize_url}?{urllib.parse.urlencode(params)}"

    sep = "," if spec.id in ("instagram", "facebook") else " "
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": sep.join(spec.default_scopes),
        "state": state,
    }
    if spec.id == "youtube":
        params["access_type"] = "offline"
        params["prompt"] = "consent"
    if spec.uses_pkce and pkce_challenge:
        params["code_challenge"] = pkce_challenge
        params["code_challenge_method"] = "S256"
    return f"{spec.authorize_url}?{urllib.parse.urlencode(params)}"


def exchange_oauth_code(
    spec: PlatformSpec,
    *,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    pkce_verifier: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Exchange authorization code for an access token at the official provider token endpoint."""
    extra = extra or {}
    token_url = "https://graph.facebook.com/v23.0/oauth/access_token" if (spec.id == "instagram" and extra.get("config_id")) else spec.token_url
    if spec.id == "tiktok":
        payload = {
            "client_key": client_id,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
        if pkce_verifier:
            payload["code_verifier"] = pkce_verifier
    else:
        payload = {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
        if spec.uses_pkce and pkce_verifier:
            payload["code_verifier"] = pkce_verifier

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "User-Agent": "SYNAX-Social-Studio/2.0",
    }
    if spec.id == "x" and client_secret:
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {basic}"
        payload.pop("client_secret", None)

    data = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(token_url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OAuth token değişimi reddedildi (HTTP {exc.code}): {body[:260]}") from exc
    except Exception as exc:
        raise RuntimeError(f"OAuth sağlayıcı bağlantı hatası: {exc}") from exc


def exchange_meta_long_lived_token(client_id: str, client_secret: str, short_token: str) -> tuple[str, int]:
    """Upgrade a short-lived Meta OAuth token to a 60-day long-lived token (best-effort)."""
    if not client_id or not client_secret or not short_token:
        return short_token, 5184000
    qs = urllib.parse.urlencode({
        "grant_type": "fb_exchange_token",
        "client_id": client_id,
        "client_secret": client_secret,
        "fb_exchange_token": short_token,
    })
    req = urllib.request.Request(
        f"https://graph.facebook.com/v23.0/oauth/access_token?{qs}",
        headers={"Accept": "application/json", "User-Agent": "SYNAX-Social-Studio/3.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8", errors="replace"))
            if d.get("access_token"):
                return str(d["access_token"]), int(d.get("expires_in") or 5184000)
    except Exception:
        pass
    return short_token, 5184000


def discover_meta_accounts(access_token: str) -> dict[str, list[dict[str, str]]]:
    """Discover all Facebook Pages and linked Instagram Business Accounts accessible to this token."""
    qs = urllib.parse.urlencode({
        "fields": "id,name,access_token,instagram_business_account{id,username,name}",
        "limit": "50",
        "access_token": access_token,
    })
    req = urllib.request.Request(
        f"https://graph.facebook.com/v23.0/me/accounts?{qs}",
        headers={"Accept": "application/json", "User-Agent": "SYNAX-Social-Studio/3.0"},
    )
    ig_accounts: list[dict[str, str]] = []
    fb_pages: list[dict[str, str]] = []
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8", errors="replace"))
        for page in d.get("data") or []:
            pid = str(page.get("id") or "")
            pname = str(page.get("name") or "")
            ptok = str(page.get("access_token") or access_token)
            if pid:
                fb_pages.append({"id": pid, "handle": pname.replace(" ", "").lower() or pid, "display_name": pname, "token": ptok})
            ig = page.get("instagram_business_account") or {}
            if ig.get("id"):
                ig_accounts.append({
                    "id": str(ig["id"]),
                    "handle": str(ig.get("username") or ig["id"]),
                    "display_name": str(ig.get("name") or ig.get("username") or pname),
                    "token": access_token,
                })
    except Exception:
        pass
    return {"instagram": ig_accounts, "facebook": fb_pages}


def catalog_public_dict() -> list[dict[str, Any]]:
    return [
        {
            "id": p.id,
            "name": p.name,
            "tagline": p.tagline,
            "color": p.color,
            "default_login_flow": p.default_login_flow,
            "graph_host": p.graph_host,
            "default_scopes": list(p.default_scopes),
            "supported_kinds": list(p.supported_kinds),
            "capabilities": list(p.capabilities),
            "uses_pkce": p.uses_pkce,
            "dev_portal_url": p.dev_portal_url,
            "compliance_note": p.compliance_note,
        }
        for p in PLATFORMS.values()
    ]
