"""两步验证码（TOTP，RFC 6238）。

和网页版同一套算法：base32 种子 -> HMAC-SHA1 -> 6 位，30 秒一步。
注意：动态口令可以全自动（种子在我们手里），人机验证不行，两者别混。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import struct
import time
from urllib.parse import parse_qs, urlsplit


def normalize_secret(raw: str) -> str:
    """支持直接给种子，也支持 otpauth:// 链接。"""
    text = (raw or "").strip()
    if text.lower().startswith("otpauth://"):
        try:
            query = parse_qs(urlsplit(text).query)
            text = (query.get("secret") or [""])[0]
        except ValueError:
            text = ""
    text = re.sub(r"[\s\-]", "", text).upper()
    return text


def _key(secret: str) -> bytes:
    padded = secret + "=" * ((8 - len(secret) % 8) % 8)
    return base64.b32decode(padded, casefold=True)


def code_at(secret: str, at: float | None = None, period: int = 30, digits: int = 6) -> str:
    secret = normalize_secret(secret)
    if not secret:
        return ""
    counter = int((at if at is not None else time.time()) // period)
    digest = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % (10 ** digits)).zfill(digits)


def remaining(period: int = 30) -> int:
    return period - int(time.time()) % period


def looks_valid(secret: str) -> bool:
    try:
        _key(normalize_secret(secret))
        return len(normalize_secret(secret)) >= 8
    except Exception:
        return False
