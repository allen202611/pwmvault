"""从浏览器/别的密码管理器导出的 CSV 导入。

@ 认得的导出文件

| 来源 | 表头 |
| --- | --- |
| Chrome / Edge | `name,url,username,password,note` |
| Bitwarden | `folder,favorite,type,name,notes,fields,reprompt,login_uri,login_username,login_password,login_totp` |
| 1Password | `Title,Url,Username,Password,OTPAuth,Notes` |
| LastPass | `url,username,password,extra,name,grouping,fav` |
| KeePass(XC) 通用 | `Account,Login Name,Password,Web Site,Comments` |

列名靠别名表认，不靠列顺序；表头大小写、有无 BOM、中文 Excel 另存的 GBK 都吃。

去重口径：**同一站点(host) + 同一账号**已经存在就跳过，不覆盖你库里的东西
（导入是"补",不是"刷新"；想覆盖就先删掉旧的再导）。
"""
from __future__ import annotations

import csv
import io
import os
import re
import secrets
from typing import Any, Optional

# 每个字段的候选列名（都小写比较，空格下划线一律忽略）
_ALIASES = {
    "title": ("name", "title", "account", "web site", "website"),
    "url": ("url", "login_uri", "uri", "website", "web site", "login url", "website url"),
    "account": ("username", "login_username", "login name", "user", "login", "email"),
    "password": ("password", "login_password", "pass"),
    "notes": ("note", "notes", "extra", "comments", "comment"),
    "totp": ("login_totp", "otpauth", "totp", "otp"),
}

MAX_ROWS = 20000


def _norm_key(text: str) -> str:
    return re.sub(r"[\s_]+", " ", str(text or "").strip().lower())


def _pick(header: dict[str, str], field: str) -> Optional[str]:
    """在表头里找这个字段对应的真实列名（两边都先归一，下划线和空格同等对待）。"""
    for want in _ALIASES[field]:
        key = _norm_key(want)
        if key in header:
            return header[key]
    return None


def _read_text(path: str) -> str:
    """CSV 可能是 UTF-8（带/不带 BOM），也可能被 Excel 存成 GBK。"""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def host_of(url: str) -> str:
    """把 URL 归一成 host：去 scheme、去 www.、去端口与路径。"""
    u = str(url or "").strip().lower()
    if not u:
        return ""
    u = re.sub(r"^[a-z][a-z0-9+.-]*://", "", u)
    u = u.split("/")[0].split("?")[0].split("#")[0]
    u = u.split("@")[-1].split(":")[0]
    if u.startswith("www."):
        u = u[4:]
    return u


def read_rows(path: str) -> tuple[list[dict], dict]:
    """读 CSV → (能用的条目, 统计)。不碰库，纯解析，方便单测。"""
    text = _read_text(path)
    if not text.strip():
        raise ValueError("这个文件是空的")
    reader = csv.reader(io.StringIO(text))
    try:
        head = next(reader)
    except StopIteration:
        raise ValueError("这个文件是空的") from None

    header = {_norm_key(h): h for h in head}
    cols = {f: _pick(header, f) for f in _ALIASES}
    if not cols["password"] and not cols["url"]:
        raise ValueError("看不出这是哪家导出的 CSV：既没有 password 列，也没有 url 列")

    index = {src: head.index(src) for src in head}
    # 列名定位用原始表头，逐行按位置取，避免重名表头互相盖
    pos = {}
    for field, src in cols.items():
        pos[field] = index.get(src, -1) if src is not None else -1

    def cell(row: list[str], field: str) -> str:
        i = pos[field]
        if i < 0 or i >= len(row):
            return ""
        return str(row[i] or "").strip()

    items: list[dict] = []
    bad = 0
    for n, row in enumerate(reader, 2):
        if not row or not any(str(c).strip() for c in row):
            continue
        if n > MAX_ROWS + 1:
            raise ValueError(f"行数超过 {MAX_ROWS}，这不像密码保险柜导出文件")
        pwd = cell(row, "password")
        user = cell(row, "account")
        url = cell(row, "url")
        if not pwd and not user:
            bad += 1
            continue
        host = host_of(url)
        title = cell(row, "title") or host or user
        items.append({
            "title": title[:120],
            "url": url[:400],
            "account": user[:200],
            "password": pwd,
            "notes": cell(row, "notes")[:2000],
            "totp": cell(row, "totp")[:400],
            "_host": host,
        })
    return items, {"rows": len(items) + bad, "bad": bad}


def make_entry(item: dict, now: Optional[str] = None) -> dict:
    """CSV 的一行 → 库里的一条。字段名照 pwm-v2，一个不改。"""
    from pwm.format import now_iso

    stamp = now or now_iso()
    return {
        "id": secrets.token_hex(6),
        "title": item.get("title") or "(无标题)",
        "template": "login",
        "url": item.get("url") or "",
        "account": item.get("account") or "",
        "password": item.get("password") or "",
        "totp": item.get("totp") or "",
        "notes": item.get("notes") or "",
        "history": [],
        "createdAt": stamp,
        "updatedAt": stamp,
    }


def existing_keys(vault: Any) -> set[tuple[str, str]]:
    """库里已有的 (host, 账号) 集合，用来跳过重复。"""
    keys: set[tuple[str, str]] = set()
    for e in vault.entries():
        keys.add((host_of(e.get("url") or ""), str(e.get("account") or "").strip().lower()))
    return keys


def merge_into(vault: Any, path: str) -> dict:
    """把 CSV 并进库。返回 {"added","skipped","bad","rows"}；调用方负责刷新界面。

    重复判断：host + 账号（都归一后）已存在 → 跳过。
    没有 host 的（比如只有标题的笔记）按 标题 + 账号 判重。
    """
    items, stats = read_rows(path)
    have = existing_keys(vault)
    added = skipped = 0
    for item in items:
        host = item.get("_host") or ""
        key = (host, str(item.get("account") or "").strip().lower())
        if host:
            dup = key in have
        else:
            dup = any(str(e.get("title") or "").strip().lower() == item["title"].strip().lower()
                      and str(e.get("account") or "").strip().lower() == key[1]
                      for e in vault.entries())
        if dup:
            skipped += 1
            continue
        vault.upsert(make_entry(item))
        have.add(key)
        added += 1
    out = {"added": added, "skipped": skipped, "bad": stats["bad"], "rows": stats["rows"]}
    try:
        if added:
            vault.audit("import", "csv", "ok", detail=f"CSV 导入 {added} 条，跳过 {skipped} 条")
    except Exception:                 # noqa: BLE001
        pass
    return out


def looks_like_csv(path: str) -> bool:
    ext = os.path.splitext(str(path or ""))[1].lower()
    return ext in (".csv", ".txt")
