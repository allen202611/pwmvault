"""审计：落文件，一行一条 JSON。

铁律：这里永远不写密码、验证码、剪贴板内容。
只写 who / when / 目标 / 身份 / 用途 / 结果 / 用了哪种填法。
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Optional

from . import format as fmt

SECRET_KEYS = {"password", "secret", "code", "otp", "master", "token", "ticket"}


def fingerprint(subject: str) -> str:
    """主体名落库前转成不可逆指纹：fp:<sha256 前 8 位 hex>。

    原始主体名绝不进审计；空主体返回空串（由调用方决定兜底值）。
    """
    if subject is None:
        return ""
    raw = str(subject).strip()
    if not raw:
        return ""
    return "fp:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]


def scrub(obj):
    if isinstance(obj, dict):
        return {k: ("***" if k.lower() in SECRET_KEYS else scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return obj


class AuditLog:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def write(self, subject: str, method: str, result: str, target: str = "",
              identity: str = "", purpose: str = "", level: Optional[int] = None,
              detail: str = "") -> dict:
        # 主体名只留指纹，原始名字不落盘
        who = fingerprint(subject) or "local"
        row = {
            "at": fmt.now_iso(),
            "who": who,
            "method": method,
            "target": target,
            "identity": identity,
            "purpose": purpose,
            "result": result,
            "level": level,
            "detail": detail,
        }
        with self._lock:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def tail(self, limit: int = 50, since: str = "") -> list[dict]:
        if not os.path.exists(self.path):
            return []
        rows: list[dict] = []
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if since and str(row.get("at", "")) < since:
                    continue
                rows.append(row)
        return rows[-limit:]
