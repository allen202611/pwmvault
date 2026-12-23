"""给 AI / Agent 用的能力层：查站、取密码、取动态码。

只做读，不写库。MCP / HTTP / 命令行三个外壳全部复用这一层，
所以"哪个客户端、走哪条路"不影响行为，只影响怎么把结果送到模型手里。

安全上只有一条铁律：**明文密码默认不给**。
- allowPlain 关着：search / otp / status 可用，get 直接拒绝
- allowPlain 开着：每个客户端还要各自被"信任"过一次，才回明文
"""
from __future__ import annotations

import json
import os
import secrets
from typing import Optional

from . import matcher, totp

AGENT_FILE = "agent.json"
DEFAULT_PORTS = (47880, 47881, 47882, 47883, 47884)

# 一次调用最多回多少条，免得模型被塞爆
MAX_ITEMS = 40


# ---------------------------------------------------------------- 配置

def agent_path(home: str) -> str:
    return os.path.join(home, AGENT_FILE)


def load_cfg(home: str) -> dict:
    path = agent_path(home)
    cfg = {"token": "", "port": 0, "enabled": False, "allowPlain": False, "clients": {}}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in cfg})
    except (OSError, ValueError):
        pass
    if not isinstance(cfg.get("clients"), dict):
        cfg["clients"] = {}
    return cfg


def save_cfg(home: str, cfg: dict) -> None:
    path = agent_path(home)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def new_token() -> str:
    return secrets.token_hex(24)


def ensure_token(home: str) -> dict:
    """没有 token 就发一个；返回最新配置。"""
    cfg = load_cfg(home)
    if not cfg.get("token"):
        cfg["token"] = new_token()
    save_cfg(home, cfg)
    return cfg


def client_state(cfg: dict, client: str) -> dict:
    row = (cfg.get("clients") or {}).get(client or "") or {}
    return {
        "trusted": bool(row.get("trusted")),
        "allowPlain": bool(row.get("allowPlain")),
        "lastSeen": row.get("lastSeen") or "",
    }


def trust_client(home: str, client: str, allow_plain: bool = False) -> dict:
    cfg = load_cfg(home)
    if not client:
        return cfg
    row = dict((cfg.get("clients") or {}).get(client) or {})
    row["trusted"] = True
    row["allowPlain"] = bool(allow_plain) or bool(row.get("allowPlain"))
    cfg.setdefault("clients", {})[client] = row
    save_cfg(home, cfg)
    return cfg


def touch_client(home: str, client: str, stamp: str = "") -> None:
    if not client:
        return
    cfg = load_cfg(home)
    row = dict((cfg.get("clients") or {}).get(client) or {})
    if stamp:
        row["lastSeen"] = stamp
    cfg.setdefault("clients", {})[client] = row
    save_cfg(home, cfg)


# ---------------------------------------------------------------- 能力

def _hosts(entry: dict) -> list[str]:
    out = []
    for item in matcher._targets(entry):
        if str(item.get("type") or "").lower() == "domain":
            out.append(str(item.get("value") or ""))
    return [h for h in out if h]


def _login_url(entry: dict, hint=None) -> str:
    """条目的登录页。hint(title)->url 能给更准的登录页时优先用它。

    老条目常把主页存成网址（例如「QQ邮箱」存的是 im.qq.com），
    这里不改用户数据，只在给 AI 的结果里补一个更贴的 loginUrl。
    """
    url = str(entry.get("url") or "")
    if not callable(hint):
        return ""
    try:
        better = str(hint(str(entry.get("title") or "")) or "")
    except Exception:
        return ""
    if not better or better == url:
        return ""
    return better


def brief(entry: dict, hint=None) -> dict:
    out = {
        "id": entry.get("id"),
        "title": entry.get("title") or "(未命名)",
        "account": entry.get("account") or "",
        "hosts": _hosts(entry),
        "hasPassword": bool(entry.get("password")),
        "hasOtp": bool(entry.get("totp")),
        "url": entry.get("url") or "",
    }
    better = _login_url(entry, hint)
    if better:
        out["loginUrl"] = better
    return out


def _alive(vault) -> list[dict]:
    out = []
    for entry in vault.entries():
        if entry.get("deletedAt"):
            continue
        if (entry.get("template") or "login") == "note":
            continue
        out.append(entry)
    return out


def _score(entry: dict, query: str) -> int:
    q = (query or "").strip().lower()
    if not q:
        return 1
    if q == str(entry.get("id") or "").lower():
        return 100
    title = str(entry.get("title") or "").lower()
    account = str(entry.get("account") or "").lower()
    hosts = [h.lower() for h in _hosts(entry)]
    url = str(entry.get("url") or "").lower()

    if title and title == q:
        return 92
    q_host = matcher.norm_host(q)
    q_reg = matcher.registrable(q_host)
    for host in hosts:
        if q_host and q_host == host:
            return 90
        if q_reg and q_reg == matcher.registrable(host):
            return 82
    if title and q in title:
        return 74
    for host in hosts:
        if q in host or (len(q) >= 3 and host.split(".")[0] in q):
            return 66
    if url and q in url:
        return 62
    if account and q in account:
        return 58
    return 0


