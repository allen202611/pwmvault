# -*- coding: utf-8 -*-
"""keyhost.py —— 把当前解锁库的派生密钥交给巧手（Mindreach）托管。

为什么是这个方向
----------------
巧手 `dp/vaultkey.py` 的 `enroll` 是**接收方**：它收 `key_b64` 并封进
`%ProgramData%\\Mindreach\\vaultkey`（只有 SYSTEM 能写）。谁有密钥？只有
PwmVault —— 所以本模块是**推送方**：把内存里那把 32B 派生钥写成一条请求，
由巧手的 SYSTEM 服务落盘。

协议（对方定义，这里只当客户端）
    <req_dir>/<nonce>.req.json   本模块写
    <req_dir>/<nonce>.res.json   巧手服务写，本模块读完即删

安全边界
- 只在库已解锁时可用（`vault.key` 有值才有钥可交）；
- 只写"请求"，封存动作在巧手的 SYSTEM 进程里做，本进程写不进 ProgramData；
- TTL 默认 5s，超时不重试；nonce 一次性，失败也会删掉本方请求文件。
"""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path

DEFAULT_REQ_DIR = Path(r"C:\Apps\Mindreach\data\vaultkey")
DEFAULT_TTL_S = 5.0


def default_req_dir() -> Path:
    env = os.environ.get("MINDREACH_KEYHOST_REQ")
    return Path(env) if env else DEFAULT_REQ_DIR


def available(vault) -> bool:
    """库解锁了、且手里有 32B 派生钥，才谈得上交钥。"""
    key = getattr(vault, "key", None)
    return isinstance(key, (bytes, bytearray)) and len(key) == 32


def _sid() -> str:
    try:
        import subprocess
        out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"],
                             capture_output=True, text=True,
                             creationflags=0x08000000).stdout
        import re
        m = re.search(r"(S-1-5-[\d-]+)", out)
        return m.group(1) if m else ""
    except Exception:  # noqa: BLE001
        return ""


def deliver(vault, vault_id: str, req_dir: str | Path | None = None,
            timeout: float = 6.0, ttl_s: float = DEFAULT_TTL_S) -> dict:
    """把钥交给巧手托管。返回 {ok, code}。绝不抛异常。"""
    if not vault_id:
        return {"ok": False, "code": "NO_VAULT_ID"}
    key = getattr(vault, "key", None)
    if not isinstance(key, (bytes, bytearray)) or len(key) != 32:
        return {"ok": False, "code": "NOT_UNLOCKED"}
    d = Path(req_dir or default_req_dir())
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": "REQ_DIR_FAIL", "msg": type(e).__name__}

    nonce = secrets.token_hex(8)
    body = {"v": 1, "action": "enroll", "vault_id": vault_id, "nonce": nonce,
            "ts": time.time(), "ttl_s": float(ttl_s), "pid": os.getpid(),
            "sid": _sid(), "key_b64": __import__("base64").b64encode(bytes(key)).decode("ascii")}
    req = d / f"{nonce}.req.json"
    res = d / f"{nonce}.res.json"
    try:
        req.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": "WRITE_FAIL", "msg": type(e).__name__}

    t0 = time.time()
    while time.time() - t0 < timeout:
        if res.exists():
            try:
                payload = json.loads(res.read_text(encoding="utf-8-sig"))
            except Exception:  # noqa: BLE001
                time.sleep(0.05)
                continue
            try:
                res.unlink()
            except OSError:
                pass
            return {"ok": bool(payload.get("ok")), "code": payload.get("code") or "OK"}
        time.sleep(0.05)
    try:
        if req.exists():
            req.unlink()
    except OSError:
        pass
    return {"ok": False, "code": "TIMEOUT"}


def revoke(vault_id: str, req_dir: str | Path | None = None,
           timeout: float = 6.0) -> dict:
    """让巧手忘掉这把钥（换主密码/解绑时用）。"""
    if not vault_id:
        return {"ok": False, "code": "NO_VAULT_ID"}
    d = Path(req_dir or default_req_dir())
    nonce = secrets.token_hex(8)
    body = {"v": 1, "action": "revoke", "vault_id": vault_id, "nonce": nonce,
            "ts": time.time(), "ttl_s": DEFAULT_TTL_S, "pid": os.getpid(), "sid": _sid()}
    req = d / f"{nonce}.req.json"
    res = d / f"{nonce}.res.json"
    try:
        req.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": "WRITE_FAIL", "msg": type(e).__name__}
    t0 = time.time()
    while time.time() - t0 < timeout:
        if res.exists():
            try:
                payload = json.loads(res.read_text(encoding="utf-8-sig"))
                res.unlink()
            except Exception:  # noqa: BLE001
                time.sleep(0.05)
                continue
            return {"ok": bool(payload.get("ok")), "code": payload.get("code") or "OK"}
        time.sleep(0.05)
    try:
        if req.exists():
            req.unlink()
    except OSError:
        pass
    return {"ok": False, "code": "TIMEOUT"}
