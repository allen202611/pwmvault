"""信封格式：主密码 -> Argon2id -> AES-256-GCM 整库加密。

格式与网页版 `密码本.html` 完全一致，两边可以互相导入导出：
    {"app":"pwm","v":2,"kdf":{"name":"argon2id","m":65536,"t":3,"p":1,"salt":b64},
     "iv":b64,"ct":b64,"savedAt":iso}
AAD 固定 b"pwm-v2"：信封里任何字段被替换或重放都会解密失败。
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

APP = "pwm"
VERSION = 2
AAD = b"pwm-v2"
HASH_LEN = 32
SALT_LEN = 16
IV_LEN = 12

# m 单位为 KiB。64MiB / t=3 / p=1 与网页版逐字节一致。
DEFAULT_KDF = {"name": "argon2id", "m": 65536, "t": 3, "p": 1}


class BadPassword(Exception):
    """主密码不对（或信封被篡改——GCM 无法区分这两件事，这是设计上的取舍）。"""


class BadEnvelope(Exception):
    """信封结构不对 / 版本不支持。"""


def b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def new_vault_id() -> str:
    """库身份：8 位小写 hex（可选顶层字段 vaultId，不参与 AAD）。"""
    return secrets.token_hex(4)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def derive(password: str, salt: bytes, kdf: dict[str, Any]) -> bytes:
    if kdf.get("name") != "argon2id":
        raise BadEnvelope("只支持 argon2id")
    return hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=int(kdf["t"]),
        memory_cost=int(kdf["m"]),
        parallelism=int(kdf["p"]),
        hash_len=HASH_LEN,
        type=Type.ID,
    )


def seal(password: str, payload: Any, kdf: dict[str, Any] | None = None) -> tuple[dict, bytes]:
    """加密成信封，同时把派生出的密钥交回去（解锁后要留在内存里复用）。"""
    params = dict(kdf or DEFAULT_KDF)
    params.pop("salt", None)
    salt = secrets.token_bytes(SALT_LEN)
    key = derive(password, salt, params)
    iv = secrets.token_bytes(IV_LEN)
    plain = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = AESGCM(key).encrypt(iv, plain, AAD)
    env = {
        "app": APP,
        "v": VERSION,
        "kdf": {**params, "salt": b64e(salt)},
        "iv": b64e(iv),
        "ct": b64e(ct),
        "savedAt": now_iso(),
    }
    return env, key


def open_with_key(key: bytes, env: dict) -> Any:
    if env.get("app") != APP:
        raise BadEnvelope("不是密码本文件")
    if int(env.get("v", 0)) != VERSION:
        raise BadEnvelope(f"库版本 {env.get('v')} 不支持")
    try:
        plain = AESGCM(key).decrypt(b64d(env["iv"]), b64d(env["ct"]), AAD)
    except InvalidTag as exc:
        raise BadPassword("主密码不对") from exc
    return json.loads(plain.decode("utf-8"))


def open_envelope(password: str, env: dict) -> tuple[Any, bytes]:
    """用主密码解开信封，返回 (数据, 派生出的密钥)。"""
    if env.get("app") != APP:
        raise BadEnvelope("不是密码本文件")
    if int(env.get("v", 0)) != VERSION:
        raise BadEnvelope(f"库版本 {env.get('v')} 不支持")
    salt = b64d(env["kdf"]["salt"])
    key = derive(password, salt, env["kdf"])
    return open_with_key(key, env), key


# --------------------------------------------------------------------------
# 救援码：主密码忘了的最后一条路
# --------------------------------------------------------------------------
# 做法：密码派生出的那把 key 本身不变，另外用「救援码」派生的另一把钥匙
# 把 key 再包一层，存进信封的 recovery 字段。
#   - 库的主体密文一个字节没动，格式仍是 pwm-v2，老版本软件照样能读；
#   - 有救援码就能解出 key，进而解整库；
#   - 代价：安全性变成「主密码 与 救援码 取弱」，所以救援码是 24 位随机字符
#     （约 120 位熵），比任何人的主密码都强。
RECOVERY_AAD = b"pwm-v2-recovery"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # 去掉 I O 0 1，抄写不会认错
CODE_GROUPS = 6
CODE_PER = 4          # 6 × 4 = 24 位
RECOVERY_KDF = {"name": "argon2id", "m": 65536, "t": 3, "p": 1}


def new_recovery_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET)
                  for _ in range(CODE_GROUPS * CODE_PER))
    return "-".join(raw[i:i + CODE_PER]
                    for i in range(0, len(raw), CODE_PER))


def normalize_code(code: str) -> str:
    """去掉横线和空格，统一大写：用户抄的时候常写成小写、少一根横线。"""
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def wrap_recovery(key: bytes, code: str, kdf: dict | None = None) -> dict:
    params = dict(kdf or RECOVERY_KDF)
    params.pop("salt", None)
    salt = secrets.token_bytes(SALT_LEN)
    k = derive(normalize_code(code), salt, params)
    iv = secrets.token_bytes(IV_LEN)
    wrapped = AESGCM(k).encrypt(iv, key, RECOVERY_AAD)
    return {"kdf": {**params, "salt": b64e(salt)},
            "iv": b64e(iv), "rk": b64e(wrapped), "createdAt": now_iso()}


def open_recovery(env: dict, code: str) -> tuple[Any, bytes]:
    """用救援码解信封，返回 (数据, 密钥)。密码错/码错都是 BadPassword。"""
    if env.get("app") != APP:
        raise BadEnvelope("不是密码本文件")
    if int(env.get("v", 0)) != VERSION:
        raise BadEnvelope(f"库版本 {env.get('v')} 不支持")
    block = env.get("recovery") or {}
    if not block.get("rk"):
        raise BadEnvelope("这个库没设救援码")
    k = derive(normalize_code(code), b64d(block["kdf"]["salt"]), block["kdf"])
    try:
        key = AESGCM(k).decrypt(b64d(block["iv"]), b64d(block["rk"]), RECOVERY_AAD)
    except InvalidTag as exc:
        raise BadPassword("救援码不对") from exc
    return open_with_key(key, env), key


def has_recovery(env: dict | None) -> bool:
    return bool((env or {}).get("recovery", {}).get("rk"))


def read_file(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_file_atomic(path: str, env: dict) -> None:
    """临时文件 + os.replace。

    临时文件名必须唯一：服务线程和界面线程可能同时写同一个库，共用一个
    `path.tmp` 会互相截断（实测能把主库写成两段 JSON）。
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(env, fh, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass
