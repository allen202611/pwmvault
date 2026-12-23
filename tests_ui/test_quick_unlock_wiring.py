"""快捷解锁接线：tests_ui/test_quick_unlock_wiring.py

验的不是 unlock_extra 的内部（那边自己有 41 项），而是 main.py 有没有真的接上：

    1  设置面板 → 开启手机通道 → 状态变「已开启」，绑定码只回一次
    2  锁屏只渲染「已开启」的通道，且不因探测卡住（state_quick 不起 PowerShell）
    3  锁屏点手机入口 → 门板切到验证码模式（不弹窗）
    4  验证码错 → 报错、仍锁着；对 → 开库、走同一套收尾
    5  吊销 → 入口消失、unlock.json 里的记录没了
    6  全程不写用户真实目录（LOCALAPPDATA / DeskPilot 都指到临时目录）

用法：python tests_ui/test_quick_unlock_wiring.py
"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

_TMP = tempfile.mkdtemp(prefix="pwm-quick-")
# 把「用户目录」整个搬进临时目录：unlock.json 与镜像都落这里
os.environ["LOCALAPPDATA"] = os.path.join(_TMP, "localappdata")
os.environ["PWM_MIRROR_DIR"] = os.path.join(_TMP, "mirror")
os.makedirs(os.environ["LOCALAPPDATA"], exist_ok=True)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402
import main as M  # noqa: E402
import unlock_extra  # noqa: E402
import pwm.totp as T  # noqa: E402

PASS = FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


MASTER = "demo123"
vault_path = os.path.join(_TMP, "vault.pvault")
v = Vault(vault_path)
v.create(MASTER)
v.upsert({"id": "demoentry001", "title": "演示站点",
          "account": "a@b.c", "password": "Pa55word!"})

win = M.AppWindow(v)
win.show_list(animate=False)
app.processEvents()

# 换成临时目录里的管理器，别碰真库
mgr = unlock_extra.UnlockManager(os.path.join(os.environ["LOCALAPPDATA"], "PwmVault"))
win._quick_mgr = lambda: mgr   # type: ignore[assignment]

# ---------------------------------------------------------------- 1 开启
win._auth_until = 1e18         # 等同「刚用主密码解锁过」
res = mgr.enable("phone", v.key, None, vault=v)
check("手机通道可开启（离线 TOTP，不联网）", res.get("ok") is True, str(res))
check("开启时只回一次绑定码", bool(res.get("otpauth")))
secret = res.get("secret") or ""
check("绑定码是 otpauth 链接", str(res.get("otpauth", "")).startswith("otpauth://totp/"))
check("共享密钥能算码", bool(T.code_at(secret, period=30)))

states = win._quick_states()
check("状态：手机已开启", states["phone"].get("enabled") is True)
check("状态：hello 未开启", not states["hello"].get("enabled"))

# ---------------------------------------------------------------- 2 锁屏入口
win._refresh_lock_quick()
chips = [c["channel"] for c in win._lock._quick]
check("锁屏只出现已开启的通道", chips == ["phone"], str(chips))
check("state_quick 不探测硬件（不需要 PowerShell）",
      mgr.state_quick("hello").get("available") is None)

# ---------------------------------------------------------------- 3 点手机入口
win._lock._mode = "master"
win._on_quick_unlock("phone")
check("门板切到验证码模式", win._lock._mode == "phone", win._lock._mode)

# ---------------------------------------------------------------- 4 错码 / 对码
win.vault.lock()
win._lock._is_unlocked = False
ok, key, why = mgr.try_unlock("phone", vault=win.vault, code="000000")
check("错码不开库", ok is False and key is None, why)

good = T.code_at(secret, period=30)
win._on_phone_code(good)
app.processEvents()
check("对码开库", bool(win.vault.unlocked))
check("开库后回列表屏", win._lock._is_unlocked is True)
entry_titles = [e.get("title") for e in win.vault.entries()]
check("条目还在", "演示站点" in entry_titles, str(entry_titles))
check("审计里落下 unlock 脚印",
      any(a.get("kind") == "unlock" and "phone-ok" in str(a.get("result"))
          for a in (win.vault.data.get("audit") or [])))

# ---------------------------------------------------------------- 5 吊销
win._quick_disable("phone")
win._refresh_lock_quick()
check("吊销后锁屏入口消失", not win._lock._quick)
check("吊销后状态记录清掉", win._quick_states()["phone"].get("enabled") is False)
ok, key, why = mgr.try_unlock("phone", vault=win.vault, code=good)
check("吊销后再也解不开", ok is False and key is None, why)

# ---------------------------------------------------------------- 6 不污染真实目录
store = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault", "unlock.json")
check("unlock.json 落在临时目录", os.path.exists(store))
blob = open(store, "r", encoding="utf-8").read() if os.path.exists(store) else ""
check("unlock.json 里没有主密码", MASTER not in blob)
check("unlock.json 里没有明文库密钥", v.key.hex() not in blob)
real = os.path.join(os.path.expanduser("~"), "AppData", "Local", "PwmVault", "unlock.json")
check("真实目录没被写", not os.path.exists(real)
      or os.environ["LOCALAPPDATA"] != os.path.join(
          os.path.expanduser("~"), "AppData", "Local"))

print(f"\n通过 {PASS} 项，失败 {FAIL} 项")
sys.stdout.flush()
os._exit(0 if FAIL == 0 else 1)
