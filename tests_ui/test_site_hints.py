# -*- coding: utf-8 -*-
"""名称 → 网址 本地建议库：tests_ui/test_site_hints.py

覆盖：
    1  内置词表：常见站点能命中登录页，不落主页（QQ 邮箱不落 im.qq.com）
    2  括注/后缀/繁简空格都能剥干净：「淘宝（工作号）」「京东商城」
    3  自己库里学过的优先于内置表（真实用法压过猜测）
    4  名称里含站点名也能命中（「爱发电-小号」）
    5  认不出来就说认不出来：不瞎填、不乱模糊命中
    6  编辑页接线：有建议就填网址；没有就浮提示卡（不弹模态框）

用法：python tests_ui/test_site_hints.py
"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)

import site_hints as SH  # noqa: E402

OK, FAIL = [], []


def ck(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f"  {extra}" if extra else ""))


def url_of(title, entries=None):
    return SH.suggest(title, entries)[0]


# ---- 1 内置词表 ----
ck("QQ 邮箱 → 邮箱登录页", "mail.qq.com" in url_of("QQ邮箱"), url_of("QQ邮箱"))
ck("QQ → 不是邮箱页", "im.qq.com" in url_of("QQ"), url_of("QQ"))
ck("京东 → 登录页", "passport.jd.com" in url_of("京东"), url_of("京东"))
ck("GitHub → 登录页", "github.com/login" in url_of("GitHub"), url_of("GitHub"))
ck("爱发电 → afdian.com", "afdian.com" in url_of("爱发电"), url_of("爱发电"))
ck("微软合作伙伴 → partner.microsoft.com",
   "partner.microsoft.com" in url_of("微软合作伙伴"), url_of("微软合作伙伴"))
ck("百度网盘 → pan.baidu.com", "pan.baidu.com" in url_of("百度网盘"), url_of("百度网盘"))

# ---- 2 剥括注 / 后缀 ----
ck("带括注也认", "taobao.com" in url_of("淘宝（工作号）"), url_of("淘宝（工作号）"))
ck("带「商城」后缀也认", "jd.com" in url_of("京东商城"), url_of("京东商城"))
ck("带空格的英文也认", "github.com" in url_of("Git Hub"), url_of("Git Hub"))

# ---- 3 自己库学过优先 ----
learned = [{"title": "爱发电", "url": "https://afdian.com/a/lei13069937"}]
ck("库里有就用自己的", url_of("爱发电", learned) == "https://afdian.com/a/lei13069937",
   url_of("爱发电", learned))
ck("学过的也算命中", SH.has_hint("爱发电", learned))

# ---- 4 名称里含站点名 ----
ck("「爱发电-小号」认得出", "afdian.com" in url_of("爱发电-小号"), url_of("爱发电-小号"))
ck("「公司 GitHub」认得出", "github.com" in url_of("公司 GitHub"), url_of("公司 GitHub"))

# ---- 5 认不出来别瞎填 ----
ck("完全不认识 → 空", url_of("老王家小卖部") == "", url_of("老王家小卖部"))
ck("空名称 → 空", url_of("") == "")
ck("只有一个字 → 空", url_of("a") == "")
ck("has_hint 跟着一致", SH.has_hint("老王家小卖部") is False)

# ---- 6 编辑页接线 ----
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import screen_edit as SE  # noqa: E402

ck("编辑面板类在", hasattr(SE, "EditPanel"))

host = SE.QWidget() if hasattr(SE, "QWidget") else None
card = SE.UrlHintCard(host)
card.show_for("老王家小卖部", QRect(40, 300, 300, 30))
ck("提示卡高度按大字重排（132，正文两行 + 按钮各占一行）", card.height() == 132, card.height())
ck("提示卡「知道了」按钮留出正文右侧", card._close_rect().left() > 260, card._close_rect())
ck("提示卡 14 秒才自动收", card._t.interval() == 14000, card._t.interval())
ck("提示卡在父窗口内（不越界）",
   host is None or (card.x() >= 0 and card.x() + card.width() <= host.width()))
card.hide()

print(f"\n通过 {len(OK)} 项，失败 {len(FAIL)} 项")
if FAIL:
    for f in FAIL:
        print("  FAIL:", f)
sys.exit(1 if FAIL else 0)
