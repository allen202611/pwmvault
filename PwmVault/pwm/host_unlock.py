"""托管解锁：让「巧手」在无人值守时把库打开，而人用的界面照旧要主密码。

为什么需要它
------------
巧手的定位是无人值守 + 无障碍：脚本半夜跑登录、白天替用户填表，都不该
有人在旁边敲主密码。但"把主密码写进配置文件"又等于把密码本变成明文。

这里做的事
----------
把库的内容密钥（不是主密码）单独封一份，交给 Windows 的 DPAPI 保管：
    - 只有**当前 Windows 账户**、在**这台机器**上、并且知道熵值的人能解开；
    - 熵值 = 产品固定盐 + 机器 GUID + 库的 vaultId + 库当前的 KDF 盐哈希，
      所以把封好的文件拷到别的机器、别的账户、或换到另一个库上，全部解不开；
    - 改了主密码，KDF 盐就变了，旧封包自动失效（不会用旧密钥去开新信封）。

防线边界（必须说清楚）
----------------------
DPAPI 是"同一账户"级别的。同一账户下任何进程，只要知道熵值算法，理论上都
能解开这个文件——熵值算法就在本文件里。所以**它挡的是"顺手读文件/读镜像"，
挡不住"专门逆向本产品"**。真正把别人挡在外面的是服务层那两条：
  1. 服务只提供「填进当前前台窗口」，没有任何"把密码给我"的接口；
  2. 填充要用一次性票据，票据绑在换票那一刻的前台窗口上。
因此：拿到了托管封包 ≠ 拿到了能读的密码。
要连"专门逆向"也挡住的路线，写在 docs/无人值守解锁设计.md 里（TPM 密封 /
独立账户 / 在场因素），代价与前提都在那份文档里。
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import socket
import time
from ctypes import wintypes
from typing import Optional

SEAL_VERSION = 1
ENTROPY_SALT = b"pwm-host-unlock-v1"
SEAL_NAME = "host_unlock.seal"
MIN_SECRET_LEN = 32

_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_CRYPTPROTECT_LOCAL_MACHINE = 0x4


class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(raw: bytes) -> _BLOB:
    buf = ctypes.create_string_buffer(raw, len(raw))
    return _BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _blob_bytes(blob: _BLOB) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData)


def _dpapi(raw: bytes, entropy: bytes, *, protect: bool) -> bytes:
    if os.name != "nt":
        raise OSError("托管解锁只支持 Windows")
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    src, ent, out = _blob(raw), _blob(entropy), _BLOB()
    if protect:
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(src), "PwmVault host unlock", ctypes.byref(ent), None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    else:
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(src), None, ctypes.byref(ent), None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI 调用失败（不是同一个账户，或者封包被改过）")
    try:
        return _blob_bytes(out)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def machine_guid() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | 0x100) as k:
            return str(winreg.QueryValueEx(k, "MachineGuid")[0] or "")
    except Exception:                                   # noqa: BLE001
        return ""


def seal_path(home: str) -> str:
    return os.path.join(home, SEAL_NAME)


def kdf_tag(env: dict) -> str:
    """信封当前 KDF 参数（含盐）的指纹：主密码一改，这个值就变。"""
    kdf = (env or {}).get("kdf") or {}
    raw = json.dumps(kdf, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _entropy(env: dict) -> bytes:
    parts = [ENTROPY_SALT,
             machine_guid().encode("utf-8"),
             str((env or {}).get("vaultId") or "").encode("utf-8"),
             kdf_tag(env).encode("utf-8")]
    return hashlib.sha256(b"|".join(parts)).digest()


def seal(home: str, env: dict, key: bytes) -> dict:
    """把库密钥封进 host_unlock.seal。调用前必须是已解锁状态。"""
    if len(key) < MIN_SECRET_LEN:
        raise ValueError("密钥长度不对")
    blob = _dpapi(bytes(key), _entropy(env), protect=True)
    rec = {
        "v": SEAL_VERSION,
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": socket.gethostname(),
        "vaultId": str(env.get("vaultId") or ""),
        "kdfTag": kdf_tag(env),
        "blob": base64.b64encode(blob).decode("ascii"),
    }
    path = seal_path(home)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return {"ok": True, "path": path, "createdAt": rec["createdAt"]}


def read_seal(home: str) -> Optional[dict]:
    path = seal_path(home)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None


def unseal(home: str, env: dict) -> tuple[Optional[bytes], str]:
    """解出库密钥。返回 (key, 失败原因)，成功时原因为空串。"""
    rec = read_seal(home)
    if rec is None:
        return None, "没有托管封包"
    if int(rec.get("v") or 0) != SEAL_VERSION:
        return None, "封包版本不认识"
    if str(rec.get("vaultId") or "") != str(env.get("vaultId") or ""):
        return None, "封包不属于这个库"
    if str(rec.get("kdfTag") or "") != kdf_tag(env):
        return None, "主密码改过，旧封包失效"
    try:
        raw = _dpapi(base64.b64decode(rec.get("blob") or ""), _entropy(env), protect=False)
    except (OSError, ValueError):
        return None, "解不开封包（换了账户/机器，或文件被改过）"
    if len(raw) < MIN_SECRET_LEN:
        return None, "封包内容不对"
    return raw, ""


def revoke(home: str) -> bool:
    path = seal_path(home)
    if os.path.exists(path):
        try:
            os.remove(path)
            return True
        except OSError:
            return False
    return False


def set_enabled(home: str, enabled: bool) -> str:
    """在库目录的 config.json 里记托管解锁开关（pwm serve 启动时读它）。"""
    path = os.path.join(home, "config.json")
    cfg = {}
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh) or {}
    except Exception:
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    sec = cfg.setdefault("hostUnlock", {})
    sec["enabled"] = bool(enabled)
    sec.setdefault("keepUnlocked", True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def status(home: str, env: Optional[dict] = None) -> dict:
    rec = read_seal(home)
    if rec is None:
        return {"present": False}
    out = {"present": True, "createdAt": rec.get("createdAt") or "",
           "host": rec.get("host") or "", "vaultId": rec.get("vaultId") or "",
           "stale": False, "reason": ""}
    if env is not None:
        if str(rec.get("vaultId") or "") != str(env.get("vaultId") or ""):
            out["stale"], out["reason"] = True, "封包不属于这个库"
        elif str(rec.get("kdfTag") or "") != kdf_tag(env):
            out["stale"], out["reason"] = True, "主密码改过，旧封包失效"
    return out
