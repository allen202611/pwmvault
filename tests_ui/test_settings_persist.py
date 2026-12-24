"""设置持久化 + 生成密码长度：tests_ui/test_settings_persist.py"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm.vault import Vault  # noqa: E402
import screen_settings as SS  # noqa: E402

src = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
tmpdir = os.path.join(os.environ.get("TEMP", r"D:\Cache\Temp"), "pwm-setpersist")
shutil.rmtree(tmpdir, ignore_errors=True)
os.makedirs(tmpdir, exist_ok=True)
dst = os.path.join(tmpdir, "vault.pvault")
shutil.copy2(src, dst)

v = Vault(dst)
v.load()
v.unlock("demo123")

import main as app_main  # noqa: E402

# 1) 面板默认：没存过就是 20 位
pan = SS.SettingsPanel()
pan.load(v.data.get("settings") or {}, autostart=False)
assert pan._values["genLength"] == 20, pan._values
assert pan._label("genLength") == "20 位", pan._label("genLength")
print("1 默认 20 位 OK")

# 2) 面板改到 24，result 带出去
pan._shift("genLength", +1)
assert pan._values["genLength"] == 24, pan._values
print("2 步进 20→24 OK")

# 3) 保存进库：genLength 与 hotkey 都要落盘（hotkey 曾经丢了）
win = app_main.AppWindow(v)
win.show()
win.show_list(animate=False)
app.processEvents()
vals = dict(pan.result())
vals["hotkey"] = True
vals["autostart"] = False
win._save_settings(vals)
app.processEvents()
assert int(v.data["settings"]["genLength"]) == 24, v.data["settings"]
assert v.data["settings"]["hotkey"] is True, v.data["settings"]
print("3 保存：genLength=24 hotkey=True OK")

# 4) 重开库还在
v2 = Vault(dst)
v2.load()
v2.unlock("demo123")
assert int(v2.data["settings"]["genLength"]) == 24
assert v2.data["settings"]["hotkey"] is True
print("4 重开库还在 OK")

# 5) 点「生成」按库里的长度给
win2 = app_main.AppWindow(v2)
win2.show()
win2.show_list(animate=False)
app.processEvents()
win2.open_new_entry()
app.processEvents()
assert win2._edit._gen_len == 24, win2._edit._gen_len
win2._edit._gen_password()
pwd = win2._edit._edits["password"].text()
assert len(pwd) == 24, (len(pwd), pwd)
assert any(c.islower() for c in pwd) and any(c.isupper() for c in pwd) and any(c.isdigit() for c in pwd)
print("5 生成 24 位：", pwd[:4] + "…", OK := "OK")

# 6) 存个不合法的长度也不会炸（回落 20）
win2._edit.set_gen_len(7)
win2._edit._gen_password()
assert len(win2._edit._edits["password"].text()) == 20
print("6 非法长度回落 20 OK")

print("\n全部通过")
