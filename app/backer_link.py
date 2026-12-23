# -*- coding: utf-8 -*-
"""跨端赞助者徽章（BackerLink）：和巧手共用一份状态，各自离线验签。

契约（与巧手约定，2026-12 定稿）：
* 感谢码里只有 `tier / issuedAt / fp / 版本`，外加签发方签名 `sig`；
  两端用同一枚 Ed25519 公钥验签，谁也不读对方的库。
* 共享状态：`%LOCALAPPDATA%\\BackerLink\\state.json`，字段 `tier, joinedAt, fp, source, sig`。
  本模块**额外**接受一个 `code` 字段（原始感谢码），因为签名私钥只在发码端，
  没有私钥的一端写不出合法 sig；带 `code` 时改验 `code`，两端都能验。
* 冲突：两端档位不同取较高者；`fp` 不同视为不同赞助者，不合并。
* 坏文件 / 签名不符：一律忽略、回默认态，不抛异常、不弹窗。
* 隐私：只写指纹与档位，不写姓名、邮箱、订单号、金额。

这一层只做"仪式感"标记，不参与任何功能开关：没赞助一样能用全部功能。
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import time
from datetime import date
from pathlib import Path

try:                      # 打包里一定有；源码环境下也不该缺
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
except Exception:         # pragma: no cover - 没装密码学库时退化成"永远不亮"
    Ed25519PublicKey = None  # type: ignore[assignment]

# 与巧手 dp/license.py 的 PUBLIC_KEY_B64 必须是同一枚，换钥要两端一起换
PUBLIC_KEY_B64 = "wTm5O0PxxThb0RPb9e7W3akEKKpBqJKeS5mSRU6AI68="

# 六档：key 与巧手完全一致；顺序即高低
TIERS: dict[str, dict] = {
    "supporter": {"zh": "支持者",   "badge": "铜环",        "color": "#B07A4A"},
    "fellow":    {"zh": "同行者",   "badge": "银环",        "color": "#8C97A8"},
    "builder":   {"zh": "共建者",   "badge": "金环",        "color": "#C9A227"},
    "guide":     {"zh": "引路人",   "badge": "星芒",        "color": "#6C5CE7"},
    "partner":   {"zh": "同行伙伴", "badge": "星轨",        "color": "#2D9CDB"},
    "lifetime":  {"zh": "终身同行", "badge": "星轨+金环",   "color": "#D4AF37"},
}
ORDER = ["supporter", "fellow", "builder", "guide", "partner", "lifetime"]
STATE_NAME = "state.json"
LOCK_NAME = "state.lock"


def rank(tier: str) -> int:
    try:
        return ORDER.index(str(tier))
    except ValueError:
        return -1


def tier_color(tier: str, high_contrast: bool = False, dark: bool = True) -> str:
    """高对比模式下必须降为纯黑/纯白：档位只靠形状+文字区分，不靠颜色。"""
    if high_contrast:
        return "#FFFFFF" if dark else "#000000"
    return (TIERS.get(str(tier)) or TIERS["supporter"])["color"]


def title_of(tier: str) -> str:
    return (TIERS.get(str(tier)) or TIERS["supporter"])["zh"]


def badge_of(tier: str) -> str:
    return (TIERS.get(str(tier)) or TIERS["supporter"])["badge"]


def chip_text(tier: str) -> str:
    """列表页小徽章上的一行字：称号 + 形状，低视力只读文字也能分清档。"""
    return f"{title_of(tier)} · {badge_of(tier)}"


# ---------------------------------------------------------------- 验签
def canon(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def verify_sig(body: dict, sig_b64: str) -> bool:
    if not sig_b64 or Ed25519PublicKey is None:
        return False
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBLIC_KEY_B64))
        key.verify(base64.b64decode(sig_b64), canon(body))
        return True
    except Exception:
        return False


def verify_code(text: str) -> dict:
    """验一枚感谢码。返回 {ok, tier, fp, issued, exp, forever} 或 {ok:False, code}。"""
    raw = (text or "").strip()
    if not raw:
        return {"ok": False, "code": "EMPTY"}
    data = None
    try:
        data = json.loads(raw)
    except Exception:
        try:
            data = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
        except Exception:
            return {"ok": False, "code": "NOT_A_CODE"}
    if not isinstance(data, dict):
        return {"ok": False, "code": "NOT_A_CODE"}
    data = dict(data)
    sig = str(data.pop("sig", "") or "")
    if not sig:
        return {"ok": False, "code": "NO_SIG"}
    if str(data.get("kind") or "backer") != "backer":
        return {"ok": False, "code": "WRONG_KIND"}
    if not verify_sig(data, sig):
        return {"ok": False, "code": "SIGNATURE"}
    tier = str(data.get("tier") or "")
    if tier not in TIERS:
        return {"ok": False, "code": "UNKNOWN_TIER"}
    forever = bool(data.get("forever")) or bool(TIERS[tier].get("forever"))
    exp = str(data.get("exp") or "")
    if exp and not forever:
        try:
            if date.fromisoformat(exp) < date.today():
                return {"ok": False, "code": "EXPIRED"}
        except Exception:
            return {"ok": False, "code": "BAD_DATE"}
    # 契约里写作 issuedAt / 版本，巧手现有码写的是 granted / v，两种都收
    issued = str(data.get("issuedAt") or data.get("granted") or "")
    return {"ok": True, "tier": tier, "fp": str(data.get("fp") or "-"),
            "issued": issued, "exp": exp, "forever": forever, "code": raw}


# ---------------------------------------------------------------- 共享状态
def link_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or ""
    p = Path(base) / "BackerLink" if base else Path.home() / ".backerlink"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return p


def state_path() -> Path:
    return link_dir() / STATE_NAME


@contextlib.contextmanager
def _lock(timeout: float = 0.4):
    """两端可能同时写：拿 state.lock 独占 1 字节，最多等 timeout，拿不到就放弃本次写。"""
    fh = None
    ok = False
    try:
        fh = open(link_dir() / LOCK_NAME, "a+b")
        try:
            import msvcrt
            deadline = time.time() + timeout
            while True:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    ok = True
                    break
                except OSError:
                    if time.time() >= deadline:
                        break
                    time.sleep(0.025)
        except ImportError:      # 非 Windows：不存在双端同时写的问题
            ok = True
    except Exception:
        ok = False
    try:
        yield ok
    finally:
        if fh is not None:
            if ok:
                try:
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                except Exception:
                    pass
            try:
                fh.close()
            except Exception:
                pass


def _parse_state(data) -> dict:
    """把一份 state 验成 {on, tier, fp, joinedAt, source}；任何不对都回默认态。"""
    if not isinstance(data, dict):
        return {"on": False, "reason": "BAD_STATE"}
    body = dict(data)
    sig = str(body.get("sig") or "")
    code = str(body.get("code") or "")
    tier = str(body.get("tier") or "")
    fp = str(body.get("fp") or "-")

    if code:
        res = verify_code(code)
        if not res.get("ok"):
            return {"on": False, "reason": res.get("code")}
        # 状态里的档位/指纹必须和码一致，不一致按损坏处理（不回一半亮一半）
        if tier and tier != res["tier"]:
            return {"on": False, "reason": "TIER_MISMATCH"}
        if fp not in ("", "-", res["fp"]):
            return {"on": False, "reason": "FP_MISMATCH"}
        tier, fp = res["tier"], res["fp"]
    elif sig:
        body.pop("sig", None)
        if not verify_sig(body, sig):
            return {"on": False, "reason": "SIGNATURE"}
    else:
        return {"on": False, "reason": "NO_SIG"}

    if tier not in TIERS:
        return {"on": False, "reason": "UNKNOWN_TIER"}
    return {"on": True, "tier": tier, "fp": fp,
            "joinedAt": str(data.get("joinedAt") or ""),
            "source": str(data.get("source") or "")}


def read_state() -> dict:
    """启动时读；没有/坏掉/签名不符一律回 {on: False}，绝不抛异常。"""
    try:
        p = state_path()
        if not p.exists():
            return {"on": False, "reason": "NO_FILE"}
        return _parse_state(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return {"on": False, "reason": "READ_FAIL"}


def write_state(tier: str, fp: str = "-", source: str = "pwmvault",
                code: str = "", signing_key: bytes | None = None) -> dict:
    """先读后写 + 文件锁 + 原子替换；档位取高、指纹不同不合并。"""
    if tier not in TIERS:
        return {"ok": False, "code": "UNKNOWN_TIER"}
    with _lock() as locked:
        if not locked:
            return {"ok": False, "code": "LOCKED"}
        cur = read_state()
        if cur.get("on"):
            if rank(cur["tier"]) > rank(tier):
                return {"ok": True, "kept": cur["tier"]}
            if rank(cur["tier"]) == rank(tier) and cur.get("fp") not in ("", "-", fp):
                return {"ok": True, "kept": cur["tier"], "reason": "OTHER_BACKER"}
        body = {"v": 1, "tier": tier, "joinedAt": date.today().isoformat(),
                "fp": fp or "-", "source": source}
        if code:
            body["code"] = code
            # 契约要求共享状态里就带 sig：把码里的签名原样抄进来，
            # 读端有 code 就按 code 整枚验，没有 code 才退回按 body 验 sig。
            try:
                d = json.loads(code)
            except Exception:
                try:
                    d = json.loads(base64.b64decode(code + "=" * (-len(code) % 4)).decode("utf-8"))
                except Exception:
                    d = {}
            if isinstance(d, dict) and d.get("sig"):
                body["sig"] = str(d["sig"])
        if signing_key:
            try:
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
                k = Ed25519PrivateKey.from_private_bytes(signing_key)
                body["sig"] = base64.b64encode(k.sign(canon(body))).decode("ascii")
            except Exception:
                pass
        tmp = state_path().with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, state_path())
        except Exception as exc:
            return {"ok": False, "code": "WRITE_FAIL", "msg": str(exc)}
        return {"ok": True, "wrote": tier}


def accept_code(text: str) -> dict:
    """用户在保险柜里粘贴感谢码：验过才落共享状态。"""
    res = verify_code(text)
    if not res.get("ok"):
        return res
    out = write_state(res["tier"], res["fp"], "pwmvault", code=res["code"])
    if not out.get("ok"):
        return {"ok": False, "code": out.get("code"), "tier": res["tier"]}
    return {"ok": True, "tier": res["tier"], "wrote": out.get("wrote", ""),
            "kept": out.get("kept", ""), "reason": out.get("reason", "")}


def clear_state() -> dict:
    """撤掉本机共享状态（只在用户主动清除时调用）。"""
    try:
        p = state_path()
        if p.exists():
            p.unlink()
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "msg": str(exc)}


# ---------------------------------------------------------------- 高对比
def is_high_contrast() -> bool:
    """跟随 Windows「高对比度」主题：开了就只靠黑白+描边，不靠颜色。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Control Panel\Accessibility\HighContrast") as k:
            flags = int(winreg.QueryValueEx(k, "Flags")[0] or 0)
        return bool(flags & 0x1)
    except Exception:
        return False
