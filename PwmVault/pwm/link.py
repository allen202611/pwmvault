# -*- coding: utf-8 -*-
"""一键联动巧手：找它、验它、把库钥匙交给它、记上开关。

三件事一次做完，中间任何一步不成立就停在那一步并说清原因——
"找不到巧手"和"巧手装了但服务没开"是两种完全不同的情况，不能混成一句失败。
"""
from __future__ import annotations

from typing import Optional

from . import discover, host_unlock, keyhost

MIN_KEY = 32


def _fail(msg: str, probe: dict, steps: list) -> dict:
    return {"ok": False, "msg": msg, "probe": probe, "steps": steps}


def link(home: str, env: Optional[dict], key: Optional[bytes],
         cfg: Optional[dict] = None) -> dict:
    """一键联动。调用前库必须已解锁（key 为 32 字节内容密钥）。"""
    steps: list[dict] = []
    info = discover.probe(cfg)
    if not info.get("ok"):
        return _fail(info.get("reason") or "没找到巧手的安装目录", info, steps)
    steps.append({"name": "find", "ok": True,
                  "detail": f"{info['root']}（{info['how']}）"})
    if not info.get("canLink"):
        return _fail(info.get("reason") or "巧手现在接不了", info, steps)

    vid = str((env or {}).get("vaultId") or "")
    if not vid:
        return _fail("拿不到库 ID", info, steps)
    if not key or len(key) < MIN_KEY:
        return _fail("库还没解锁", info, steps)

    res = keyhost.enroll(vid, bytes(key), cfg={"root": info["root"]})
    ok = bool(res.get("ok"))
    detail = str(res.get("code") or res.get("msg") or "ok")
    if res.get("why"):
        detail += " / " + str(res.get("why"))
    steps.append({"name": "enroll", "ok": ok, "detail": detail})
    if not ok:
        return _fail("巧手服务没接受钥匙：" + detail, info, steps)

    try:
        host_unlock.seal(home, env or {}, bytes(key))
    except Exception as exc:                       # noqa: BLE001
        steps.append({"name": "seal", "ok": False, "detail": type(exc).__name__})
        return _fail("本地托管封包没写成：" + str(exc), info, steps)
    host_unlock.set_enabled(home, True)
    steps.append({"name": "seal", "ok": True, "detail": host_unlock.seal_path(home)})
    return {"ok": True, "msg": "已联动，巧手可无人值守解锁", "probe": info, "steps": steps}


def unlink(home: str, env: Optional[dict] = None) -> dict:
    """撤销：本地封包删掉，并把服务端那把钥匙也撤了。"""
    steps: list[dict] = []
    gone = host_unlock.revoke(home)
    steps.append({"name": "unseal", "ok": True, "detail": "已删" if gone else "本来就没有"})
    host_unlock.set_enabled(home, False)
    vid = str((env or {}).get("vaultId") or "")
    if vid:
        try:
            res = keyhost.revoke(vid)
            steps.append({"name": "revoke", "ok": bool(res.get("ok")),
                          "detail": str(res.get("code") or res.get("msg") or "ok")})
        except Exception as exc:                   # noqa: BLE001
            steps.append({"name": "revoke", "ok": False, "detail": type(exc).__name__})
    return {"ok": True, "msg": "已解除联动，巧手需要你重新解锁", "steps": steps}


def state(home: str, env: Optional[dict] = None) -> dict:
    """设置页要显示的那一行状态：探到没、服务开没、封包在不在。"""
    info = discover.probe()
    seal = host_unlock.status(home, env)
    return {
        "probe": info,
        "sealed": bool(seal.get("present")),
        "stale": bool(seal.get("stale")),
        "sealReason": seal.get("reason") or "",
        "linked": bool(seal.get("present")) and bool(info.get("canLink")),
    }


def describe(st: dict) -> str:
    """把状态压成一句短话（设置页那行只有两百多像素，长了会被截断）。"""
    probe = st.get("probe") or {}
    if not probe.get("ok"):
        return "未检测到巧手"
    if probe.get("service") not in ("running", "pending"):
        return "巧手服务没开"
    if st.get("sealed"):
        if st.get("stale"):
            return "已联动 · 需重新验证"
        return "已联动"
    return "巧手已在 · 还没联动"


def describe_long(st: dict) -> str:
    """悬停提示用的详细版：路径、怎么找到的、封包时间。"""
    probe = st.get("probe") or {}
    if not probe.get("ok"):
        return "没找到巧手的安装目录。装好巧手（或把它的服务启动起来）再点一次。"
    parts = [
        "巧手：%s" % probe.get("root"),
        "怎么找到：%s" % probe.get("how"),
        "服务：%s" % probe.get("service"),
        "请求目录：%s" % probe.get("vaultkeyDir"),
    ]
    if st.get("sealed"):
        parts.append("托管封包：%s" % ("有效" if not st.get("stale") else
                                    "失效（%s）" % st.get("sealReason")))
    else:
        parts.append("托管封包：没有")
    return "\n".join(parts)
