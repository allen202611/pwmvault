"""设置面板重排：离屏布局 / 滚动 / 命中 / 取值 / 信号 / 文案覆盖测试。

本轮（0.7.18）版式改成「内容可纵向滚动 + 页脚固定 + 支持作者独立暖色条」，
所以不变量跟着改口径：
  - 行在内容区水平范围内、任意两行不相交、都在内容高度以内；
  - 内容高于视口 → 必须有可滚区间，滚到底时最后一行完整落在视口里；
  - 页脚（取消 / 保存）与支持作者条固定在面板底部，互不相交且间距达标；
  - 每一行滚进视口后，命中点要能对上原来的 key（命中要算滚动偏移）。

用法（repo 根目录）：
    $env:QT_QPA_PLATFORM='offscreen'
    & $py tests_ui\\test_settings_layout.py
"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import lang_en  # noqa: E402
import lang_en_settings as LES  # noqa: E402
import i18n as _i18n  # noqa: E402

# 这里测的是「缺省」值，本机真实偏好可能是 True，别让机器状态干扰断言
_real_get_pref = _i18n.get_pref


def _get_pref(key, default=None):
    if key == "photoKeepOriginal":
        return False
    return _real_get_pref(key, default)


_i18n.get_pref = _get_pref

import screen_settings as SS  # noqa: E402

PANEL = SS.PANEL
VIEW = SS.VIEW

_passed = 0
_failed = 0


def chk(cond: bool, msg: str) -> None:
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print(f"  ✗ {msg}")


def in_panel(rect) -> bool:
    return (rect.left() >= PANEL.left() and rect.right() <= PANEL.right()
            and rect.top() >= PANEL.top() and rect.bottom() <= PANEL.bottom())


# ---------------------------------------------------------------- 1 造面板
panel = SS.SettingsPanel()
panel.load({}, False, recovery=True,
           mirror_path=r"C:\Apps\DeskPilot\vault")
panel.show()
app.processEvents()

ROWS = [r for r in panel._rows
        if r["kind"] in ("step", "selector", "toggle", "path", "mini", "entry")]
chk(len(ROWS) >= 20, f"记录行数量合理（{len(ROWS)}）")

# 1a 每行都在内容区水平范围内、在内容高度内
for r in ROWS:
    chk(r["rect"].left() >= SS.CONTENT_L and r["rect"].right() <= SS.CONTENT_R,
        f"行在内容宽度内：{r['kind']} {r.get('key') or r.get('action')}")
    chk(r["rect"].top() >= 0 and r["rect"].bottom() <= panel._content_h,
        f"行在内容高度内：{r['kind']} {r.get('key') or r.get('action')}")

# 1b 任意两行不相交
for i, a in enumerate(ROWS):
    for b in ROWS[i + 1:]:
        chk(not a["rect"].intersects(b["rect"]),
            f"两行不相交：{a['kind']}/{b['kind']}")

# 1c 内容确实高于视口 → 必须能滚，且滚到底后最后一行完整可见
chk(panel._content_h > VIEW.height(), "内容高度大于视口（需要滚动）")
chk(panel.max_scroll() == panel._content_h - VIEW.height(), "可滚区间 = 内容高 - 视口高")
panel.set_scroll(10 ** 6)
chk(panel.scroll_offset() == panel.max_scroll(), "滚到底会被夹住不越界")
last = ROWS[-1]["rect"]
chk(last.bottom() - panel.scroll_offset() <= VIEW.height(),
    f"滚到底后最后一行完整可见（{last.bottom() - panel.scroll_offset()} ≤ {VIEW.height()}）")
panel.set_scroll(-999)
chk(panel.scroll_offset() == 0, "往回滚会被夹在 0")

# ---------------------------------------------------------------- 2 页脚与支持作者
chk(in_panel(panel.CANCEL_BTN) and in_panel(panel.OK_BTN), "页脚按钮在面板内")
chk(not panel.CANCEL_BTN.intersects(panel.OK_BTN), "取消 / 保存 不相交")
chk(panel.CANCEL_BTN.top() - SS.SUPPORT.bottom() >= 10,
    f"支持作者条与页脚间距 ≥10px（{panel.CANCEL_BTN.top() - SS.SUPPORT.bottom()}）")
chk(SS.SUPPORT.top() - VIEW.bottom() >= 8,
    f"视口与支持作者条间距 ≥8px（{SS.SUPPORT.top() - VIEW.bottom()}）")
chk(panel.CANCEL_BTN.bottom() <= PANEL.bottom() - 16,
    f"页脚底部离面板底 ≥16px（{PANEL.bottom() - panel.CANCEL_BTN.bottom()}）")

# 支持作者条不属于入口网格：它在视口之外（屏幕坐标），入口行只画在视口里
chk(not SS.SUPPORT.intersects(VIEW), "支持作者条完全在滚动视口之外")
chk(SS.SUPPORT.top() > VIEW.bottom(), "支持作者条在视口下方（独立一条）")

# ---------------------------------------------------------------- 3 入口 / 支持作者
ENTRY_ACTIONS = ["master", "recover", "io", "trash", "audit",
                 "backup", "lan", "files", "quick"]
entries = [r for r in panel._rows if r["kind"] == "entry"]
chk(len(entries) == 9, f"入口行共 9 个（{len(entries)}）")
got = sorted(r["action"] for r in entries)
chk(got == sorted(ENTRY_ACTIONS), "9 个入口信号齐全")
chk("support" not in [r.get("action") for r in entries],
    "「支持作者」已从入口网格移出")
for i, a in enumerate(entries):
    for b in entries[i + 1:]:
        chk(not a["rect"].intersects(b["rect"]), "入口行互不重叠")
    chk(a["rect"].height() >= 48, "入口行可点高度 ≥48px")

# ---------------------------------------------------------------- 4 命中（含滚动偏移）
def screen_point(rect) -> QPoint:
    """把内容坐标里的点换算成当前滚动位置下的屏幕点。"""
    c = rect.center()
    return QPoint(c.x(), VIEW.top() + c.y() - panel.scroll_offset())


for r in ROWS:
    panel.ensure_visible(r["rect"])
    kind = r["kind"]
    if kind in ("step", "selector"):
        chk(panel.hit(screen_point(r["prev"])) == f"{r['key']}:prev",
            f"命中 prev：{r['key']}")
        chk(panel.hit(screen_point(r["value"])) == f"{r['key']}:value",
            f"命中 value：{r['key']}")
        chk(panel.hit(screen_point(r["next"])) == f"{r['key']}:next",
            f"命中 next：{r['key']}")
    elif kind == "toggle":
        chk(panel.hit(screen_point(r["rect"])) == f"{r['key']}:toggle",
            f"命中开关：{r['key']}")
    elif kind == "path":
        chk(panel.hit(screen_point(r["btn"])) == "mirror_pick", "命中「选目录」")
    elif kind == "mini":
        chk(panel.hit(screen_point(r["btn"])) == r["action"],
            f"命中 mini：{r['action']}")
        if r.get("btn2") is not None:
            chk(panel.hit(screen_point(r["btn2"])) == "mirror_open",
                "命中「打开镜像目录」")
        if r.get("undo") is not None:
            chk(panel.hit(screen_point(r["undo"])) == "qiaoshou_unlink", "命中「解除」")
    elif kind == "entry":
        chk(panel.hit(screen_point(r["rect"])) == r["action"],
            f"命中入口：{r['action']}")

# 视口外的行不会被误命中
panel.set_scroll(0)
far = [r for r in ROWS if r["rect"].bottom() > VIEW.height() + 40]
if far:
    chk(panel.hit(QPoint(far[0]["rect"].center().x(), PANEL.bottom() - 4)) is None,
        "视口之外的行不会被误命中")

# 支持作者条与页脚
chk(panel.hit(SS.SUPPORT.center()) == "support", "命中「支持作者」条")
chk(panel.hit(SS.SUPPORT_PILL.center()) == "support", "命中支持作者条里的胶囊")

# 旧别名 _hits 仍可用
chk(panel._hits(panel.OK_BTN.center()) == "ok", "_hits 别名仍命中保存")

# ---------------------------------------------------------------- 5 取值
chk(panel.result()["idSet"] == "auto", "idSet 缺省 auto")
chk(panel.result()["listThumbs"] is False, "listThumbs 缺省 False")
chk(panel.result()["keepPhotoOriginal"] is False, "keepPhotoOriginal 缺省 False")
chk(panel.result()["mirrorEnabled"] is True, "mirrorEnabled 缺省 True（巧手联动默认开）")

sel = next(r for r in panel._rows if r["kind"] == "selector")
seq = []
for _ in range(4):
    panel._shift("idSet", +1)
    seq.append(panel.result()["idSet"])
chk(seq == ["cn", "tw", "intl", "auto"], f"idSet 循环：{seq}")
chk(panel._label("idSet") == "跟随语言", "选择器标签回到「跟随语言」")

panel._toggle("listThumbs")
chk(panel.result()["listThumbs"] is True, "listThumbs 翻转为 True")
panel._toggle("keepPhotoOriginal")
chk(panel.result()["keepPhotoOriginal"] is True, "keepPhotoOriginal 翻转为 True")
panel._toggle("mirrorEnabled")
chk(panel.result()["mirrorEnabled"] is False, "mirrorEnabled 翻转为 False")

panel2 = SS.SettingsPanel()
panel2.load({"idSet": "tw", "listThumbs": True, "keepPhotoOriginal": True,
             "mirrorEnabled": False}, False, recovery=False,
            mirror_path=r"D:\mirror", mirror_on=False)
res = panel2.result()
chk(res["idSet"] == "tw", "load 带入 idSet=tw")
chk(res["listThumbs"] is True, "load 带入 listThumbs=True")
chk(res["keepPhotoOriginal"] is True, "load 带入 keepPhotoOriginal=True")
chk(res["mirrorEnabled"] is False, "load 带入 mirrorEnabled=False")
panel2.set_mirror_path(r"D:\mirror\renamed")
chk(panel2._mirror_path == r"D:\mirror\renamed", "set_mirror_path 刷新路径")

for k in ("language", "autolockMinutes", "clipboardSeconds", "genLength",
          "autostart", "hotkey"):
    chk(k in panel2.result(), f"result 保留既有 key：{k}")

# ---------------------------------------------------------------- 6 信号
fired: dict[str, int] = {}


def _wire(name: str, sig) -> None:
    sig.connect(lambda: fired.__setitem__(name, fired.get(name, 0) + 1))


_wire("mirror_pick", panel.mirror_pick)
_wire("files", panel.files)
_wire("quick", panel.quick)
_wire("support", panel.support)

panel.set_scroll(0)
pick_row = next(r for r in panel._rows if r.get("action") == "mirror_pick")
panel.ensure_visible(pick_row["rect"])
QTest.mouseClick(panel, Qt.MouseButton.LeftButton, pos=screen_point(pick_row["btn"]))
app.processEvents()

files_row = next(r for r in panel._rows if r.get("action") == "files")
panel.ensure_visible(files_row["rect"])
app.processEvents()
QTest.mouseClick(panel, Qt.MouseButton.LeftButton, pos=screen_point(files_row["rect"]))
app.processEvents()

quick_row = next(r for r in panel._rows if r.get("action") == "quick")
panel.ensure_visible(quick_row["rect"])
app.processEvents()
QTest.mouseClick(panel, Qt.MouseButton.LeftButton, pos=screen_point(quick_row["rect"]))
app.processEvents()

QTest.mouseClick(panel, Qt.MouseButton.LeftButton, pos=SS.SUPPORT.center())
app.processEvents()

chk(fired.get("mirror_pick") == 1, "点「选目录」发 mirror_pick")
chk(fired.get("files") == 1, "点「文件加密」发 files")
chk(fired.get("quick") == 1, "点「快捷解锁」发 quick")
chk(fired.get("support") == 1, "点「支持作者」发 support")

# ---------------------------------------------------------------- 7 文案覆盖
merged = dict(lang_en.EN)
merged.update(dict(LES.EN))

NEW_TEXTS = [
    "一、使用习惯", "二、证件与照片", "三、跟巧手联动", "五、入口",
    "四、给 AI 用", "允许 AI 调用", "允许读密码", "一键接入 AI 客户端",
    "本机桥：MCP / HTTP / 命令行", "关掉后 AI 只拿得到条目名",
    "证件集", "证件号码与证件样式按地区匹配",
    "跟随语言", "中国大陆", "台湾地区", "国际",
    "列表显示缩略图", "关掉更省内存，列表只剩文字", "照片保留原图",
    "关：只存压缩版，库更小",
    "自动导出给巧手", "库里每次保存后，把 .pvault 直拷一份给巧手读",
    "（未设置目录）", "选目录", "打开镜像目录",
    "文件加密", "把任意文件单独加密封存",
    "支持作者", "打赏不解锁任何功能，全功能永久免费", "打开捐赠页",
]
for text in NEW_TEXTS:
    chk(text in merged, f"英文表覆盖：{text}")

chk(isinstance(LES.RULES, list) and isinstance(LES.SUBS, list),
    "模块暴露 RULES / SUBS 列表")

for r in panel._rows:
    for field in ("title", "desc", "text"):
        t = r.get(field)
        if t and isinstance(t, str) and any("一" <= c <= "鿿" for c in t):
            chk(t in merged, f"面板文案已收录：{t}")

# ---------------------------------------------------------------- 8 离屏截图
shot_dir = r"D:\Cache\Temp\pwm-shots"
os.makedirs(shot_dir, exist_ok=True)
panel.set_scroll(0)
app.processEvents()
shot = panel.grab()
shot_path = os.path.join(shot_dir, "settings_new_top.png")
shot.save(shot_path)
chk(os.path.exists(shot_path) and os.path.getsize(shot_path) > 0,
    f"离屏截图已保存：{shot_path}")

panel.set_scroll(panel.max_scroll())
app.processEvents()
shot2 = panel.grab()
shot2_path = os.path.join(shot_dir, "settings_new_bottom.png")
shot2.save(shot2_path)
chk(os.path.exists(shot2_path) and os.path.getsize(shot2_path) > 0,
    f"离屏截图已保存：{shot2_path}")

print(f"\n通过 {_passed} 项，失败 {_failed} 项")
if _failed:
    sys.exit(1)
