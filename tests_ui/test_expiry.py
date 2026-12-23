"""到期日：口径、列表小牌、详情卡读数、编辑面板第 7 字段、解锁提醒。

关键几条：
    - 没填 / 乱填一律当"没到期"，不许抛异常（历史库里有脏数据也要能开）
    - 列表行只在 ≤30 天时挂小牌，免得满屏都是牌子
    - 编辑面板把 2027/1/1 这种手敲格式归一成 ISO 再落库
"""
from __future__ import annotations

import os
import sys
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

from PySide6.QtCore import QPoint, QRect                    # noqa: E402
from PySide6.QtWidgets import QApplication                 # noqa: E402

app = QApplication.instance() or QApplication([])

import expiry                                              # noqa: E402
from expiry import days_left, is_urgent, label, parse_day   # noqa: E402

ok = 0
bad = []


def check(cond, what):
    global ok
    if cond:
        ok += 1
    else:
        bad.append(what)
        print("FAIL", what)


TODAY = date(2026, 12, 21)

# ---------------------------------------------------------------- 口径
check(parse_day("2027-01-01") == date(2027, 1, 1), "普通日期解析")
check(parse_day("2027-01-01T10:30:00+08:00") == date(2027, 1, 1), "ISO 带时间解析")
check(parse_day("2027-01-01 10:30:00") == date(2027, 1, 1), "空格分隔也认")
check(parse_day("") is None, "空串当没填")
check(parse_day(None) is None, "None 当没填")
check(parse_day("明天") is None, "乱填不抛异常、当没填")
check(parse_day("2027-13-45") is None, "非法日期当没填")

check(days_left("", TODAY) is None, "没填没有剩余天数")
check(days_left("2026-12-21", TODAY) == 0, "当天到期=0")
check(days_left("2026-12-22", TODAY) == 1, "明天=1")
check(days_left("2026-12-20", TODAY) == -1, "昨天=-1")
check(days_left("2027-03-21", TODAY) == 90, "90 天后")

check(label(None) == ("", "none"), "无到期不出文案")
check(label(0) == ("今天到期", "soon"), "当天文案")
check(label(-3) == ("已过期 3 天", "expired"), "过期文案")
check(label(12)[1] == "soon", "30 天内是 soon")
check(label(31)[1] == "ok", "31 天是 ok")
check(label(12, long=True)[0].startswith("还剩"), "长文案带还剩")

check(is_urgent(None) is False, "没填不挂牌")
check(is_urgent(30) is True, "30 天挂牌")
check(is_urgent(-1) is True, "过期挂牌")
check(is_urgent(31) is False, "31 天不挂牌")
check(expiry.SOON_DAYS == 30, "阈值 30")

# ---------------------------------------------------------------- 列表屏
import screen_list as SL                                    # noqa: E402

check(SL._days_left("2026-12-22", TODAY) == 1, "screen_list 复用的是同一套口径")


def mk_entry(i, title, exp=""):
    return {
        "id": f"e{i}", "title": title, "template": "login", "account": f"u{i}@x.com",
        "password": "Aa1!" + "x" * 12, "totp": "", "url": f"https://s{i}.example.com",
        "targets": [], "excludes": [], "fields": [], "tags": [], "notes": "",
        "fav": False, "expiresAt": exp, "createdAt": "2026-12-01T10:00:00+08:00",
        "updatedAt": "2026-12-20T10:00:00+08:00", "lastUsedAt": None,
        "deletedAt": None, "history": [],
    }


entries = [
    mk_entry(1, "已经过期", "2026-12-01"),
    mk_entry(2, "快到期", "2026-12-31"),
    mk_entry(3, "还早", "2027-06-01"),
    mk_entry(4, "没填"),
]

ls = SL.ListScreen(None, entries=entries)
rows = [r for r in ls._rows() if r.get("kind") == "item"]
exps = {r["ii"]: r for r in rows}
by_id = {}
for _site in ls._sites:
    for it in _site["items"]:
        by_id[it["id"]] = it      # 4 条的 label 都是"默认"，只能按 id 认

check(len(by_id) == 4, f"4 条都在（实际 {len(by_id)}）")
check(by_id["e1"]["exp"] == days_left("2026-12-01"), "行上带剩余天数（过期）")
check(by_id["e2"]["exp"] is not None and by_id["e2"]["exp"] <= 30, "快到期天数 ≤30")
check(by_id["e3"]["exp"] > 30, "还早的天数 >30")
check(by_id["e4"]["exp"] is None, "没填的是 None")
check(is_urgent(by_id["e1"]["exp"]) and is_urgent(by_id["e2"]["exp"]), "两条要挂牌")
check(not is_urgent(by_id["e3"]["exp"]) and not is_urgent(by_id["e4"]["exp"]), "两条不挂牌")

# 真的画一遍：不崩、且过期/临期那两行画出来的像素和"还早"那行不同
ls.resize(SL.W, SL.H)
for _s in ls._sites:                 # 全展开，否则后三条折叠着根本没画
    _s["expanded"] = True
img = ls.grab().toImage()


