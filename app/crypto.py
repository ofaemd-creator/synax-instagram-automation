"""AEAD token encryption (AES-256-GCM or zero-dep authenticated fallback) and HMAC signed media tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore
    _HAS_AESGCM = True
except Exception:
    _HAS_AESGCM = False


def load_or_create_master_key(key_file: Path | None = None) -> bytes:
    env_key = os.environ.get("SYNAX_TOKEN_MASTER_KEY", "").strip()
    if env_key:
        return hashlib.sha256(env_key.encode("utf-8")).digest()
    if key_file is not None:
        key_file.parent.mkdir(parents=True, exist_ok=True)
        if not key_file.exists():
            raw = secrets.token_urlsafe(48)
            fd = os.open(str(key_file), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(raw)
        key_file.chmod(0o600)
        return hashlib.sha256(key_file.read_text(encoding="utf-8").strip().encode("utf-8")).digest()
    raise RuntimeError("SYNAX_TOKEN_MASTER_KEY veya master key dosyası gerekli.")


def _xor_keystream(key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    pos = 0
    while pos < len(data):
        block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        n = min(len(block), len(data) - pos)
        for i in range(n):
            out[pos + i] = data[pos + i] ^ block[i]
        pos += n
        counter += 1
    return bytes(out)


def encrypt_secret(plaintext: str, master_key: bytes, aad: str, key_version: str = "v1") -> str:
    if not plaintext:
        return ""
    pt = plaintext.encode("utf-8")
    aad_b = aad.encode("utf-8")
    nonce = os.urandom(12)
    if _HAS_AESGCM:
        ct = AESGCM(master_key).encrypt(nonce, pt, aad_b)
        blob = {"v": key_version, "alg": "aes256gcm", "n": base64.urlsafe_b64encode(nonce).decode(), "c": base64.urlsafe_b64encode(ct).decode()}
    else:
        enc_key = hmac.new(master_key, b"enc|" + aad_b, hashlib.sha256).digest()
        mac_key = hmac.new(master_key, b"mac|" + aad_b, hashlib.sha256).digest()
        ct = _xor_keystream(enc_key, nonce, pt)
        tag = hmac.new(mac_key, nonce + aad_b + ct, hashlib.sha256).digest()
        blob = {
            "v": key_version,
            "alg": "hmac_sha256_ctr",
            "n": base64.urlsafe_b64encode(nonce).decode(),
            "c": base64.urlsafe_b64encode(ct).decode(),
            "t": base64.urlsafe_b64encode(tag).decode(),
        }
    return base64.urlsafe_b64encode(json.dumps(blob, separators=(",", ":")).encode("utf-8")).decode("ascii")


def decrypt_secret(token_enc: str, master_key: bytes, aad: str) -> str:
    if not token_enc:
        return ""
    blob = json.loads(base64.urlsafe_b64decode(token_enc.encode("ascii")).decode("utf-8"))
    nonce = base64.urlsafe_b64decode(blob["n"].encode("ascii"))
    ct = base64.urlsafe_b64decode(blob["c"].encode("ascii"))
    aad_b = aad.encode("utf-8")
    if blob.get("alg") == "aes256gcm":
        if not _HAS_AESGCM:
            raise RuntimeError("AES-GCM çözümleme için cryptography paketi gerekli.")
        pt = AESGCM(master_key).decrypt(nonce, ct, aad_b)
        return pt.decode("utf-8")
    enc_key = hmac.new(master_key, b"enc|" + aad_b, hashlib.sha256).digest()
    mac_key = hmac.new(master_key, b"mac|" + aad_b, hashlib.sha256).digest()
    expected = hmac.new(mac_key, nonce + aad_b + ct, hashlib.sha256).digest()
    got = base64.urlsafe_b64decode(blob["t"].encode("ascii"))
    if not hmac.compare_digest(expected, got):
        raise ValueError("Token bütünlük/AAD doğrulaması başarısız.")
    return _xor_keystream(enc_key, nonce, ct).decode("utf-8")


def sign_media_token(workspace_id: str, asset_id: str, variant: str, master_key: bytes, ttl_sec: int = 2700) -> str:
    payload = {
        "ws": workspace_id,
        "aid": asset_id,
        "var": variant,
        "exp": int(time.time()) + max(60, min(7200, int(ttl_sec))),
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(master_key, b"media|" + raw.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{raw}.{sig_b64}"


def verify_media_token(token: str, master_key: bytes, now: float | None = None) -> dict:
    parts = str(token or "").split(".")
    if len(parts) != 2:
        raise ValueError("Geçersiz medya imzası.")
    raw, sig_b64 = parts
    expected = hmac.new(master_key, b"media|" + raw.encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
    if not hmac.compare_digest(expected_b64, sig_b64):
        raise ValueError("Medya imza doğrulaması başarısız.")
    padded = raw + "=" * (-len(raw) % 4)
    payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    cur = time.time() if now is None else now
    if int(payload.get("exp", 0)) < int(cur):
        raise ValueError("Medya erişim bağlantısının süresi dolmuş.")
    return payload
