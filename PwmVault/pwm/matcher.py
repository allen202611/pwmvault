"""目标匹配与身份消歧。

只做「同域后缀精确匹配」，不做子串、不做正则、不做相似度。
宁可不动，也绝不猜。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Iterable
from urllib.parse import urlsplit

# 这些后缀不允许单独当目标绑定，否则"绑 com 就全中"
PUBLIC_SUFFIX = {
    "com", "net", "org", "cn", "io", "co", "gov", "edu", "me", "app", "dev",
    "cc", "top", "xyz", "info", "biz", "tv", "site", "online", "shop", "vip",
    "com.cn", "net.cn", "org.cn", "gov.cn", "edu.cn",
    "co.uk", "co.jp", "com.hk", "com.tw", "co.kr", "com.au", "com.sg",
}


def norm_host(value: str) -> str:
    """把 URL / 域名 / 带端口的字符串统一成小写主机名。"""
    text = (value or "").strip().lower()
    if not text:
        return ""
    if "://" in text:
        try:
            host = urlsplit(text).hostname or ""
        except ValueError:
            host = ""
        return host.rstrip(".")
    text = text.split("/")[0].split("?")[0]
    if text.count(":") == 1:  # 去掉端口
        text = text.split(":")[0]
    return text.strip().rstrip(".")


def registrable(host: str) -> str:
    """取 eTLD+1：mail.qq.com -> qq.com；保留 PUBLIC_SUFFIX 规则，够用即可。"""
    host = norm_host(host)
    if not host:
        return ""
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    last2 = ".".join(parts[-2:])
    if last2 in PUBLIC_SUFFIX:
        return ".".join(parts[-3:])
    return last2


def domain_hit(host: str, target: str) -> bool:
    """host 命中 target：完全相等，或 host 是 target 的子域。"""
    host = norm_host(host)
    target = norm_host(target)
    if not host or not target:
        return False
    if target in PUBLIC_SUFFIX:
        return False
    return host == target or host.endswith("." + target)


def _targets(entry: dict) -> list[dict]:
    out = []
    for item in entry.get("targets") or []:
        if isinstance(item, dict) and item.get("value"):
            out.append({"type": item.get("type") or "domain", "value": str(item["value"])})
        elif isinstance(item, str) and item:
            out.append({"type": "domain", "value": item})
    return out


def entry_hits(entry: dict, target: dict) -> bool:
    """这个身份是否绑定到给定目标（含排除规则）。"""
    kind = (target.get("kind") or "domain").lower()
    value = str(target.get("value") or "")

    excludes = [norm_host(x) for x in (entry.get("excludes") or [])]
    if kind == "domain":
        host = norm_host(value)
        for bad in excludes:
            if bad and domain_hit(host, bad):
                return False
    else:
        for bad in (entry.get("excludes") or []):
            if bad and bad.lower().strip() in value.lower():
                return False

    for t in _targets(entry):
        ttype = t["type"].lower()
        if kind == "domain" and ttype == "domain":
            if domain_hit(value, t["value"]):
                return True
        elif kind == "exe" and ttype == "exe":
            left = value.replace("\\", "/").rsplit("/", 1)[-1].lower()
            right = t["value"].replace("\\", "/").rsplit("/", 1)[-1].lower()
            if left and left == right:
                return True
        elif kind == "window" and ttype == "window":
            pattern = t["value"]
            try:
                if re.search(pattern, value, re.IGNORECASE):
                    return True
            except re.error:
                if pattern.lower() in value.lower():
                    return True
    return False


def _used_recently(entry: dict, days: int = 7) -> bool:
    stamp = entry.get("lastUsed") or entry.get("lastUsedAt")
    if not stamp:
        return False
    try:
        when = datetime.fromisoformat(str(stamp))
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - when < timedelta(days=days)


def resolve(entries: Iterable[dict], target: dict) -> dict:
    """返回 {candidates, defaultId, why, needChoice}。不含任何秘密字段。

    三级消歧：① 上下文命中唯一 -> ② 浮层让用户选 -> ③ 拒绝填充。
    """
    # 机密笔记不参与填充：它没有账号密码，被匹配进来只会造成"填了个空"
    alive = [e for e in entries if not e.get("deletedAt") and (e.get("template") or "login") != "note"]
    hits = [e for e in alive if entry_hits(e, target)]

    if not hits:
        return {"candidates": [], "defaultId": None, "why": "没有绑定到这个目标的身份", "needChoice": False}

    def brief(entry: dict) -> dict:
        return {
            "id": entry.get("id"),
            "label": entry.get("title") or "(未命名)",
            "account": entry.get("account") or "",
            "template": entry.get("template") or "login",
            "lastUsed": entry.get("lastUsed") or entry.get("lastUsedAt"),
        }

    if len(hits) == 1:
        only = hits[0]
        return {"candidates": [brief(only)], "defaultId": only.get("id"),
                "why": "只匹配到这一个身份", "needChoice": False}

    recent = [e for e in hits if _used_recently(e)]
    if len(recent) == 1:
        return {
            "candidates": [brief(e) for e in hits],
            "defaultId": recent[0].get("id"),
            "why": "按最近使用记录",
            "needChoice": False,
        }

    return {
        "candidates": [brief(e) for e in hits],
        "defaultId": None,
        "why": "同一目标下有多个身份，需要确认是哪一个",
        "needChoice": True,
    }