def row_rect(idx):
    for row in ls._rows():
        if row.get("kind") == "item":
            entry_id = ls._sites[row["si"]]["items"][row["ii"]].get("id")
            if entry_id == f"e{idx + 1}":
                return row["rect"]
    return QRect(SL.ROWS_X, SL.ROWS_Y, SL.ROWS_W, SL.ROW_H)


def strip(idx):
    r = row_rect(idx)
    y = r.center().y()
    px = []
    for x in range(r.right() - 240, r.right() - 20, 2):
        c = img.pixelColor(x, y)
        px.append((c.red(), c.green(), c.blue()))
    return px


check(strip(0) != strip(2), "过期那行右侧和还早那行不一样（牌子画出来了）")
check(strip(1) != strip(2), "临期那行右侧也不一样")

# 详情卡：选中临期条目，右上角读数换成到期文案（纯文本层面验证取值）
ls.select_entry("e2")
site, item = ls._selected()
check(item and item.get("id") == "e2", "选中临期条目")
check(label(item["exp"], long=True)[1] == "soon", "详情卡文案级别是 soon")

# ---------------------------------------------------------------- 编辑面板
import screen_edit as SE                                    # noqa: E402

check(len(SE.FIELDS) == 7, "编辑面板 7 个字段")
check([f[0] for f in SE.FIELDS][5] == "expiresAt", "第 6 个字段是到期日")
check(SE.FIELDS[6][0] == "notes", "备注仍在最后")

ep = SE.EditPanel()
check(ep._slots["expiresAt"].top() > ep._slots["totp"].bottom(), "到期日槽在 2FA 槽下面")
check(ep._slots["notes"].top() > ep._slots["expiresAt"].bottom(), "备注槽在到期日下面")
check(ep.OK_BTN.bottom() < SE.PANEL.bottom(), "保存键在面板内")
check(ep.CANCEL_BTN.top() > ep._slots["notes"].bottom(), "按钮在最后一个槽下面")
check(SE.PANEL.top() >= 0 and SE.PANEL.bottom() <= SE.H, "面板在屏内")

# 填一条：到期日归一 + 落库
ep.set_entry(mk_entry(9, "改密码提醒"))
check(ep._edits["expiresAt"].text() == "", "空到期读进来是空")
ep._edits["title"].setText("改密码提醒")
ep._edits["expiresAt"].setText("2027/1/1")
built = ep._build_entry()
check(built["expiresAt"] == "2027-01-01", f"手敲 2027/1/1 归一成 ISO（实际 {built.get('expiresAt')!r}）")

# 非法到期日：拦下、不出 submitted
sig = []
ep.submitted.connect(lambda e: sig.append(e))
ep._edits["expiresAt"].setText("明年春天")
ep._submit()
check(sig == [], "非法到期日拦下、不发 submitted")
check("到期日" in ep._err, f"错误文案提到到期日（实际 {ep._err!r}）")
check(ep._bad == "expiresAt", "只红到期日那个槽")

# 改成合法再提交：能过
ep._edits["expiresAt"].setText("2026-12-31")
ep._submit()
check(len(sig) == 1 and sig[0]["expiresAt"] == "2026-12-31", "合法日期能存")

# 留空 = 不过期
sig.clear()
ep._edits["expiresAt"].setText("")
ep._submit()
check(len(sig) == 1 and sig[0]["expiresAt"] == "", "留空就是不过期")

# 读回来
ep2 = SE.EditPanel()
ep2.set_entry(mk_entry(10, "有到期", "2027-03-05"))
check(ep2._edits["expiresAt"].text() == "2027-03-05", "编辑时回填到期日")

# ---------------------------------------------------------------- 解锁提醒（main）
import main as M                                            # noqa: E402


class _FakeList:
    def __init__(self):
        self.msgs = []

    def toast(self, s, *a, **k):
        self.msgs.append(s)


class _FakeVault:
    unlocked = True

    def entries(self, *a, **k):
        return entries


w = M.AppWindow.__new__(M.AppWindow)
w._list = _FakeList()
w.vault = _FakeVault()
w._warn_expiring()
check(len(w._list.msgs) == 1, "有过期/临期时提示一条")
msg = w._list.msgs[0] if w._list.msgs else ""
check("1 条已过期" in msg, f"文案里有已过期条数（实际 {msg!r}）")
check("1 条 30 天内到期" in msg, f"文案里有临期条数（实际 {msg!r}）")

w2 = M.AppWindow.__new__(M.AppWindow)
w2._list = _FakeList()
w2.vault = _FakeVault()
w2.vault.entries = lambda *a, **k: [mk_entry(1, "没填"), mk_entry(2, "还早", "2027-09-01")]
w2._warn_expiring()
check(w2._list.msgs == [], "没有快到期就不喊")

w3 = M.AppWindow.__new__(M.AppWindow)
w3._list = None
w3.vault = _FakeVault()
w3._warn_expiring()          # 不该抛
check(True, "列表还没建时不炸")

print(f"\n{'通过' if not bad else '失败'} {ok}，失败 {len(bad)}")
for b in bad:
    print("  -", b)
sys.exit(0 if not bad else 1)
