# -*- coding: utf-8 -*-
"""S2 启动自检：结构坏在哪儿要说清楚，好数据不许误报。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

from integrity import ERROR, FATAL, WARN, check, headline  # noqa: E402

FAILS = []


def chk(name, cond, extra=""):
    if cond:
        print("  ok  ", name)
    else:
        print("  FAIL", name, extra)
        FAILS.append(name)


def ent(i, title="T", pwd="Aa1!", deleted=None, hist=None, template="login"):
    d = {"id": f"e{i}", "title": title, "account": "a", "password": pwd,
         "deletedAt": deleted, "template": template}
    if hist is not None:
        d["history"] = hist
    return d


def codes(res):
    return {p["code"] for p in res["problems"]}


print("\n[1 健康库不动嘴]")
good = {"entries": [ent(1), ent(2)], "settings": {"autolockMinutes": 5},
        "audit": [], "trash": []}
r = check(good)
chk("健康库没问题", r["ok"] and not r["problems"], r["problems"])
chk("健康库不给 toast", headline(r) == "")
chk("统计对得上", r["stats"]["entries"] == 2 and r["stats"]["alive"] == 2)

print("\n[2 致命]")
chk("不是对象 → fatal", codes(check("字符串")) == {"not_dict"})
chk("entries 不是列表 → fatal", codes(check({"entries": "x"})) == {"entries_not_list"})
chk("fatal 时 ok=False", check({"entries": None})["ok"] is False)

print("\n[3 错误]")
dup = check({"entries": [ent(1), ent(1)]})
chk("id 重复被抓到", "dup_id" in codes(dup), codes(dup))
chk("id 重复时 ok=False", dup["ok"] is False)
chk("重复的 id 出现在文案里", "e1" in " ".join(p["text"] for p in dup["problems"]))

noid = check({"entries": [{"title": "无 id"}]})
chk("缺 id 被抓到", "entry_0_no_id" in codes(noid), codes(noid))

bad_pwd = check({"entries": [dict(ent(1), password=123)]})
chk("密码不是文本被抓到", "entry_0_pwd_not_str" in codes(bad_pwd))

clash = check({"entries": [ent(1)], "trash": [ent(1, deleted="2026-12-01")]})
chk("回收站和现有条目 id 撞了", "trash_clash" in codes(clash), codes(clash))

chk("设置区不是对象", "settings_not_dict" in codes(check({"entries": [], "settings": []})))
chk("回收站不是列表", "trash_not_list" in codes(check({"entries": [], "trash": {}})))

print("\n[4 提醒]")
no_title = check({"entries": [dict(ent(1), title="")]})
chk("没标题只是提醒", codes(no_title) == {"no_title"} and no_title["ok"], codes(no_title))
chk("没标题文案带条数", "1 条没有标题" in no_title["problems"][0]["text"])

no_pwd = check({"entries": [dict(ent(1), password="")]})
chk("空密码只是提醒", codes(no_pwd) == {"no_password"}, codes(no_pwd))
note = check({"entries": [dict(ent(1), password="", template="note")]})
chk("笔记模板空密码不报", not note["problems"], note["problems"])

badh = check({"entries": [ent(1, hist=[{"at": "x"}])]})
chk("历史结构不对被提醒", "bad_history" in codes(badh), codes(badh))
okh = check({"entries": [ent(1, hist=[{"password": "old", "changedAt": "x"}])]})
chk("正常历史不报", not okh["problems"], okh["problems"])
chk("历史条数统计", okh["stats"]["history"] == 1)

ghost = check({"entries": [ent(1, deleted="2026-12-01")]})
chk("删了还留在条目区被提醒", "ghost_in_entries" in codes(ghost), codes(ghost))
chk("ghost 算在 alive 之外", ghost["stats"]["alive"] == 0)

print("\n[5 排序与人话]")
mix = check({"entries": [dict(ent(1), title=""), ent(1), ent(1)],
             "trash": "oops"})
chk("严重的排前面", mix["problems"][0]["level"] in (ERROR, FATAL), mix["problems"][0])
chk("headline 提到恢复", "恢复" in headline(mix), headline(mix))
hard = check({"entries": "x"})
chk("fatal 的 headline 说致命", "致命" in headline(hard), headline(hard))

print("\n[6 不改数据]")
src = {"entries": [ent(1)], "trash": [], "audit": []}
import copy  # noqa: E402

before = copy.deepcopy(src)
check(src)
chk("check 不改传进去的库", src == before)

print()
if FAILS:
    print(f"{len(FAILS)} 失败：" + "，".join(FAILS))
else:
    print("全部通过")
sys.exit(1 if FAILS else 0)
