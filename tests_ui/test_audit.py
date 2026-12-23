"""安全检查：弱密码 / 多处重复 / 一年没改，算得对、点得动、口径和编辑面板一致。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-audit-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_audit as SA  # noqa: E402
import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402
from pwm.vault import Vault  # noqa: E402

SIO.load_system_fonts()
OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


NOW = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))
FRESH = (NOW - timedelta(days=20)).isoformat()
OLD = (NOW - timedelta(days=400)).isoformat()


def mk(i, title, pwd, updated=FRESH, deleted=None, expiresAt=""):
    return {"id": "e%d" % i, "title": title, "account": "u%d@corp.dev" % i,
            "password": pwd, "totp": "", "url": "https://%s.com" % title.lower(),
            "targets": [], "template": "login", "excludes": [], "fields": [], "tags": [],
            "fav": False, "expiresAt": expiresAt, "notes": "",
            "createdAt": updated, "updatedAt": updated, "lastUsedAt": None,
            "deletedAt": deleted, "history": []}


STRONG = "Wx@2026#fL7q"          # 强
WEAK = "abc123"                  # 弱，且和另一条重复
DUP = "abc123"

ents = [
    mk(1, "Weak1", WEAK),                       # 弱 + 重复
    mk(2, "Weak2", DUP),                        # 弱 + 重复
    mk(3, "Old", "Zz!OldPass#2020", OLD),       # 一年没改
    mk(4, "Fine", STRONG),                      # 没问题
    mk(5, "Gone", WEAK, deleted="2026-12-01"),  # 回收站里的不算
]
rows = SA.audit_entries(ents, now=NOW)
ids = {r["id"] for r in rows}
chk("弱密码算出来两条", sum(1 for r in rows if "弱密码" in r["reasons"]) == 2,
    [r["reasons"] for r in rows])
chk("重复算出来两条（同一密码用在 2 处）",
    sum(1 for r in rows if "多处重复" in r["reasons"]) == 2)
chk("一年没改算出来一条", [r["id"] for r in rows if "一年没改" in r["reasons"]] == ["e3"])
chk("强且新的一条不进名单", "e4" not in ids, ids)
chk("回收站里的不参与", "e5" not in ids, ids)
chk("重复条带同伴数", all(r["sameAs"] == 2 for r in rows if "多处重复" in r["reasons"]),
    [(r["id"], r["sameAs"]) for r in rows])
chk("弱的排前面", rows[0]["reasons"][0] == "弱密码", rows[0])

st = SA.summarize(rows, len(ents))
chk("读数对得上", (st["weak"], st["dup"], st["stale"]) == (2, 2, 1), st)
chk("总条数是全量（含没问题的）", st["total"] == 5, st["total"])

# ---------------------------------------------------------------- 到期也进这一遍
due_ents = [
    mk(11, "Overdue", "Wx@2026#aA11", expiresAt="2026-12-01"),               # 已过期
    mk(12, "Soon", "Wx@2026#bB12", expiresAt="2026-12-31"),                  # 10 天后
    mk(13, "Later", "Wx@2026#cC13", expiresAt="2027-06-01"),                 # 太远，不算
    mk(14, "NoDate", "Wx@2026#dD14", expiresAt=""),                          # 没填
    mk(15, "BadDate", "Wx@2026#eE15", expiresAt="明年"),                      # 乱填不炸
    mk(16, "GoneDue", "Wx@2026#fF16", expiresAt="2026-12-01", deleted="2026-12-05"),  # 回收站不算
]
drows = SA.audit_entries(due_ents, now=NOW)
did = {r["id"]: r for r in drows}
chk("过期的一条被点名", "已过期" in did.get("e11", {}).get("reasons", []),
    did.get("e11", {}).get("reasons"))
chk("30 天内的一条被点名", "快到期" in did.get("e12", {}).get("reasons", []),
    did.get("e12", {}).get("reasons"))
chk("还早的不进名单", "e13" not in did, list(did))
chk("没填到期的不进名单", "e14" not in did, list(did))
chk("乱填到期的不炸也不进名单", "e15" not in did, list(did))
chk("回收站里的到期不参与", "e16" not in did, list(did))
chk("过期排在快到期前面",
    [r["id"] for r in drows].index("e11") < [r["id"] for r in drows].index("e12"),
    [r["id"] for r in drows])
dst = SA.summarize(drows, len(due_ents))
chk("读数：到期合计 2（1 过期 + 1 临期）",
    (dst["due"], dst["expired"], dst["soon"]) == (2, 1, 1), dst)
chk("到期行带剩余天数", did.get("e12", {}).get("dueDays") == 10, did.get("e12", {}).get("dueDays"))
chk("过期行剩余天数是负的", did.get("e11", {}).get("dueDays", 0) < 0, did.get("e11", {}).get("dueDays"))

# 口径：和编辑面板同一套强度
import screen_edit as SE  # noqa: E402

chk("强度口径和编辑面板一致",
    SA._strength(WEAK) == SE.strength_of(WEAK) and SA._strength(STRONG) == SE.strength_of(STRONG),
    (SA._strength(WEAK), SE.strength_of(WEAK)))

# ---------------------------------------------------------------- 面板
path = os.path.join(os.environ["LOCALAPPDATA"], "v.pvault")
v = Vault(path)
v.create("TestVault2026")
v.unlock("TestVault2026")
for e in ents[:4]:
    v.upsert(e)
v.save()

pan = SA.SecurityPanel(v)
pan.show()
app.processEvents()
chk("面板读数来自真库", len(pan.rows()) == len(SA.audit_entries(v.entries())), len(pan.rows()))

picked = []
pan.pick.connect(lambda eid: picked.append(eid))
r0 = pan._row_rect(0)
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=r0.center())
app.processEvents()
chk("点一行发出 entry id", len(picked) == 1 and picked[0].startswith("e"), picked)

closed = []
pan.closed.connect(lambda: closed.append(1))
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=pan.CLOSE_BTN.center())
app.processEvents()
chk("关闭键能关", len(closed) == 1)
QTest.keyClick(pan, Qt.Key.Key_Escape)
app.processEvents()
chk("Esc 也能关", len(closed) == 2)

# 点遮罩关
QTest.mouseClick(pan, Qt.MouseButton.LeftButton, pos=QPoint(SA.W - 4, SA.H - 4))
app.processEvents()
chk("点面板外面能关", len(closed) == 3, len(closed))

empty_pan = SA.SecurityPanel(None)
chk("没库也不炸", empty_pan.rows() == [] and empty_pan.stats()["total"] == 0)

# ---------------------------------------------------------------- 列表选中
ls = SL.ListScreen(entries=v.entries())
ls.resize(SL.W, SL.H)
ls.show()
app.processEvents()
ok = ls.select_entry("e3")
app.processEvents()
chk("点名能选中并展开", ok and ls._selected()[1] is not None, ls._sel_key)
chk("选中的正是那一条", ls._entry_id(ls._sel_key) == "e3", ls._entry_id(ls._sel_key))
chk("点名不存在的条目返回 False", ls.select_entry("nope") is False)

# ---------------------------------------------------------------- 设置入口
import screen_settings as SS  # noqa: E402

st_pan = SS.SettingsPanel()
st_pan.show()
app.processEvents()
chk("设置面板里有安全检查入口", st_pan.AUDIT_BTN.height() >= 44,
    st_pan.AUDIT_BTN)
chk("设置面板还在屏内", SS.PANEL.height() <= SS.H and SS.PANEL.top() > 0, SS.PANEL)
st_pan.set_audit_count(3)
chk("读数能装进去", st_pan._audit_count == 3)

# 设置页改成可滚动后：先把这一行滚进视口，再按滚动偏移换算命中点
st_pan.ensure_visible(st_pan.AUDIT_BTN)
app.processEvents()
_pt = QPoint(st_pan.AUDIT_BTN.center().x(),
             SS.VIEW.top() + st_pan.AUDIT_BTN.center().y() - st_pan.scroll_offset())
hit = st_pan._hits(_pt)
chk("点得到安全检查入口", hit == "audit", hit)
fired = []
st_pan.audit.connect(lambda: fired.append(1))
QTest.mouseClick(st_pan, Qt.MouseButton.LeftButton, pos=_pt)
app.processEvents()
chk("点了会发 audit 信号", fired == [1], fired)

# 接线静态检查
_src = open(os.path.join(_ROOT, "app", "main.py"), encoding="utf-8").read()
chk("main 接了设置里的 audit 信号", ".audit.connect(self.open_audit)" in _src)
chk("锁屏前会收安全检查", '"_audit"' in _src)
chk("名单点一条会回列表选中", "self._list.select_entry(entry_id)" in _src)

print("\n%d 通过，%d 失败" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：" + "、".join(FAIL))
raise SystemExit(1 if FAIL else 0)
