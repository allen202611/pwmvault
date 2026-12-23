# -*- coding: utf-8 -*-
"""同一条目下的多种「登录方式」：邮箱、手机、用户名……共用同一个密码。

和「多身份」是两件事：
  - 登录方式（本模块）：同一个账号，能用邮箱登也能用手机登，密码只有一套。
    数据落在 entry["logins"] = [{"kind": "手机", "value": "138..."}]
  - 多身份：同站点两套完全不同的账号密码，那属于两条独立条目（列表里显示成两条）。

向后兼容：0.7.7/0.7.8 存过 entry["identities"]（带密码的多身份），
读的时候把第 2 个起的账号折成登录方式；它们各自的密码如果和主密码不同，
就留在该条登录方式的 password 里，不丢数据；老字段读完不写、也不删。
"""
from __future__ import annotations

KINDS = ("邮箱", "手机", "用户名", "其他")


def guess(value: str) -> str:
    """按账号形状猜这是哪种登录方式。"""
    v = str(value or "").strip()
    if "@" in v:
        return "邮箱"
    if v.isdigit() and len(v) >= 7:
        return "手机"
    return "用户名"


def _clean(item: dict) -> dict:
    out = {"kind": str(item.get("kind") or "").strip() or guess(item.get("value")),
           "value": str(item.get("value") or "").strip()}
    pwd = str(item.get("password") or "")
    if pwd:
        out["password"] = pwd
    return out


def of(entry: dict) -> list[dict]:
    """全部登录方式，主账号永远排第一（primary=True）。"""
    e = entry or {}
    main = str(e.get("account") or "").strip()
    out = [{"kind": str(e.get("accountKind") or "").strip() or guess(main),
            "value": main, "password": str(e.get("password") or ""), "primary": True}]
    raw = e.get("logins")
    if isinstance(raw, list) and raw:
        for x in raw:
            if isinstance(x, dict) and str(x.get("value") or "").strip():
                it = _clean(x)
                it["primary"] = False
                out.append(it)
        return out
    # 老数据：identities 里第 2 个起
    legacy = e.get("identities")
    if isinstance(legacy, list) and len(legacy) > 1:
        for x in legacy[1:]:
            if not isinstance(x, dict):
                continue
            val = str(x.get("account") or "").strip()
            if not val:
                continue
            it = {"kind": str(x.get("label") or "").strip() or guess(val),
                  "value": val, "primary": False}
            pwd = str(x.get("password") or "")
            if pwd and pwd != out[0]["password"]:
                it["password"] = pwd
            out.append(it)
    return out


def extras(entry: dict) -> list[dict]:
    """除主账号之外的登录方式（表单里「+」加的那些）。"""
    return [it for it in of(entry) if not it.get("primary")]


def apply(entry: dict, items: list[dict]) -> dict:
    """把「附加登录方式」写回条目；一个都没有就把字段收掉。"""
    keep = []
    for x in items or []:
        if not isinstance(x, dict):
            continue
        it = _clean(x)
        if not it["value"]:
            continue
        it.pop("primary", None)
        keep.append(it)
    if keep:
        entry["logins"] = keep
    else:
        entry.pop("logins", None)
    entry.pop("identities", None)      # 升到新结构后不再写老字段
    return entry


def count(entry: dict) -> int:
    return max(1, len(of(entry)))


def password_for(entry: dict, item: dict | None) -> str:
    """某登录方式该用哪套密码：它自己带就用它自己的，否则用条目的。"""
    if item and item.get("password"):
        return str(item["password"])
    return str((entry or {}).get("password") or "")
