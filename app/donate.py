"""支持作者：纯捐赠入口 + 本地一致性自检。

设计原则（同时是审核红线）：

1. **打赏不解锁任何功能。** 既然没有回报，就没有"破解"的动机，也就不做任何
   license / 激活码 / 联网校验 —— 离线单机做授权校验必然能被 patch，
   做了只是给自己添麻烦，还容易被判成"站外变相内购"。
2. **入口数据带摘要。** 捐赠链接与收款码在构建时生成，附带 SHA-256 摘要；
   运行时只做本地比对，不联网。哪个字节被改过，页面直接停用并写日志。
   摘要能挡的是"随手改包/改图"，挡不住有备而来的逆向 —— 见第 3 条。
3. **真正的完整性在分发层和数据层：** MSIX 由商店签名并按 AppxBlockMap
   逐文件校验哈希，改一个文件就装不上/校验失败；库与备份本身是
   AES-256-GCM 认证加密，改密文必然解密失败。这两层已经是硬保护。

所以这里做的是"能改但改了会被发现"，不是"绝对改不了"。诚实地讲清楚，
比在 UI 上写"防破解"有用。
"""

from __future__ import annotations

import hashlib
import json

from version import PRODUCT

try:                      # 构建时由 build/make_donate.py 生成；顶层导入让 PyInstaller 能扫到
    from donate_config import DONATE_DIGEST, DONATE_NOTE, DONATE_QR_B64, DONATE_URL
except Exception:         # 没生成过也不该崩，页面走空态
    DONATE_URL = DONATE_NOTE = DONATE_QR_B64 = DONATE_DIGEST = ""

__all__ = ["canonical", "digest_of", "payload", "verify", "info", "split_qr"]


def canonical(data: dict) -> bytes:
    """规范化序列化：字段顺序、分隔符固定，保证摘要可复算。"""
    return json.dumps(data, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def digest_of(data: dict) -> str:
    return hashlib.sha256(canonical(data)).hexdigest()


def payload() -> dict:
    """当前内嵌的入口数据。缺字段时给空串，页面走空态。"""
    return {"url": str(DONATE_URL or "").strip(),
            "qr": str(DONATE_QR_B64 or "").strip(),
            "note": str(DONATE_NOTE or "").strip()}


def verify() -> tuple[bool, str]:
    """返回 (是否可信, 原因)。不联网，只算本地摘要。"""
    data = payload()
    if not data["url"] and not data["qr"]:
        return False, "未配置"
    want = str(DONATE_DIGEST or "").strip().lower()
    if not want:
        return False, "缺少摘要"
    if digest_of(data) != want:
        return False, "摘要不符"
    if data["url"] and not data["url"].lower().startswith(("https://", "http://")):
        return False, "链接不是 http(s)"
    return True, "通过"


def info() -> dict:
    """给界面用：一次算完，别在 paint 里反复读文件。"""
    data = payload()
    ok, why = verify()
    return {"url": data["url"], "qr": data["qr"], "note": data["note"],
            "ok": ok, "why": why, "product": PRODUCT}


def split_qr(b64: str):
    """base64 → QPixmap；失败返回 None（不抛，页面自己降级）。"""
    raw = (b64 or "").strip()
    if not raw:
        return None
    try:
        import base64

        from PySide6.QtGui import QPixmap

        blob = base64.b64decode(raw, validate=False)
        pm = QPixmap()
        if not pm.loadFromData(blob):
            return None
        return pm
    except Exception:
        return None
