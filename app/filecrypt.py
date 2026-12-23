"""文件加密容器（.pvault 单文件，JSON 文本，UTF-8）。

与库信封（pwm-v2）同一套 Argon2id + AES-256-GCM，但 AAD 固定
``b"pwm-v2-file"``，两套口径永不混用：库信封打不开文件容器，文件容器
也打不开库。

容器格式::

    {"app":"pwm-file","v":2,"name":"原文件名.pdf","size":12345,
     "mtime":"2026-12-22T10:00:00+08:00",
     "kdf":{"name":"argon2id","m":65536,"t":3,"p":1,"salt":"<b64>"},
     "iv":"<b64 12B>","ct":"<b64>","sha256":"<hex 明文 sha256>"}

红线：
    - 明文只在内存里活一小会儿；落盘的只有密文容器。
    - 所有失败都返回 (False/None, 中文原因)，不抛裸异常。
    - 写文件一律先写 ``xxx.tmp`` 再 ``os.replace``，半途断电不会留下半截 JSON。
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import secrets
import sys
import uuid
from datetime import datetime, timezone
from typing import Any

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# -------------------------------------------------------------------------- 常量
AAD = b"pwm-v2-file"              # 与库信封 b"pwm-v2" 刻意不同，绝不混用
MAX_BYTES = 200 * 1024 * 1024     # 单文件上限 200MB
APP = "pwm-file"
VERSION = 2
HASH_LEN = 32
SALT_LEN = 16
IV_LEN = 12
KDF_PARAMS = {"name": "argon2id", "m": 65536, "t": 3, "p": 1}
CHUNK = 1024 * 1024               # 算 sha256 时分块读，不一次性吞进内存

EXT = ".pvault"


# -------------------------------------------------------------------------- 小工具
def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _derive(password: str, salt: bytes, kdf: dict[str, Any]) -> bytes:
    if kdf.get("name") != "argon2id":
        raise ValueError("只支持 argon2id")
    return hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=int(kdf["t"]),
        memory_cost=int(kdf["m"]),
        parallelism=int(kdf["p"]),
        hash_len=HASH_LEN,
        type=Type.ID,
    )


def _human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


# -------------------------------------------------------------------------- 字节级
def encrypt_bytes(data: bytes, password: str, name: str = "data.bin") -> dict:
    """把一段明文加密成容器 dict。失败抛 ValueError（字节级接口不包返回值）。"""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("明文必须是字节")
    data = bytes(data)
    if len(data) > MAX_BYTES:
        raise ValueError(f"文件超过 {MAX_BYTES // 1024 // 1024}MB 上限")
    if not password:
        raise ValueError("密码不能为空")

    salt = secrets.token_bytes(SALT_LEN)
    key = _derive(password, salt, KDF_PARAMS)
    iv = secrets.token_bytes(IV_LEN)
    ct = AESGCM(key).encrypt(iv, data, AAD)
    sha = hashlib.sha256(data).hexdigest()

    return {
        "app": APP,
        "v": VERSION,
        "name": os.path.basename(str(name)) or "data.bin",
        "size": len(data),
        "mtime": _now_iso(),
        "kdf": {**KDF_PARAMS, "salt": _b64e(salt)},
        "iv": _b64e(iv),
        "ct": _b64e(ct),
        "sha256": sha,
    }


def _check_doc(doc: dict[str, Any]) -> tuple[bool, str]:
    """结构校验：返回 (通过, 人话原因)。不解密、不碰密码。"""
    if not isinstance(doc, dict):
        return False, "容器不是字典"
    if doc.get("app") != APP:
        return False, "这不是文件加密容器"
    if int(doc.get("v", 0)) != VERSION:
        return False, f"容器版本 {doc.get('v')} 不支持"
    kdf = doc.get("kdf")
    if not isinstance(kdf, dict) or kdf.get("name") != "argon2id" or not kdf.get("salt"):
        return False, "容器的 KDF 参数不对"
    for key in ("m", "t", "p"):
        try:
            int(kdf[key])
        except (KeyError, TypeError, ValueError):
            return False, "容器的 KDF 参数不全，文件可能被截断"
    if not doc.get("iv") or not doc.get("ct"):
        return False, "容器里没有密文或 IV，文件可能没写完"
    return True, ""


def decrypt_bytes(doc: dict[str, Any], password: str) -> tuple[bytes | None, str]:
    """解开容器，返回 (明文, 错误)。成功时错误为空串；失败明文为 None。"""
    try:
        ok, reason = _check_doc(doc)
        if not ok:
            return None, reason
        salt = _b64d(doc["kdf"]["salt"])
        key = _derive(password, salt, doc["kdf"])
        plain = AESGCM(key).decrypt(_b64d(doc["iv"]), _b64d(doc["ct"]), AAD)
    except InvalidTag:
        return None, "文件损坏或不是这个密码"
    except (ValueError, KeyError, TypeError, base64.binascii.Error) as exc:
        return None, f"容器读不出来：{exc}"
    except Exception as exc:                      # 兜底：不许把异常糊在脸上
        return None, f"解密失败：{exc}"

    # 大小 / 摘要两道复核：GCM 只认标签，内容被替换也可能侥幸过，这里再拦一次
    size = doc.get("size")
    if not isinstance(size, int) or size != len(plain):
        return None, "文件损坏或不是这个密码"
    if hashlib.sha256(plain).hexdigest() != str(doc.get("sha256") or ""):
        return None, "文件损坏或不是这个密码"
    return plain, ""


# -------------------------------------------------------------------------- 文件级
def is_container(path: str) -> bool:
    """判断一个文件是不是本模块产出的容器。任何异常都算 False，不抛。"""
    try:
        if not path or not os.path.isfile(path):
            return False
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        ok, _ = _check_doc(doc)
        return ok
    except (OSError, ValueError, TypeError, UnicodeDecodeError):
        return False


def _hash_file(path: str) -> tuple[int, str]:
    """分块读（1MB）算 sha256，返回 (字节数, 十六进制摘要)。不一次性读两次。"""
    h = hashlib.sha256()
    total = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            total += len(chunk)
    return total, h.hexdigest()


def _dedupe(path: str) -> str:
    """目标已存在就在原扩展名前加 ` (2)`、` (3)` …，绝不覆盖。

    `a.pdf.pvault` → `a (2).pdf.pvault`；还原侧 `a.pdf` → `a (2).pdf`。
    """
    if not os.path.exists(path):
        return path
    folder, name = os.path.split(path)
    outer = ""
    stem = name
    if name.endswith(EXT):
        outer = EXT
        stem = name[:-len(EXT)]
    base, ext = os.path.splitext(stem)
    n = 2
    while True:
        cand = os.path.join(folder, f"{base} ({n}){ext}{outer}")
        if not os.path.exists(cand):
            return cand
        n += 1


def _atomic_write_bytes(path: str, data: bytes) -> None:
    """先写临时文件再 os.replace：半途断电不会留下半截文件。"""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = f"{path}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def _default_dst(src: str) -> str:
    # 追加 .pvault：保留原扩展名，`a.pdf` → `a.pdf.pvault`
    return os.path.abspath(src) + EXT


def encrypt_file(src: str, password: str, dst: str = "") -> tuple[bool, str, str]:
    """加密一个本地文件成 .pvault 容器。

    返回 (是否成功, 人话消息, 产物绝对路径)；失败路径为空串。原文件保留不动。
    """
    try:
        src = os.path.abspath(src)
        if not os.path.isfile(src):
            return False, "找不到这个文件", ""
        size, sha = _hash_file(src)
        if size > MAX_BYTES:
            return False, f"文件超过 {MAX_BYTES // 1024 // 1024}MB 上限", ""
        if not password:
            return False, "密码不能为空", ""

        with open(src, "rb") as fh:               # 密文一次性处理（有上限拦着）
            data = fh.read()
        if hashlib.sha256(data).hexdigest() != sha or len(data) != size:
            return False, "文件在读盘过程中变了，重新加密一次", ""

        name = os.path.basename(src)
        doc = encrypt_bytes(data, password, name)
        doc["mtime"] = datetime.fromtimestamp(
            os.path.getmtime(src)).astimezone().isoformat(timespec="seconds")

        target = os.path.abspath(dst) if dst else _default_dst(src)
        target = _dedupe(target)
        body = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        _atomic_write_bytes(target, body.encode("utf-8"))
        return True, f"已加密 {name}", target
    except ValueError as exc:
        return False, str(exc), ""
    except OSError as exc:
        return False, f"写不进去：{exc}", ""
    except Exception as exc:                      # 兜底：不许把异常糊在脸上
        return False, f"加密失败：{exc}", ""


def decrypt_file(src: str, password: str, dst: str = "") -> tuple[bool, str, str]:
    """解开一个 .pvault 容器，还原出明文文件。

    返回 (是否成功, 人话消息, 还原文件绝对路径)；失败路径为空串。
    """
    try:
        src = os.path.abspath(src)
        if not os.path.isfile(src):
            return False, "找不到这个容器", ""
        with open(src, "r", encoding="utf-8") as fh:
            doc = json.load(fh)

        plain, reason = decrypt_bytes(doc, password)
        if plain is None:
            return False, reason, ""

        name = str(doc.get("name") or os.path.basename(src))
        if dst:
            target = os.path.abspath(dst)
        else:
            target = os.path.join(os.path.dirname(src), name)
        target = _dedupe(target)
        _atomic_write_bytes(target, plain)
        return True, f"已解密 {name}", target
    except (OSError, ValueError, TypeError, UnicodeDecodeError) as exc:
        return False, f"容器读不出来：{exc}", ""
    except Exception as exc:                      # 兜底：不许把异常糊在脸上
        return False, f"解密失败：{exc}", ""


# -------------------------------------------------------------------------- 回收站
# SHFileOperationW 标志：FO_DELETE + FOF_ALLOWUNDO（必须真进回收站，可还原）
_FO_DELETE = 3
_FOF_ALLOWUNDO = 0x40
_FOF_NOCONFIRMATION = 0x10
_FOF_SILENT = 0x04
_FOF_NOERRORUI = 0x400


class _SHFILEOPSTRUCTW(ctypes.Structure):  # type: ignore[name-defined]
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", ctypes.c_bool),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def hide_original(path: str) -> tuple[bool, str]:
    """把原件移入回收站（可还原），**不是**永久删除。

    返回 (是否成功, 人话原因)。失败不抛异常。
    """
    try:
        if sys.platform != "win32":
            return False, "当前系统不是 Windows，无法移入回收站"
        full = os.path.abspath(path)
        if not os.path.isfile(full):
            return False, "找不到这个原件"

        op = _SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = _FO_DELETE
        # pFrom 必须双结尾空字符
        op.pFrom = full + "\0\0"
        op.pTo = None
        op.fFlags = (_FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT
                      | _FOF_NOERRORUI)
        op.fAnyOperationsAborted = False
        op.hNameMappings = None
        op.lpszProgressTitle = None

        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if op.fAnyOperationsAborted:
            return False, "操作被中止"
        if rc != 0:
            return False, f"移入回收站失败（错误码 {rc}）"
        if os.path.exists(full):
            return False, "文件还在原处，回收站操作未生效"
        return True, "已移入回收站（可还原）"
    except Exception as exc:                      # 兜底：不许把异常糊在脸上
        return False, f"移入回收站失败：{exc}"


# 别名：主控 / 面板可以按「进回收站」这个语义调用
move_to_trash = hide_original
