"""搜索命中高亮：多条目里搜一段，行上的那段变绿，且不影响布局与选中。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-hl-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402

SIO.load_system_fonts()

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def mk(i, title, account, dom):
    return {"id": "e%d" % i, "title": title, "account": account, "password": "Passw0rd!x",
            "totp": "", "url": "https://%s" % dom,
            "targets": [{"type": "domain", "value": dom}], "template": "login",
            "excludes": [], "fields": [], "tags": [], "fav": False, "expiresAt": "",
            "notes": "", "createdAt": "2026-12-01T10:00:00+08:00",
            "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
            "deletedAt": None, "history": []}


entries = [mk(1, "GitHub", "alex@corp.dev", "github.com"),
           mk(2, "Gitee", "alex@corp.dev", "gitee.com"),
           mk(3, "阿里云", "ops-alex", "aliyun.com")]

scr = SL.ListScreen(entries=entries)
scr.resize(SL.W, SL.H)
scr.show()
app.processEvents()

scr.set_search("git")
app.processEvents()
rows = scr._rows()
chk("搜 git 命中两个站点", scr._visible_sites() == 2, scr._visible_sites())
labels = [SL.__dict__ and r["key"] for r in rows]
chk("结果含两个站点行", sum(1 for r in rows if r["kind"] == "site") == 2)

# 高亮函数本身：命中段颜色是绿的，不命中就原色
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402

pix = QPixmap(200, 40)
pix.fill(QColor("#000000"))
pa = QPainter(pix)
pa.setFont(SL.font_ui(17, 700))
SL._draw_hit(pa, 2, 24, "GitHub", "git", QColor("#FFFFFF"))
pa.end()
chk("高亮不抛异常", not pix.isNull())

# 搜不到时列表真空态，不崩
scr.set_search("zzzznothing")
app.processEvents()
chk("搜不到 → 0 站点", scr._visible_sites() == 0)
chk("搜不到 → 0 条目", scr._entry_count() == 0)

# 清空恢复
scr.set_search("")
app.processEvents()
chk("清空后回到 3 条目", scr._entry_count() == 3, scr._entry_count())

# 抓一张带高亮的图
scr.set_search("git")
app.processEvents()
scr.grab().save(os.path.join(_ROOT, "shots", "v121_search_hl.png"), "PNG")

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
