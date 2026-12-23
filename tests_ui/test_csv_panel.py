"""CSV 导入走界面那条真路径：选完文件 → stage_csv → 完成态读数 → 列表刷新信号。

用法（tests_ui 下，要 offscreen）：$env:QT_QPA_PLATFORM='offscreen'; python test_csv_panel.py
"""
from __future__ import annotations

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import screen_io as IO  # noqa: E402
from pwm.vault import Vault  # noqa: E402

app = QApplication([])
TMP = tempfile.mkdtemp(prefix="pwm-csvpanel-")
OK = []


def check(name, cond, extra=""):
    print(("  [ ok] " if cond else "  [FAIL] ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(f"失败：{name}")


CSV = ("name,url,username,password,note\n"
       "知乎,https://www.zhihu.com/,me@x.com,Zh7&hhhh,\n"
       "知乎,https://www.zhihu.com/,me@x.com,Zh7&hhhh,\n"     # 同文件内重复
       "微博,https://weibo.com,me@x.com,Wb8*hhhh,\n")

v = Vault(os.path.join(TMP, "v.pvault"))
v.create("master-pw")
v.upsert({"id": "keep", "title": "知乎", "template": "login",
          "url": "https://zhihu.com/signin", "account": "me@x.com",
          "password": "OLD-SHOULD-SURVIVE", "totp": "", "notes": "", "history": [],
          "createdAt": "2026-01-01T00:00:00+08:00", "updatedAt": "2026-01-01T00:00:00+08:00"})

src = os.path.join(TMP, "chrome.csv")
with open(src, "w", encoding="utf-8", newline="") as fh:
    fh.write(CSV)

pan = IO.IOPanel(v)
pan.show()
app.processEvents()
seen = []
pan.imported.connect(lambda stats: seen.append(stats))

print("\n[1 选完 CSV 直接进完成态，不问主密码]")
res = pan.stage_csv(src)
check("返回 ok", res.get("ok") is True, res)
check("状态是 done", pan._state == "done", pan._state)
check("没弹主密码输入框", not pan._pwd.isVisible())

print("\n[2 读数对：新增 1（微博），跳过 2（知乎两条）]")
check("added = 1", res["added"] == 1, res)
check("skipped = 2", res["skipped"] == 2, res)
check("统计带了 kind=csv（完成态文案据此变）", pan._stats.get("kind") == "csv")

print("\n[3 老密码没被 CSV 覆盖]")
check("知乎还是旧密码", (v.get("keep") or {}).get("password") == "OLD-SHOULD-SURVIVE",
      (v.get("keep") or {}).get("password"))
check("库里 2 条", len(v.entries()) == 2, len(v.entries()))

print("\n[4 界面刷新信号发了，且带统计]")
check("imported 发过 1 次", len(seen) == 1, seen)
check("信号里 added=1", seen[0]["added"] == 1, seen[0])

print("\n[5 完成态能画出来（不炸、不豆腐块）]")
pix = pan.grab()
check("画布尺寸对", (pix.width(), pix.height()) == (IO.W, IO.H), (pix.width(), pix.height()))
out = os.path.join(TMP, "csv_done.png")
check("能存成 PNG", pix.save(out, "PNG"), out)
print("       截图：", out)

print("\n[6 选错文件给一句人话，不回退到主密码态]")
bad = os.path.join(TMP, "x.csv")
with open(bad, "w", encoding="utf-8", newline="") as fh:
    fh.write("a,b\n1,2\n")
res2 = pan.stage_csv(bad)
check("返回 ok=False", res2.get("ok") is False, res2)
check("提示是人话", "CSV" in pan._msg, pan._msg)
check("还停在 done 态（没把用户丢进空的主密码框）", pan._state == "done", pan._state)

print("\n全部通过")

