# -*- coding: utf-8 -*-
"""BackerLink 跨端契约：tests_ui/test_backer_link.py

对照巧手给的契约逐条验：
    1  公钥一致：本机开发私钥推出来的公钥，必须等于 PUBLIC_KEY_B64
    2  感谢码验签：合法码通过；改 tier / 改 sig / 乱码 / 空串一律不通过
    3  共享状态：先读后写、档位取高、fp 不同不合并、坏文件/坏签名回默认态不抛异常
    4  隐私：state.json 里只有 tier/joinedAt/fp/source/sig(+code)，没有姓名邮箱订单金额
    5  六档与视觉：六档齐全文字可读；高对比模式降为纯黑/纯白
    6  文件锁：state.lock 存在且写完就释放（再写一次能拿到）

用法：python tests_ui/test_backer_link.py
"""
import base64
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(_ROOT, "app"))

TMP = tempfile.mkdtemp(prefix="backerlink-")
os.environ["LOCALAPPDATA"] = TMP        # 状态文件落到临时目录，别碰用户真状态

import backer_link as bl  # noqa: E402

OK, FAIL = [], []
KEY_FILE = Path(r"C:\Apps\Mindreach\keys.local\license_ed25519.key")


def ck(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f"  {extra}" if extra else ""))


def sign(body: dict, key: bytes) -> str:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    k = Ed25519PrivateKey.from_private_bytes(key)
    return base64.b64encode(k.sign(bl.canon(body))).decode("ascii")


key = KEY_FILE.read_bytes() if KEY_FILE.exists() else None

# ---- 1 公钥一致 ----
if key:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    pub = (Ed25519PrivateKey.from_private_bytes(key).public_key()
           .public_bytes(encoding=serialization.Encoding.Raw,
                         format=serialization.PublicFormat.Raw))
    ck("开发私钥 → 公钥 = PUBLIC_KEY_B64",
       base64.b64encode(pub).decode("ascii") == bl.PUBLIC_KEY_B64)
else:
    print("  skip 没找到开发私钥，跳过公钥一致性校验")

# ---- 2 感谢码验签 ----
if key:
    body = {"kind": "backer", "tier": "builder", "fp": "fp-abc123",
            "issuedAt": "2026-12-23", "v": 1}
    good = dict(body)
    good["sig"] = sign(body, key)
    code = json.dumps(good, ensure_ascii=False)
    r = bl.verify_code(code)
    ck("合法码通过", r.get("ok") and r.get("tier") == "builder", str(r.get("code")))
    ck("码里指纹带出来", r.get("fp") == "fp-abc123")

    tampered = dict(good)
    tampered["tier"] = "lifetime"
    ck("改档位 → 验签失败", not bl.verify_code(json.dumps(tampered))["ok"])

    badsig = dict(good)
    badsig["sig"] = base64.b64encode(b"\x00" * 64).decode("ascii")
    ck("改签名 → 验签失败", not bl.verify_code(json.dumps(badsig))["ok"])

    b64code = base64.b64encode(code.encode("utf-8")).decode("ascii")
    ck("整串 base64 的码也认", bl.verify_code(b64code).get("ok") is True)

    ck("空串 = EMPTY", bl.verify_code("")["code"] == "EMPTY")
    ck("乱码 = NOT_A_CODE", bl.verify_code("这不是码")["code"] == "NOT_A_CODE")
    ck("缺 sig = NO_SIG", bl.verify_code('{"tier":"builder"}')["code"] == "NO_SIG")

# ---- 3 共享状态 ----
if key:
    bl.clear_state()
    ck("初始无状态", bl.read_state()["on"] is False)
    out = bl.accept_code(code)
    ck("贴码后落状态", out.get("ok") and out.get("wrote") == "builder", str(out))
    st = bl.read_state()
    ck("读回来是亮的", st.get("on") and st.get("tier") == "builder")
    ck("指纹保留", st.get("fp") == "fp-abc123")

    # 低档不覆盖高档
    low_body = {"kind": "backer", "tier": "supporter", "fp": "fp-abc123",
                "issuedAt": "2026-12-23", "v": 1}
    low = dict(low_body)
    low["sig"] = sign(low_body, key)
    out2 = bl.accept_code(json.dumps(low, ensure_ascii=False))
    ck("低档不覆盖高档", out2.get("kept") == "builder", str(out2))
    ck("状态仍是高档", bl.read_state()["tier"] == "builder")

    # 同档不同指纹：不合并
    other_body = {"kind": "backer", "tier": "builder", "fp": "fp-other999",
                  "issuedAt": "2026-12-23", "v": 1}
    other = dict(other_body)
    other["sig"] = sign(other_body, key)
    out3 = bl.accept_code(json.dumps(other, ensure_ascii=False))
    ck("同档不同 fp → 不合并", out3.get("reason") == "OTHER_BACKER", str(out3))
    ck("状态没被换人", bl.read_state()["fp"] == "fp-abc123")

    # 高档覆盖低档
    hi_body = {"kind": "backer", "tier": "guide", "fp": "fp-abc123",
               "issuedAt": "2026-12-23", "v": 1}
    hi = dict(hi_body)
    hi["sig"] = sign(hi_body, key)
    out4 = bl.accept_code(json.dumps(hi, ensure_ascii=False))
    ck("高档顶上去", out4.get("wrote") == "guide", str(out4))
    ck("读回 guide", bl.read_state()["tier"] == "guide")

