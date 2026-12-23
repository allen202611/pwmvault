"""显形 + 外部变更检测的离屏测试。

用法：python tests_ui/test_reveal_sync.py
"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402
import screen_list as SL  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = tempfile.mkdtemp(prefix="pwm-reveal-")
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")

import main as app_main  # noqa: E402

win = app_main.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()

lst = win._list

# 1) 点详情卡的密码读数 → 发出 reveal
got = []
lst.reveal_entry.connect(lambda i: got.append(i))
lst._sel_key = ("item", 0, 0)
app.processEvents()
hit = lst._hit(SL.REVEAL_HIT.center())
assert hit == ("reveal",), hit
lst._activate(hit)
app.processEvents()
assert got, "没发出 reveal_entry"
print("1 点密码读数：发出 reveal，entry =", got[0][:6], "OK")

# 2) 屏上已经出现明文（第 1 步 emit 的那一次，窗口已经接住并显形）
pwd = v.get(got[0])["password"]
app.processEvents()
assert lst._revealed_now() is True
assert lst._reveal_text == pwd
assert QApplication.clipboard().text() != pwd, "显形不该动剪贴板"
print("2 显形：屏上明文 =", "*" * len(pwd), f"({len(pwd)} 位)、剪贴板未动 OK")

# 2b) 再点同一条 = 立刻收起（不是把倒计时又刷一遍）
win._reveal_entry(got[0])
app.processEvents()
assert lst._revealed_now() is False, "再点一下应该当停"
print("2b 再点一下：明文立刻收起 OK")
win._reveal_entry(got[0])          # 复原，后面接着测换选中/超时
app.processEvents()
assert lst._revealed_now() is True

# 3) 换选中就收回去
lst._sel_key = ("item", 0, 1)
lst._reconcile_selection()
assert lst._revealed_now() is False, "换条目还留着明文"
print("3 换选中：明文自动收回 OK")

# 4) 到时自动收（把截止时间推前）
lst.show_revealed("x", "abc", seconds=1)
lst._reveal_until = time.time() - 1
lst._tick_reveal()
assert lst._revealed_now() is False, "超时没收"
print("4 超时：明文自动收回 OK")

# 5) 外部变更：另一个实例改了库 → 检测到并重新载入
n_before = len(v.entries())
time.sleep(1.1)
v2 = Vault(dst)
v2.load()
v2.unlock("demo123")
v2.upsert({"id": "sync1", "title": "外部新增", "url": "sync.test", "account": "a",
           "password": "pw12345678", "notes": "", "totp": "",
           "createdAt": "2026-12-21", "updatedAt": "2026-12-21"})
v2.save()
assert v.external_change() is True, "没检出外部变更"
win._check_external()
app.processEvents()
assert len(v.entries()) == n_before + 1, (len(v.entries()), n_before)
assert any(e["title"] == "外部新增" for e in v.entries())
print("5 外部变更：检出 + 重新载入，条目", n_before, "→", len(v.entries()), "OK")

# 6) 被别的主密码覆盖 → 认不出，另存冲突副本，内存不动
time.sleep(1.1)
v3 = Vault(dst)
v3.load()
v3.unlock("demo123")
v3.change_master("demo123", "AnotherPass123")
assert v.external_change() is True
before = len(v.entries())
win._check_external()
app.processEvents()
assert len(v.entries()) == before, "认不出时不该动内存"
copies = [f for f in os.listdir(os.path.dirname(dst)) if "冲突副本" in f]
assert copies, "没留冲突副本"
print("6 认不出：内存不动，冲突副本", copies[0], "OK")

print("\n全部通过")
