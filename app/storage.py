"""Portable media storage backend with magic-byte checks, PNG->JPEG conversion, and SSRF guard."""

from __future__ import annotations

import hashlib
import ipaddress
import socket
import struct
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

try:
    from PIL import Image  # type: ignore
    Image.MAX_IMAGE_PIXELS = 40_000_000
    _HAS_PIL = True
except Exception:
    _HAS_PIL = False

MAX_IMAGE_BYTES = 15 * 1024 * 1024


def detect_magic_type(data: bytes) -> tuple[str, str]:
    if len(data) < 12:
        raise ValueError("Dosya çok küçük veya bozuk.")
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg", "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    if data[4:8] == b"ftyp":
        return "mp4", "video/mp4"
    raise ValueError("Desteklenmeyen dosya türü (yalnızca JPEG, PNG, WEBP, MP4).")


def read_image_dimensions(data: bytes, magic: str) -> tuple[int, int]:
    if magic == "png" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    if _HAS_PIL:
        import io
        with Image.open(io.BytesIO(data)) as im:
            return int(im.width), int(im.height)
    return 0, 0


def validate_public_https_url(url: str) -> str:
    parsed = urlsplit(str(url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Yalnızca kimlik bilgisiz HTTPS adresleri kabul edilir.")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise ValueError(f"Alan adı çözümlenemedi: {parsed.hostname}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError(f"SSRF koruması: özel ağ adresi reddedildi ({ip}).")
    return url


class LocalDiskStorage:
    """Workspace-isolated local disk storage implementing StorageBackend contract."""

    def __init__(self, root_dir: Path) -> None:
        self.root = Path(root_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, workspace_id: str, asset_id: str, filename: str, data: bytes) -> str:
        safe_name = Path(filename).name.replace("..", "_")
        rel = Path(workspace_id) / asset_id / safe_name
        target = (self.root / rel).resolve()
        if not str(target).startswith(str(self.root.resolve())):
            raise ValueError("Geçersiz depolama yolu.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return rel.as_posix()

    def get_path(self, storage_key: str) -> Path:
        target = (self.root / storage_key).resolve()
        if not str(target).startswith(str(self.root.resolve())) or not target.is_file():
            raise FileNotFoundError("Medya dosyası bulunamadı.")
        return target

    def ensure_instagram_jpeg(self, workspace_id: str, asset_id: str, source_key: str) -> tuple[str, str]:
        """Convert PNG/WEBP to Instagram-compliant JPEG (<=8MB) if needed."""
        src = self.get_path(source_key)
        raw = src.read_bytes()
        magic, _ = detect_magic_type(raw)
        if magic == "jpeg":
            return source_key, "image/jpeg"
        out_rel = (Path(workspace_id) / asset_id / "ig_ready.jpg").as_posix()
        out_path = self.root / out_rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if _HAS_PIL:
            import io
            with Image.open(io.BytesIO(raw)) as im:
                rgb = im.convert("RGB")
                if max(rgb.width, rgb.height) > 1440:
                    rgb.thumbnail((1440, 1440))
                rgb.save(out_path, format="JPEG", quality=90, optimize=True)
            return out_rel, "image/jpeg"
        # macOS sips fallback when Pillow is absent
        if Path("/usr/bin/sips").exists():
            subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", str(src), "--out", str(out_path)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            return out_rel, "image/jpeg"
        raise RuntimeError("PNG->JPEG dönüşümü için Pillow kurulu olmalıdır.")

    @staticmethod
    def sha256_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()