# 坏文件：不抛异常、回默认态
p = bl.state_path()
p.write_text("{这不是 json", encoding="utf-8")
ck("坏 JSON 回默认态", bl.read_state()["on"] is False)
p.write_text(json.dumps({"tier": "lifetime", "sig": "AAAA"}), encoding="utf-8")
ck("签名不符回默认态", bl.read_state()["on"] is False)
p.write_text(json.dumps({"tier": "lifetime"}), encoding="utf-8")
ck("没有 sig/code 回默认态", bl.read_state()["on"] is False)
p.write_text(json.dumps({"tier": "不存在的档", "code": "x"}), encoding="utf-8")
ck("未知档位不亮", bl.read_state()["on"] is False)

# ---- 4 隐私 ----
if key:
    bl.clear_state()
    bl.accept_code(code)
    raw = p.read_text(encoding="utf-8")
    data = json.loads(raw)
    allowed = {"v", "tier", "joinedAt", "fp", "source", "sig", "code"}
    ck("state 只含契约字段", set(data) <= allowed, str(sorted(data)))
    ck("state 里带 sig（契约要求的字段，抄自码；真伪仍按 code 验）",
       bool(data.get("sig")) and data["sig"] == json.loads(code)["sig"], str(bool(data.get("sig"))))
    # 巧手那一侧写 state 时是自己私钥签 body：这时没有 code，只能按 sig 验
    sib = {"v": 1, "tier": "guide", "joinedAt": "2026-12-23",
           "fp": "fp-abc123", "source": "mindreach"}
    sib["sig"] = sign({k: v for k, v in sib.items()}, key)
    p.write_text(json.dumps(sib, ensure_ascii=False), encoding="utf-8")
    ck("巧手签过的 state（无 code）也读得出", bl.read_state().get("tier") == "guide",
       str(bl.read_state()))
    dirty = [w for w in ("name", "email", "order", "amount", "金额", "邮箱", "订单")
             if w in raw.lower() or w in raw]
    ck("state 没有姓名/邮箱/订单/金额", not dirty, str(dirty))

# ---- 5 六档与视觉 ----
ck("六档齐全", len(bl.TIERS) == 6 and set(bl.ORDER) == set(bl.TIERS))
ck("六档都有中文称号和形状",
   all(bl.chip_text(t).strip() for t in bl.ORDER))
ck("高对比（深底）= 纯白", bl.tier_color("builder", high_contrast=True) == "#FFFFFF")
ck("高对比（浅底）= 纯黑",
   bl.tier_color("builder", high_contrast=True, dark=False) == "#000000")
ck("普通模式六个颜色互不相同",
   len({bl.tier_color(t) for t in bl.ORDER}) == 6)

# ---- 6 文件锁 ----
# 锁文件是「写入时按需建出来的」，不是仓库里带的；所以这里先自己拿一次锁，
# 不能指望前面的用例已经把 state.lock 留在盘上（跑者上是全新临时目录）。
with bl._lock() as got:
    ck("能拿到 state.lock", got is True)
ck("state.lock 已建出", (bl.link_dir() / bl.LOCK_NAME).exists())
with bl._lock() as got2:
    ck("锁用完就释放，还能再拿", got2 is True)
if key:
    out5 = bl.write_state("supporter", "fp-abc123", "pwmvault", code=code)
    ck("锁已释放，还能再写", out5.get("ok") is True, str(out5))

print(f"\n通过 {len(OK)} 项，失败 {len(FAIL)} 项")
if FAIL:
    for f in FAIL:
        print("  FAIL:", f)
sys.exit(1 if FAIL else 0)
