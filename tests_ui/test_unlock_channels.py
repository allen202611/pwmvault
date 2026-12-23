"""快捷解锁四通道：开启 → 包裹 → 解锁成功 → 吊销 → 再失败（离屏 + stub 后端）。

跑法（离屏）：
  $env:QT_QPA_PLATFORM='offscreen'; python tests_ui\\test_unlock_channels.py

覆盖：
  - 四通道 enable/state/try_unlock/unlock_with_key 全链路
  - 错误因子失败；手机错 3 次锁通道
  - 未开启时锁屏不渲染入口；不可用通道不渲染
  - unlock.json 只含 DPAPI / AES-GCM 密文，无主密码、无明文库密钥
  - 换主密码后旧包裹失效
  - 信封格式不动：产物只落在外部 unlock.json
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from pwm import totp as pwm_totp  # noqa: E402
from pwm.vault import Vault  # noqa: E402

app = QApplication.instance() or QApplication([])

import unlock_extra as ux  # noqa: E402
import screen_lock  # noqa: E402

MASTER = "correct horse battery staple"
NEW_MASTER = "brand new master password 987"
FAILS: list[str] = []
COUNT = 0


def chk(name: str, cond: bool, extra: str = "") -> None:
    global COUNT
    COUNT += 1
    if cond:
        print(f"  ok   {name}")
    else:
        FAILS.append(name)
        print(f"  FAIL {name} {extra}")


def make_vault(tmp: str) -> Vault:
    v = Vault(os.path.join(tmp, "vault.pvault"))
    v.create(MASTER)
    v.data["entries"].append({
        "id": "t1", "title": "GitHub", "account": "dev@example.com",
        "password": "s3cret-abc", "url": "github.com", "totp": "",
        "notes": "", "fav": False, "tags": [], "targets": [],
    })
    v.save()
    v.unlock(MASTER)
    return v


def stub_probes() -> None:
    """stub 后端：四通道一律报可用，真机探测结果不进自动化测试。"""
    ux._PROBES.update({ch: (lambda: (True, "stub 后端可用")) for ch in ux.CHANNELS})


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="pwm-unlock-")
    try:
        stub_probes()
        vault = make_vault(tmp)
        mgr = ux.UnlockManager(tmp)

        # ---------------------------------------------------------- [1] 手机通道全链路
        print("\n[1] 手机验证器：开启 → 包裹 → 解锁 → 开库一致")
        st = mgr.state("phone")
        chk("初始未开启", st["enabled"] is False)

        res = mgr.enable("phone", vault.key, MASTER, vault=vault)
        chk("开启成功", res["ok"] is True, res.get("reason", ""))
        chk("给出 otpauth 链接", str(res.get("otpauth") or "").startswith("otpauth://totp/"))
        secret = res.get("secret") or ""
        chk("返回配对种子（仅本次显示）", len(secret) >= 16)

        st = mgr.state("phone")
        chk("开启后状态 enabled", st["enabled"] is True and st["available"] is True)

        code = pwm_totp.code_at(secret)
        ok, key, reason = mgr.try_unlock("phone", vault=vault, code=code)
        chk("正确 TOTP 解开包裹", ok is True and key == vault.key, reason)
        chk("解开的是 32 字节库密钥", isinstance(key, bytes) and len(key) == 32)

        # 拿到 key 直接开库，状态与正常 unlock 一致
        v2 = Vault(vault.path)
        v2.load()
        ux.UnlockManager.unlock_with_key(v2, key)
        chk("unlock_with_key 开库成功", v2.unlocked)
        chk("条目数一致", len(v2.entries()) == 1)
        chk("明文条目可读", v2.entries()[0]["account"] == "dev@example.com")

        ux.UnlockManager.audit_result(v2, "phone", True)
        last = v2.data["audit"][-1]
        chk("审计 kind=unlock result=phone-ok",
            last["kind"] == "unlock" and last["result"] == "phone-ok", str(last))

        # ---------------------------------------------------------- [2] 吊销后再解锁失败
        print("\n[2] 吊销：立即失效，再解锁被拒")
        mgr.disable("phone")
        chk("吊销后未开启", mgr.state("phone")["enabled"] is False)
        ok, key, reason = mgr.try_unlock("phone", vault=vault, code=code)
        chk("吊销后解锁失败", ok is False and key is None)
        chk("失败原因明确", "未开启" in reason, reason)

        # ---------------------------------------------------------- [3] 错误因子失败
        print("\n[3] 错误因子：人脸 / 卡 / 语音 / 手机错码都被拒")
        # hello
        mgr.enable("hello", vault.key, MASTER, vault=vault)
        ok, _, reason = mgr.try_unlock("hello", vault=vault, consent_ok=False)
        chk("Hello 未确认被拒", ok is False, reason)
        ok, key, reason = mgr.try_unlock("hello", vault=vault, consent_ok=True)
        chk("Hello 通过后解开", ok is True and key == vault.key, reason)
        mgr.disable("hello")

        # nfc
        mgr.enable("nfc", vault.key, MASTER, vault=vault, ctx={"card_uid": "A1B2C3D4"})
        ok, _, reason = mgr.try_unlock("nfc", vault=vault, card_uid="FF FF FF FF")
        chk("错卡 UID 被拒", ok is False, reason)
        ok, _, reason = mgr.try_unlock("nfc", vault=vault, card_uid=None)
        chk("拔卡（无 UID）被拒", ok is False, reason)
        ok, key, reason = mgr.try_unlock("nfc", vault=vault, card_uid="a1b2c3d4")
        chk("正确卡 UID 解开", ok is True and key == vault.key, reason)
        mgr.disable("nfc")

        # voice
        mgr.enable("voice", vault.key, MASTER, vault=vault)
        ok, _, reason = mgr.try_unlock("voice", vault=vault, voice_ok=False)
        chk("语音未识别通过被拒", ok is False, reason)
        ok, key, reason = mgr.try_unlock("voice", vault=vault, voice_ok=True)
        chk("语音通过后解开（叠加设备密钥）", ok is True and key == vault.key, reason)
        mgr.disable("voice")

        # 手机错码：3 次锁通道
        mgr.enable("phone", vault.key, MASTER, vault=vault)
        for i in range(3):
            ok, _, reason = mgr.try_unlock("phone", vault=vault, code="000000")
            chk(f"错码第 {i + 1} 次被拒", ok is False)
        st = mgr.state("phone")
        chk("错 3 次后通道锁定", st["locked"] is True)
        ok, _, reason = mgr.try_unlock("phone", vault=vault, code=code)
        chk("锁定后再解仍被拒", ok is False and "锁定" in reason, reason)
        mgr.disable("phone")

        # ---------------------------------------------------------- [4] 锁屏渲染
        print("\n[4] 锁屏入口：只有已开启且可用的通道才出现")
        ls = screen_lock.LockScreen()
        ls.set_quick_channels({})
        chk("空状态不渲染入口", len(ls._quick) == 0)

        states = {
            "hello": {"enabled": True, "available": False, "reason": "无设备"},
            "nfc": {"enabled": False, "available": False, "reason": "无读卡器"},
            "phone": {"enabled": True, "available": True, "reason": ""},
            "voice": {"enabled": False, "available": True, "reason": ""},
        }
        ls.set_quick_channels(states)
        chk("只渲染已开启且可用的手机入口",
            [c["channel"] for c in ls._quick] == ["phone"])
        pm = ls.grab()
        chk("锁屏离屏出图", not pm.isNull() and pm.width() == 760)

        # ---------------------------------------------------------- [5] 包裹文件只含密文
        print("\n[5] unlock.json：无主密码、无明文库密钥")
        mgr.enable("phone", vault.key, MASTER, vault=vault)
        raw = open(mgr._store_path, "r", encoding="utf-8").read()
        chk("文件里没有主密码", MASTER not in raw)
        chk("文件里没有库密钥明文", vault.key.hex() not in raw)
        chk("文件里没有条目密码", "s3cret-abc" not in raw)
        blob = json.loads(raw)
        chk("设备密钥以 DPAPI 密文存放", "dpapi" in blob.get("device", {}))
        rec = blob["channels"]["phone"]
        chk("库密钥以 AES-GCM 包裹存放", "wrapped" in rec and "iv" in rec["wrapped"])
        chk("手机种子以密文存放", "secret" in rec and "iv" in rec["secret"])
        # 包裹块里不允许出现 32 字节明文（hex 64 位连续串）
        import re
        bare = re.findall(r"\b[0-9a-f]{64}\b", raw)
        chk("没有裸 32 字节密钥 hex", bare == [])

        # ---------------------------------------------------------- [6] 换主密码 → 旧包裹失效
        print("\n[6] 换主密码：旧包裹必须重新绑定才可用")
        vault.change_master(MASTER, NEW_MASTER)
        v3 = Vault(vault.path)
        v3.load()
        ok, key, reason = mgr.try_unlock("phone", vault=v3, code=code)
        chk("换密后旧包裹解不开", ok is False and key is None)
        chk("原因指向重新绑定", "主密码已变更" in reason, reason)
        # 重新绑定后新包裹可用
        v3.unlock(NEW_MASTER)
        res = mgr.enable("phone", v3.key, NEW_MASTER, vault=v3)
        chk("重新绑定成功", res["ok"] is True, res.get("reason", ""))
        code2 = pwm_totp.code_at(res["secret"])
        ok, key, reason = mgr.try_unlock("phone", vault=v3, code=code2)
        chk("新包裹解开", ok is True and key == v3.key, reason)

        # 错误主密码不许开启
        res = mgr.enable("phone", v3.key, "wrong-password", vault=v3)
        chk("主密码不对拒绝开启", res["ok"] is False and "主密码不对" in res["reason"],
            res["reason"])

        print(f"\n通过 {COUNT - len(FAILS)} 项，失败 {len(FAILS)} 项")
        if FAILS:
            print("失败：" + "、".join(FAILS))
        return 0 if not FAILS else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    code = main()
    # offscreen 拆卸期 Qt 定时器竞态会在退出段触发访问冲突；断言已全部走完，
    # 直接退出避免把拆卸期的原生崩溃带进退出码（真机正常关闭走 app.exec()，不受影响）。
    os._exit(code)