def match(entries: list[dict], query: str) -> list[dict]:
    """按分数排序返回命中的条目（原条目，不是简报）。"""
    scored = [(_score(e, query), e) for e in entries]
    scored = [(s, e) for s, e in scored if s > 0]
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("title") or "")))
    return [e for _, e in scored]


def search(vault, query: str = "", limit: int = 12, hint=None) -> dict:
    if not vault.unlocked:
        return {"ok": False, "result": "locked",
                "error": "保险柜锁着。让用户在密码保险柜窗口里解锁后再试。"}
    items = _alive(vault)
    hits = match(items, query) if (query or "").strip() else items
    limit = max(1, min(int(limit or 12), MAX_ITEMS))
    return {"ok": True, "total": len(items), "count": len(hits),
            "items": [brief(e, hint) for e in hits[:limit]]}


def _pick(vault, query: str, account: str = "", hint=None) -> tuple[Optional[dict], dict]:
    """把 query(+account) 解析成唯一一条。解析不了就返回 (None, 说明)。"""
    items = _alive(vault)
    if not items:
        return None, {"ok": False, "result": "empty", "error": "保险柜里还没有可用的登录条目"}
    hits = match(items, query)
    if not hits:
        return None, {"ok": False, "result": "not_found",
                      "error": f"没有匹配「{query}」的条目",
                      "hint": "先调用 vault_search 看有哪些站点",
                      "known": [brief(e, hint) for e in items[:MAX_ITEMS]]}
    want = (account or "").strip().lower()
    if want:
        narrowed = [e for e in hits
                    if want in str(e.get("account") or "").lower()
                    or want in str(e.get("title") or "").lower()]
        if narrowed:
            hits = narrowed
    if len(hits) == 1:
        return hits[0], {}
    # 多条：分数最高的唯一领先就用它，否则要求指定账号
    if len(hits) >= 2:
        top = _score(hits[0], query)
        second = _score(hits[1], query)
        if top > second:
            return hits[0], {}
    return None, {"ok": False, "result": "need_account",
                  "error": "匹配到多条，需要指定账号",
                  "candidates": [brief(e, hint) for e in hits[:MAX_ITEMS]]}


def get(vault, home: str, query: str, account: str = "", with_otp: bool = True,
        allow_plain: bool = False, hint=None) -> dict:
    """取账号密码。allow_plain=False 时一律拒绝（调用方必须自己检查并传入）。"""
    if not vault.unlocked:
        return {"ok": False, "result": "locked",
                "error": "保险柜锁着。让用户在密码保险柜窗口里解锁后再试。"}
    if not allow_plain:
        return {"ok": False, "result": "denied",
                "error": "没有读取明文密码的权限。在密码保险柜 → 设置 → 给 AI 用 里打开「允许读取密码」。"}
    entry, why = _pick(vault, query, account, hint)
    if entry is None:
        return why
    out = {
        "ok": True,
        "title": entry.get("title") or "",
        "account": entry.get("account") or "",
        "password": entry.get("password") or "",
        "url": _login_url(entry, hint) or (entry.get("url") or ""),
        "hosts": _hosts(entry),
    }
    if with_otp and entry.get("totp"):
        code = totp.code_at(entry.get("totp") or "")
        if code:
            out["otp"] = code
            out["otpRemaining"] = totp.remaining()
    return out


def otp(vault, query: str, account: str = "", hint=None) -> dict:
    if not vault.unlocked:
        return {"ok": False, "result": "locked",
                "error": "保险柜锁着。让用户在密码保险柜窗口里解锁后再试。"}
    entry, why = _pick(vault, query, account, hint)
    if entry is None:
        return why
    if not entry.get("totp"):
        return {"ok": False, "result": "no_otp",
                "error": f"「{entry.get('title') or ''}」没有配置动态码"}
    code = totp.code_at(entry.get("totp") or "")
    if not code:
        return {"ok": False, "result": "error", "error": "动态码种子无效"}
    return {"ok": True, "title": entry.get("title") or "", "code": code,
            "remaining": totp.remaining()}


def status(vault, home: str) -> dict:
    cfg = load_cfg(home)
    state = "missing"
    if vault.exists:
        state = "unlocked" if vault.unlocked else "locked"
    count = len(_alive(vault)) if vault.unlocked else None
    return {
        "ok": True,
        "vault": state,
        "count": count,
        "allowPlain": bool(cfg.get("allowPlain")),
        "clients": sorted((cfg.get("clients") or {}).keys()),
    }
