# -*- coding: utf-8 -*-
"""托管服务持钥客户端：向巧手（Mindreach）后台服务要库密钥。

与巧手侧 ``dp/vaultkey.py`` 用同一套文件协议（字段、TTL、nonce 规则一致）：
调用方在 ``<巧手根>\\data\\vaultkey\\`` 写 ``<nonce>.req.json``，服务在 1s
轮询里处理并写 ``<nonce>.res.json``。

为什么钥匙不放在本机用户目录
--------------------------
服务端把密钥封在 ``%ProgramData%\\Mindreach\\vaultkey\\``，ACL 只有
SYSTEM + Administrators。普通（未提权）进程即使同账号也读不到——UAC 过滤
令牌不带 Administrators 组，读文件直接被拒。所以"别的程序/AI 直接读文件"
这条路走不通；要拿钥匙必须走这层协议，且服务端会校验调用方进程白名单、
TTL 与一次性 nonce，并写审计。

边界（说清楚，不夸大）
- 能挡：直接读封包文件、复制封包到别处解封、换机器、换账户。
- 挡不住：已提权（管理员）的工具，以及往服务本身注入代码。
- 巧手停用/卸载 → 没人应答 → 本模块返回 UNAVAILABLE，保险柜退回要主密码。
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import time
from pathlib import Path

DEFAULT_TTL_S = 5.0
_WAIT_S = 3.0

_CANDIDATE_ROOTS = (
    os.environ.get("MINDREACH_ROOT"),
    os.environ.get("DESKPILOT_ROOT"),
    r"C:\Apps\Mindreach",
    r"C:\Apps\DeskPilot",
)


def request_dir(cfg: dict | None = None) -> Path | None:
    """定位巧手的 ``data\\vaultkey`` 目录；找不到返回 None。

    优先级：显式配置 > ``MINDREACH_KEYHOST_REQ``（与巧手侧同名，两端钉同一个目录）
    > 按巧手根推算 ``<根>\\data\\vaultkey``。
    """
    cfg = cfg or {}
    explicit = str(cfg.get("dir") or "").strip() or str(
        os.environ.get("MINDREACH_KEYHOST_REQ") or "").strip()
    if explicit:
        p = Path(explicit)
        if p.is_dir():
            return p
        try:
            p.mkdir(parents=True, exist_ok=True)
            return p if p.is_dir() else None
        except Exception:
            return None
    # 自动发现：巧手装在别处也能找到（服务 ImagePath / 进程 / 注册表 / 常见路径）
    try:
        from . import discover as _disc

        found, _how = _disc.find_root(cfg)
        if found:
            d = Path(found) / "data" / "vaultkey"
            try:
                d.mkdir(parents=True, exist_ok=True)
                if d.is_dir():
                    return d
            except Exception:
                pass
    except Exception:
        pass
    for root in _CANDIDATE_ROOTS:
        if not root:
            continue
        base = Path(root)
        if not base.is_dir():
            continue
        d = base / "data" / "vaultkey"
        if d.is_dir():
            return d
        # 巧手还没发过请求：目录可以现建，但只在根存在时才信任
        try:
            d.mkdir(parents=True, exist_ok=True)
            return d
        except Exception:
            continue
    return None


def _one(action: str, vault_id: str, payload: dict | None = None,
         timeout: float = _WAIT_S, cfg: dict | None = None) -> dict:
    d = request_dir(cfg)
    if d is None:
        return {"ok": False, "code": "UNAVAILABLE", "msg": "没找到巧手服务目录"}
    nonce = secrets.token_hex(8)
    body = {"v": 1, "action": action, "vault_id": vault_id, "nonce": nonce,
            "ts": time.time(), "ttl_s": DEFAULT_TTL_S, "pid": os.getpid()}
    body.update(payload or {})
    req = d / f"{nonce}.req.json"
    res = d / f"{nonce}.res.json"
    try:
        tmp = d / f"{nonce}.tmp"
        tmp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, req)
    except Exception as e:
        return {"ok": False, "code": "WRITE_FAIL", "msg": type(e).__name__}
    deadline = time.time() + max(0.5, timeout)
    try:
        while time.time() < deadline:
            if res.exists():
                try:
                    data = json.loads(res.read_text(encoding="utf-8-sig"))
                except Exception:
                    time.sleep(0.05)
                    continue
                if str(data.get("nonce") or "") != nonce:
                    return {"ok": False, "code": "NONCE_MISMATCH"}
                return data
            time.sleep(0.08)
        return {"ok": False, "code": "TIMEOUT", "msg": "服务没应答（巧手可能停用了）"}
    finally:
        for p in (req, res):
            try:
                p.unlink()
            except OSError:
                pass


def status(vault_id: str, cfg: dict | None = None) -> dict:
    return _one("status", vault_id, cfg=cfg)


def enroll(vault_id: str, key: bytes, cfg: dict | None = None) -> dict:
    if len(key) != 32:
        return {"ok": False, "code": "BAD_KEY_LEN"}
    return _one("enroll", vault_id, {"key_b64": base64.b64encode(key).decode("ascii")}, cfg=cfg)


def unlock(vault_id: str, cfg: dict | None = None) -> tuple[bool, bytes | None, str]:
    res = _one("unlock", vault_id, cfg=cfg)
    if res.get("ok") and res.get("key_b64"):
        try:
            key = base64.b64decode(res["key_b64"])
        except Exception:
            return False, None, "BAD_RESPONSE"
        if len(key) != 32:
            return False, None, "BAD_KEY_LEN"
        return True, key, "OK"
    return False, None, str(res.get("code") or res.get("msg") or "UNKNOWN")


def revoke(vault_id: str, cfg: dict | None = None) -> dict:
    return _one("revoke", vault_id, cfg=cfg)
