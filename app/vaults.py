"""多库：一个目录里放多个 .pvault，各用各的主密码。

规则（简单到不用教）：
- 输入哪个库的主密码，就进哪个库；不需要选，也没有账号。
- 库名和配色存在**库里**（加密内容），不放注册表；注册表只记文件与顺序，
  所以没解锁的时候，磁盘上看不出这台机器存了谁的名字。
- 新库文件名依次 vault.pvault / vault-2.pvault / vault-3.pvault …
- 两个库不许用同一个主密码：那样"按密码进库"就分不清了，建库/改密码时会拦。
"""

from __future__ import annotations

import glob
import json
import os

REG_NAME = "vaults.json"


def data_dir(primary_path: str) -> str:
    return os.path.dirname(os.path.abspath(primary_path))


def _reg_path(root: str) -> str:
    return os.path.join(root, REG_NAME)


def read_registry(root: str) -> dict:
    try:
        with open(_reg_path(root), "r", encoding="utf-8") as fh:
            data = json.load(fh) or {}
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    data.setdefault("vaults", [])
    data.setdefault("last", "")
    return data


def write_registry(root: str, data: dict) -> None:
    try:
        os.makedirs(root, exist_ok=True)
        tmp = _reg_path(root) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, _reg_path(root))
    except Exception:
        pass


def scan(root: str) -> list[str]:
    """目录里所有库文件（含没进注册表的，比如别人拷过来的）。"""
    found = []
    for p in glob.glob(os.path.join(root, "*.pvault")):
        if os.path.isfile(p):
            found.append(os.path.abspath(p))
    found.sort(key=lambda p: (0 if os.path.basename(p) == "vault.pvault" else 1,
                              os.path.basename(p).lower()))
    return found


def all_vaults(primary_path: str) -> list[str]:
    """注册表里的在前（按登记顺序），扫描到没登记的补在后面。"""
    root = data_dir(primary_path)
    reg = read_registry(root)
    out = []
    for name in reg.get("vaults") or []:
        p = os.path.abspath(os.path.join(root, name))
        if os.path.isfile(p) and p not in out:
            out.append(p)
    for p in scan(root):
        if p not in out:
            out.append(p)
    primary = os.path.abspath(primary_path)
    if primary not in out and os.path.isfile(primary):
        out.insert(0, primary)
    return out


def ensure_registered(primary_path: str) -> None:
    root = data_dir(primary_path)
    reg = read_registry(root)
    names = list(reg.get("vaults") or [])
    changed = False
    for p in all_vaults(primary_path):
        base = os.path.basename(p)
        if base not in names:
            names.append(base)
            changed = True
    if changed:
        reg["vaults"] = names
        write_registry(root, reg)


def new_vault_path(primary_path: str) -> str:
    """给"再建一个库"找个没被占用的文件名。"""
    root = data_dir(primary_path)
    first = os.path.abspath(primary_path)
    if not os.path.exists(first):
        return first
    n = 2
    while n < 100:
        p = os.path.join(root, f"vault-{n}.pvault")
        if not os.path.exists(p):
            return p
        n += 1
    return os.path.join(root, f"vault-{os.getpid()}.pvault")


def mark_last(primary_path: str, used_path: str) -> None:
    root = data_dir(primary_path)
    reg = read_registry(root)
    reg["last"] = os.path.basename(used_path)
    ensure_registered(primary_path)
    reg = read_registry(root)
    reg["last"] = os.path.basename(used_path)
    write_registry(root, reg)


def last_path(primary_path: str) -> str:
    root = data_dir(primary_path)
    reg = read_registry(root)
    name = str(reg.get("last") or "")
    if name:
        p = os.path.abspath(os.path.join(root, name))
        if os.path.isfile(p):
            return p
    return os.path.abspath(primary_path)


def try_order(primary_path: str) -> list[str]:
    """试密码的顺序：上次用的那个先试（常见情况一次就中）。"""
    items = all_vaults(primary_path)
    last = last_path(primary_path)
    if last in items:
        items = [last] + [p for p in items if p != last]
    return items
