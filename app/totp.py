"""TOTP（两步验证码）— 标准 RFC 6238，只用标准库。

后端 `pwm-v2` 的 entry 里本来就有 `totp` 字段（存 base32 密钥或 otpauth:// URI），
这里只负责"把密钥换成 6 位码 + 还剩几秒"，不联网、不落盘。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import struct
import time
from urllib.parse import parse_qs, urlparse

DEFAULT_PERIOD = 30
DEFAULT_DIGITS = 6


def parse_secret(raw: str) -> str:
    """从 base32 密钥或 otpauth:// URI 里抠出干净的密钥。

    - `otpauth://totp/ACME:me?secret=JBSWY3DPEHPK3PXP&digits=6&period=30` → `JBSWY3DPEHPK3PXP`
    - 手输时空格、连字符、小写、结尾的 `=` 都容忍。
    """
    s = (raw or "").strip()
    if s.lower().startswith("otpauth://"):
        try:
            q = parse_qs(urlparse(s).query)
            s = (q.get("secret") or [""])[0]
        except Exception:
            return ""
    s = re.sub(r"[\s\-]", "", s).upper().rstrip("=")
    return s


def is_valid_secret(raw: str) -> bool:
    s = parse_secret(raw)
    if not (8 <= len(s) <= 128):
        return False
    if not re.fullmatch(r"[A-Z2-7]+", s):
        return False
    # 长度不对 8 的倍数时可以补 =，但补完还解不出来就不是真密钥
    try:
        base64.b32decode(s + "=" * ((8 - len(s) % 8) % 8), casefold=True)
    except Exception:
        return False
    return True


def _code(secret: str, counter: int, digits: int = DEFAULT_DIGITS,
          algo: str = "sha1") -> str:
    pad = "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(secret + pad, casefold=True)
    msg = struct.pack(">Q", counter)
    h = hmac.new(key, msg, getattr(hashlib, algo)).digest()
    off = h[-1] & 0x0F
    val = struct.unpack(">I", h[off:off + 4])[0] & 0x7FFFFFFF
    return str(val % (10 ** digits)).zfill(digits)


def code_at(secret: str, ts: float, period: int = DEFAULT_PERIOD,
            digits: int = DEFAULT_DIGITS) -> str:
    """给定时刻的验证码（方便测试，不用等时间）。"""
    secret = parse_secret(secret)
    if not secret:
        return ""
    return _code(secret, int(ts // period), digits)


def now_code(raw: str, period: int = DEFAULT_PERIOD,
             digits: int = DEFAULT_DIGITS) -> tuple[str, int]:
    """返回 (当前 6 位码, 还剩几秒换下一个)。密钥不合法时返回 ("", 0)。"""
    secret = parse_secret(raw)
    if not is_valid_secret(secret):
        return "", 0
    t = time.time()
    left = period - int(t % period)
    return _code(secret, int(t // period), digits), left


def spaced(code: str) -> str:
    """123456 → 123 456，眼睛好认。"""
    if len(code) == 6:
        return f"{code[:3]} {code[3:]}"
    if len(code) == 8:
        return f"{code[:4]} {code[4:]}"
    return code
