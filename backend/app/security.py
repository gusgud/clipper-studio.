"""Password hashing, signed tokens, URL and upload validation (stdlib only)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import time
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_EXT = {".mp4", ".mov", ".webm"}
_SCRYPT = dict(n=2**14, r=8, p=1)


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt$%d$%d$%d$%s$%s" % (
        _SCRYPT["n"], _SCRYPT["r"], _SCRYPT["p"],
        base64.b64encode(salt).decode(), base64.b64encode(dk).decode(),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        dk = hashlib.scrypt(password.encode(), salt=salt, dklen=len(expected),
                            n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


# ---------- signed tokens ----------
def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(secret: str, sub: str, scope: str, ttl_seconds: int) -> str:
    payload = _b64u(json.dumps({"sub": sub, "scope": scope,
                                "exp": int(time.time()) + ttl_seconds}).encode())
    sig = _b64u(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(secret: str, token: str, scope: str) -> str | None:
    """Return the subject if the token is valid for this scope, else None."""
    try:
        payload, sig = token.split(".")
        good = _b64u(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(_b64u_dec(payload))
        if data.get("scope") != scope or data.get("exp", 0) < time.time():
            return None
        return str(data["sub"])
    except Exception:
        return None


# ---------- URL validation ----------
class UrlError(ValueError):
    pass


def validate_url(url: str, resolve: bool = True) -> str:
    """Accept only public http(s) URLs. Blocks credentials, odd ports and private IPs."""
    url = (url or "").strip()
    if len(url) > 2000:
        raise UrlError("URL terlalu panjang.")
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        raise UrlError("URL harus diawali http:// atau https://")
    if not u.hostname:
        raise UrlError("URL tidak valid.")
    if u.username or u.password:
        raise UrlError("URL dengan username/password tidak diizinkan.")
    if u.port not in (None, 80, 443):
        raise UrlError("Port non-standar tidak diizinkan.")
    if resolve:
        try:
            infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
        except socket.gaierror:
            raise UrlError("Domain tidak ditemukan.")
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
                raise UrlError("Alamat jaringan privat/lokal tidak diizinkan.")
    return url


# ---------- upload validation ----------
def safe_filename(name: str) -> str:
    name = os.path.basename(name or "video")
    stem, ext = os.path.splitext(name)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "video"
    return stem[:80] + ext.lower()


def sniff_container(path: Path) -> str | None:
    """Check magic bytes. Returns 'mp4' (mp4/mov), 'webm' or None."""
    with open(path, "rb") as f:
        head = f.read(16)
    if len(head) >= 8 and head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None
