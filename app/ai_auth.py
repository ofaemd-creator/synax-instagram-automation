"""Single-owner OAuth provider for explicitly authorised remote AI clients.

The official MCP SDK handles registration, PKCE and protocol validation.
This provider stores encrypted metadata and hashes bearer/code lookup keys.
"""
from __future__ import annotations

import hashlib
import html
import hmac
import json
import secrets
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, AuthorizationParams, RefreshToken, TokenError,
    AuthorizeError, RegistrationError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.responses import HTMLResponse, RedirectResponse, JSONResponse

from app.crypto import decrypt_secret, encrypt_secret

SCOPES = ["social:read", "social:draft", "social:publish"]


class AIAuth:
    def __init__(self, app, owner, access_key, issuer):
        self.app, self.owner, self.access_key = app, owner, access_key
        self.issuer = issuer.rstrip("/")
        self.resource = self.issuer + "/mcp"
        with app.db.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS ai_oauth_records(
                kind TEXT NOT NULL, lookup TEXT NOT NULL, encrypted TEXT NOT NULL,
                expires REAL NOT NULL, family TEXT NOT NULL DEFAULT '',
                PRIMARY KEY(kind,lookup))""")

    @staticmethod
    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    def _put(self, kind, key, data, expires, family=""):
        lookup = self.digest(key)
        encrypted = encrypt_secret(json.dumps(data), self.app.master_key,
                                   aad="ai-oauth:" + kind + ":" + lookup)
        with self.app.db.connect() as db:
            db.execute("DELETE FROM ai_oauth_records WHERE expires<?", (time.time()-86400,))
            db.execute("INSERT OR REPLACE INTO ai_oauth_records VALUES(?,?,?,?,?)",
                       (kind, lookup, encrypted, expires, family))

    def _get(self, kind, key, consume=False):
        lookup = self.digest(key)
        with self.app.db.connect() as db:
            if consume:
                db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_oauth_records WHERE kind=? AND lookup=?",
                             (kind, lookup)).fetchone()
            if not row or row["expires"] <= time.time():
                return None
            data = json.loads(decrypt_secret(row["encrypted"], self.app.master_key,
                                           aad="ai-oauth:" + kind + ":" + lookup))
            if consume:
                db.execute("DELETE FROM ai_oauth_records WHERE kind=? AND lookup=?", (kind,lookup))
            return data, row["family"]

    def _revoke_family(self, family):
        with self.app.db.connect() as db:
            db.execute("DELETE FROM ai_oauth_records WHERE family=? AND kind IN ('access','refresh')",
                       (family,))

    async def get_client(self, client_id):
        row = self._get("client", client_id)
        return OAuthClientInformationFull.model_validate(row[0]) if row else None

    async def register_client(self, client_info):
        # SDK validates the metadata. Restrict redirects to HTTPS and local CLI callbacks.
        for uri in client_info.redirect_uris:
            u = urlsplit(str(uri))
            local = u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1")
            if u.username or u.password or u.fragment or not (u.scheme == "https" or local):
                raise RegistrationError("invalid_redirect_uri","HTTPS veya yerel CLI geri dönüş adresi gerekli.")
        with self.app.db.connect() as db:
            count = db.execute("SELECT count(*) FROM ai_oauth_records WHERE kind='client'").fetchone()[0]
            if count >= 200:
                raise RegistrationError("invalid_client_metadata","İstemci kayıt sınırına ulaşıldı.")
        self._put("client", client_info.client_id, client_info.model_dump(mode="json"),
                  time.time()+3600)

    async def authorize(self, client, params: AuthorizationParams):
        if params.resource != self.resource:
            raise AuthorizeError("invalid_request","Bu bağlantının resource adresi MCP sunucusuyla uyuşmuyor.")
        scopes = params.scopes or ["social:read", "social:draft"]
        if not set(scopes) <= set(SCOPES):
            raise AuthorizeError("invalid_scope","Desteklenmeyen araç yetkisi.")
        flow = secrets.token_urlsafe(32)
        self._put("flow", flow, {
            "client_id":client.client_id, "client_name":client.client_name or "AI istemcisi",
            "params":params.model_dump(mode="json"), "scopes":scopes, "failures":0,
        }, time.time()+600)
        return self.issuer + "/ai/consent?flow=" + flow

    async def consent(self, request):
        if request.method == "GET":
            flow = request.query_params.get("flow", "")
            row = self._get("flow", flow)
            if not row:
                return HTMLResponse("Bağlantı isteği sona erdi. İstemciden yeniden başlatın.",status_code=400)
            data = row[0]
            csrf = secrets.token_urlsafe(32)
            data["csrf"] = self.digest(csrf)
            self._put("flow",flow,data,time.time()+600)
            esc = html.escape
            descriptions = {
                "social:read":"Hesapları, medyayı ve yayın durumunu oku",
                "social:draft":"Medya yükle ve taslak oluştur",
                "social:publish":"Açık yayın talimatlarıyla gönderi onayla ve yayın kuyruğuna al",
            }
            permissions = "".join("<li>"+esc(descriptions[s])+"</li>" for s in data["scopes"])
            body = f"""<!doctype html><html lang="tr"><meta charset="utf-8">
                <meta name="viewport" content="width=device-width,initial-scale=1">
                <title>SYNAX Social Studio bağlantısı</title>
                <body style="font:16px system-ui;max-width:560px;margin:8vh auto;padding:24px">
                <h1>SYNAX Social Studio'ya bağlan</h1>
                <p>İstemci: <strong>{esc(data["client_name"])}</strong></p>
                <p>Dönüş adresi: {esc(data["params"]["redirect_uri"])}</p>
                <p>İstenen yetkiler:</p><ul>{permissions}</ul>
                <p>Yalnızca güvendiğiniz istemcilere erişim verin. Instagram şifrenizi girmeyin.</p>
                <form method="post"><input type="hidden" name="flow" value="{esc(flow)}">
                <input type="hidden" name="csrf" value="{esc(csrf)}">
                <label>Social Studio yönetici anahtarı
                <input name="key" type="password" required autocomplete="off"></label>
                <p><button name="decision" value="approve">Bağlantıya izin ver</button>
                <button name="decision" value="deny" formnovalidate>Vazgeç</button></p>
                </form></body></html>"""
            response = HTMLResponse(body,headers={
                "Cache-Control":"no-store","Referrer-Policy":"no-referrer",
                "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
                "X-Content-Type-Options":"nosniff",
            })
            response.set_cookie("social_ai_csrf",csrf,httponly=True,secure=True,samesite="lax",
                                path="/ai",max_age=600)
            return response
        if request.headers.get("origin") != self.issuer:
            return JSONResponse({"error":"Geçersiz kaynak."},status_code=403)
        if int(request.headers.get("content-length","0")) > 16384:
            return JSONResponse({"error":"İstek çok büyük."},status_code=413)
        form = await request.form()
        flow, csrf = str(form.get("flow","")), str(form.get("csrf",""))
        row = self._get("flow",flow)
        if not row:
            return JSONResponse({"error":"Bağlantı isteği sona erdi."},status_code=400)
        data = row[0]
        if (not csrf or not hmac.compare_digest(request.cookies.get("social_ai_csrf",""),csrf)
                or not hmac.compare_digest(data.get("csrf",""),self.digest(csrf))):
            return JSONResponse({"error":"Form doğrulanamadı."},status_code=403)
        if form.get("decision") != "deny" and not hmac.compare_digest(str(form.get("key","")),self.access_key):
            data["failures"] += 1
            self._put("flow",flow,data,time.time()+300 if data["failures"] < 5 else time.time()-1)
            return JSONResponse({"error":"Yönetici anahtarı geçersiz."},status_code=401)
        row = self._get("flow",flow,consume=True)
        if not row:
            return JSONResponse({"error":"Bağlantı isteği zaten kullanıldı."},status_code=400)
        data = row[0]; params = data["params"]
        query = dict(parse_qsl(urlsplit(params["redirect_uri"]).query))
        if params.get("state") is not None:
            query["state"] = params["state"]
        if form.get("decision") == "deny":
            query["error"] = "access_denied"
        else:
            client=await self.get_client(data["client_id"])
            if not client:
                return JSONResponse({"error":"İstemci kaydı sona erdi."},status_code=400)
            self._put("client",client.client_id,client.model_dump(mode="json"),time.time()+365*86400)
            code = secrets.token_urlsafe(32)
            model = AuthorizationCode(
                code=code,scopes=data["scopes"],expires_at=time.time()+120,
                client_id=data["client_id"],code_challenge=params["code_challenge"],
                redirect_uri=params["redirect_uri"],
                redirect_uri_provided_explicitly=params["redirect_uri_provided_explicitly"],
                resource=self.resource,subject=self.owner.user_id,
            )
            self._put("code",code,model.model_dump(mode="json",exclude={"code"}),model.expires_at)
            query["code"] = code
        u = urlsplit(params["redirect_uri"])
        return RedirectResponse(urlunsplit((u.scheme,u.netloc,u.path,urlencode(query),"")),status_code=303)

    async def load_authorization_code(self, client, authorization_code):
        row = self._get("code",authorization_code)
        if not row or row[0]["client_id"] != client.client_id:
            return None
        return AuthorizationCode(code=authorization_code,**row[0])

    def _issue(self, client_id, scopes, family=None):
        family = family or secrets.token_urlsafe(24)
        access, refresh = secrets.token_urlsafe(40), secrets.token_urlsafe(40)
        common = {"client_id":client_id,"scopes":scopes,"resource":self.resource,
                  "subject":self.owner.user_id}
        self._put("access",access,{**common,"expires_at":int(time.time()+3600)},time.time()+3600,family)
        self._put("refresh",refresh,{**common,"expires_at":int(time.time()+30*86400)},time.time()+30*86400,family)
        return OAuthToken(access_token=access,refresh_token=refresh,token_type="Bearer",
                          expires_in=3600,scope=" ".join(scopes))

    async def exchange_authorization_code(self, client, authorization_code):
        row = self._get("code",authorization_code.code,consume=True)
        if not row or row[0]["client_id"] != client.client_id:
            raise TokenError("invalid_grant","Kod kullanılmış veya geçersiz.")
        return self._issue(client.client_id,row[0]["scopes"])

    async def load_refresh_token(self, client, refresh_token):
        used = self._get("used_refresh",refresh_token)
        if used:
            self._revoke_family(used[1])
            return None
        row = self._get("refresh",refresh_token)
        if not row or row[0]["client_id"] != client.client_id:
            return None
        return RefreshToken(token=refresh_token,**row[0])

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        row = self._get("refresh",refresh_token.token,consume=True)
        if not row or row[0]["client_id"] != client.client_id or not set(scopes)<=set(row[0]["scopes"]):
            raise TokenError("invalid_grant","Yenileme tokenı geçersiz.")
        family = row[1]
        self._put("used_refresh",refresh_token.token,{},time.time()+30*86400,family)
        self._revoke_family(family)
        return self._issue(client.client_id,scopes,family)

    async def load_access_token(self, token):
        row = self._get("access",token)
        return AccessToken(token=token,**row[0]) if row else None

    async def verify_token(self, token):
        return await self.load_access_token(token)

    async def revoke_token(self, token):
        kind = "refresh" if isinstance(token,RefreshToken) else "access"
        row = self._get(kind,token.token)
        if row:
            self._revoke_family(row[1])
